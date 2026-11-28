"""Surface builder module: transforms raw option chain snapshots into standardized,
arbitrage-free implied volatility surface tensors of shape [8, 15].
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Tuple, Dict, Any
import numpy as np
from scipy.interpolate import RBFInterpolator

from config import (
    GridConfig,
    DEFAULT_GRID_CONFIG,
    CANONICAL_EXPIRIES,
    CANONICAL_LOG_MONEYNESS,
    CANONICAL_SURFACE_SHAPE,
)
from pricing.iv_solver import solve_iv
from pricing.arbitrage import repair_arbitrage, ArbitrageReport


@dataclass
class OptionQuote:
    """Individual option quote."""

    strike: float
    tte: float  # Time to expiry in years
    is_call: bool
    price: float
    bid: float = 0.0
    ask: float = 0.0
    iv: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strike": self.strike,
            "tte": self.tte,
            "is_call": self.is_call,
            "price": self.price,
            "bid": self.bid,
            "ask": self.ask,
            "iv": self.iv,
        }


@dataclass
class RawChainSnapshot:
    """Complete snapshot of an option chain at a specific timestamp."""

    timestamp: datetime
    symbol: str
    spot_price: float
    quotes: List[OptionQuote] = field(default_factory=list)
    shock_flag: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "symbol": self.symbol,
            "spot_price": self.spot_price,
            "quotes": [q.to_dict() for q in self.quotes],
            "shock_flag": self.shock_flag,
        }


class SurfaceBuilder:
    """Builder pipeline that ingests raw option chains and produces calibrated,
    arbitrage-repaired volatility surfaces on the canonical fixed grid.
    """

    def __init__(self, config: GridConfig = DEFAULT_GRID_CONFIG):
        self.config = config
        self.expiries = config.expiries
        self.log_moneyness = config.log_moneyness
        self.shape = config.shape

    def build_surface(
        self, chain: RawChainSnapshot
    ) -> Tuple[np.ndarray, ArbitrageReport]:
        """Execute the full surface construction pipeline.

        1. Filter quotes and compute IVs using vectorized Black-Scholes inversion.
        2. Group into (log-moneyness, TTE) bins and calculate median IV.
        3. Fit 2D RBFInterpolator onto the fixed canonical grid.
        4. Apply flat edge extrapolation beyond observed market boundaries.
        5. Apply calendar and butterfly arbitrage repair.

        Parameters
        ----------
        chain : RawChainSnapshot
            Snapshot containing spot price, timestamp, and option quotes.

        Returns
        -------
        Tuple[np.ndarray, ArbitrageReport]
            repaired_surface: ndarray of shape (8, 15)
            report: ArbitrageReport detailing violations repaired
        """
        spot = chain.spot_price
        r = self.config.r
        q = self.config.q

        if not chain.quotes:
            # Fallback to flat surface if no quotes provided
            flat_surface = np.full(self.shape, 0.20, dtype=np.float64)
            repaired, report = repair_arbitrage(
                flat_surface,
                self.expiries,
                self.log_moneyness,
                spot=spot,
                r=r,
                q=q,
            )
            return repaired, report

        # Extract quote arrays
        strikes = np.array([q.strike for q in chain.quotes], dtype=np.float64)
        ttes = np.array([q.tte for q in chain.quotes], dtype=np.float64)
        is_calls = np.array([q.is_call for q in chain.quotes], dtype=bool)
        prices = np.array([q.price for q in chain.quotes], dtype=np.float64)

        # 1. Solve IV for quotes missing an IV
        missing_iv = np.array([q.iv is None for q in chain.quotes], dtype=bool)
        computed_ivs = np.zeros(len(chain.quotes), dtype=np.float64)
        valid_ivs = np.zeros(len(chain.quotes), dtype=bool)

        for i, quote in enumerate(chain.quotes):
            if quote.iv is not None and np.isfinite(quote.iv) and 0.001 < quote.iv < 5.0:
                computed_ivs[i] = quote.iv
                valid_ivs[i] = True

        if np.any(missing_iv):
            solved_iv, solved_valid = solve_iv(
                prices[missing_iv],
                spot,
                strikes[missing_iv],
                ttes[missing_iv],
                is_call=is_calls[missing_iv],
                r=r,
                q=q,
            )
            computed_ivs[missing_iv] = solved_iv
            valid_ivs[missing_iv] = solved_valid

        # Filter strictly valid quotes
        valid_mask = valid_ivs & (computed_ivs >= 0.01) & (computed_ivs <= 4.0) & (ttes > 1e-4)
        if np.sum(valid_mask) < 4:
            # Insufficient points: fallback to median or constant 0.20
            base_vol = float(np.nanmedian(computed_ivs[valid_ivs])) if np.any(valid_ivs) else 0.20
            base_vol = 0.20 if np.isnan(base_vol) else max(0.05, min(1.0, base_vol))
            flat_surface = np.full(self.shape, base_vol, dtype=np.float64)
            return repair_arbitrage(
                flat_surface,
                self.expiries,
                self.log_moneyness,
                spot=spot,
                r=r,
                q=q,
            )

        v_ttes = ttes[valid_mask]
        v_strikes = strikes[valid_mask]
        v_ivs = computed_ivs[valid_mask]

        # Calculate forward price and forward log-moneyness: k = ln(K / F)
        v_forwards = spot * np.exp((r - q) * v_ttes)
        v_k = np.log(v_strikes / v_forwards)

        # 2. Bin by (log-moneyness, T) with median IV
        # Round TTE to 4 decimals (~hourly precision) and k to 3 decimals
        round_t = np.round(v_ttes, 4)
        round_k = np.round(v_k, 3)

        binned_keys = {}
        for t_val, k_val, iv_val in zip(round_t, round_k, v_ivs):
            key = (t_val, k_val)
            if key not in binned_keys:
                binned_keys[key] = []
            binned_keys[key].append(iv_val)

        binned_t = []
        binned_k = []
        binned_iv = []
        for (t_val, k_val), iv_list in binned_keys.items():
            binned_t.append(t_val)
            binned_k.append(k_val)
            binned_iv.append(float(np.median(iv_list)))

        pts_t = np.array(binned_t, dtype=np.float64)
        pts_k = np.array(binned_k, dtype=np.float64)
        vals_iv = np.array(binned_iv, dtype=np.float64)

        # 3. 2D Interpolation onto fixed canonical grid with Flat Edge Extrapolation
        min_obs_t = np.min(pts_t)
        max_obs_t = np.max(pts_t)
        min_obs_k = np.min(pts_k)
        max_obs_k = np.max(pts_k)

        # Target grid points
        grid_t_mesh, grid_k_mesh = np.meshgrid(
            self.expiries, self.log_moneyness, indexing="ij"
        )
        target_shape = grid_t_mesh.shape

        # Flat edge extrapolation: clamp evaluation coordinates to observed domain
        clamped_t = np.clip(grid_t_mesh, min_obs_t, max_obs_t)
        clamped_k = np.clip(grid_k_mesh, min_obs_k, max_obs_k)

        eval_points = np.column_stack([clamped_t.ravel(), clamped_k.ravel()])
        obs_points = np.column_stack([pts_t, pts_k])

        # Use RBF Interpolator with thin-plate spline kernel
        rbf = RBFInterpolator(
            obs_points,
            vals_iv,
            kernel="thin_plate_spline",
            smoothing=1e-3,
        )

        interpolated_iv = rbf(eval_points).reshape(target_shape)
        # Safeguard range [0.01, 3.5]
        interpolated_iv = np.clip(interpolated_iv, 0.01, 3.5)

        # 4. Arbitrage Repair Pipeline (Calendar + Butterfly)
        repaired_surface, report = repair_arbitrage(
            interpolated_iv,
            self.expiries,
            self.log_moneyness,
            spot=spot,
            r=r,
            q=q,
        )

        return repaired_surface, report
