"""Synthetic Option Chain Data Provider.

Simulates 1 year of hourly option chain snapshots for NIFTY and BANKNIFTY with:
- Ornstein-Uhlenbeck mean-reverting volatility
- Jump shocks (volatility regime events) marked with a shock_flag
- SVI-style smile per expiry and realistic term structure
- Microstructure price noise to induce calendar and butterfly arbitrage violations
"""

from datetime import datetime, timedelta
from typing import Iterable, List, Optional
import numpy as np

from config import DEFAULT_RISK_FREE_RATE, DEFAULT_DIVIDEND_YIELD
from ingestion.base import DataProvider
from iv_surface.builder import RawChainSnapshot, OptionQuote
from pricing.black_scholes import black_scholes_price


class SyntheticProvider(DataProvider):
    """Generates synthetic hourly option chain snapshots mimicking Indian index dynamics."""

    def __init__(
        self,
        seed: int = 42,
        r: float = DEFAULT_RISK_FREE_RATE,
        q: float = DEFAULT_DIVIDEND_YIELD,
    ):
        self.seed = seed
        self.r = r
        self.q = q
        self.rng = np.random.default_rng(seed)

    def _generate_trading_timestamps(
        self, start_date: datetime, end_date: datetime
    ) -> List[datetime]:
        """Generate hourly timestamps (09:30 to 15:30) for trading days (Mon-Fri)."""
        market_hours = [9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5]
        timestamps: List[datetime] = []

        cur = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        while cur <= end_date:
            # Check weekday (Monday=0 ... Friday=4)
            if cur.weekday() < 5:
                for mh in market_hours:
                    hr = int(mh)
                    mn = int((mh - hr) * 60)
                    ts = cur.replace(hour=hr, minute=mn)
                    if start_date <= ts <= end_date:
                        timestamps.append(ts)
            cur += timedelta(days=1)

        return timestamps

    def fetch_snapshots(
        self,
        symbol: str = "NIFTY",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> Iterable[RawChainSnapshot]:
        """Generate a series of option chain snapshots over the specified period.

        Parameters
        ----------
        symbol : str
            'NIFTY' or 'BANKNIFTY'.
        start_date : Optional[datetime]
            Start datetime (defaults to 365 days prior to end_date).
        end_date : Optional[datetime]
            End datetime (defaults to now).
        limit : Optional[int]
            Max number of snapshots to generate.

        Returns
        -------
        Iterable[RawChainSnapshot]
            Stream of synthetic raw option chain snapshots.
        """
        now = datetime.now()
        if end_date is None:
            end_date = now
        if start_date is None:
            start_date = end_date - timedelta(days=365)

        timestamps = self._generate_trading_timestamps(start_date, end_date)
        if limit is not None and limit > 0:
            timestamps = timestamps[:limit]

        # Initial parameters based on symbol
        if symbol.upper() == "BANKNIFTY":
            spot = 51000.0
            strike_step = 100.0
            theta_vol = 0.17  # Long-term mean vol 17%
            base_vol = 0.16
        else:
            spot = 24000.0
            strike_step = 50.0
            theta_vol = 0.14  # Long-term mean vol 14%
            base_vol = 0.13

        # Expiry structure: 8 standard maturities
        expiry_days = np.array([7, 14, 28, 56, 91, 182, 273, 365], dtype=np.float64)
        expiry_ttes = expiry_days / 365.0

        # Mean-reversion parameters
        kappa = 3.5  # Mean reversion speed
        xi = 0.12    # Vol of vol
        dt = 1.0 / (252.0 * 7.0)  # Hourly step

        current_vol = base_vol
        shock_cooldown = 0

        for ts in timestamps:
            # Check for jump shock event (prob ~1.8% per snapshot)
            shock_event = False
            if shock_cooldown <= 0 and self.rng.random() < 0.018:
                shock_event = True
                shock_cooldown = 15  # Cooldown of ~2 trading days before another shock
                # Volatility spikes +8% to +22%
                jump_size = self.rng.uniform(0.08, 0.22)
                current_vol += jump_size
                # Spot dips concurrently by 1% to 3.5%
                spot *= (1.0 - self.rng.uniform(0.01, 0.035))
            else:
                if shock_cooldown > 0:
                    shock_cooldown -= 1
                # Standard OU step
                zv = self.rng.standard_normal()
                zs = -0.6 * zv + np.sqrt(1 - 0.6**2) * self.rng.standard_normal()
                # Drift spot
                spot *= np.exp((0.10 - 0.5 * current_vol**2) * dt + current_vol * np.sqrt(dt) * zs)
                # Revert vol
                current_vol += kappa * (theta_vol - current_vol) * dt + xi * np.sqrt(dt) * zv
                current_vol = max(0.08, min(0.65, current_vol))

            # Build option quotes across expiries and strikes
            quotes: List[OptionQuote] = []
            rounded_spot = round(spot / strike_step) * strike_step

            for tte in expiry_ttes:
                fwd = spot * np.exp((self.r - self.q) * tte)

                # Term structure: inverted during shock, upward sloping during normal
                term_slope = -0.20 if shock_event else 0.12
                atm_vol = current_vol * (1.0 + term_slope * (1.0 - np.exp(-3.0 * tte)))

                # SVI parameters
                # w(k) = a + b * (rho*(k-m) + sqrt((k-m)^2 + sigma^2))
                total_var_atm = (atm_vol ** 2) * tte
                svi_b = 0.12 * np.sqrt(tte)
                svi_rho = -0.60 if not shock_event else -0.75
                svi_m = 0.01
                svi_sigma = 0.08
                svi_a = total_var_atm - svi_b * (svi_rho * (-svi_m) + np.sqrt(svi_m**2 + svi_sigma**2))

                # Strikes spanning [-25%, +25%] around forward
                min_k_strike = rounded_spot * 0.75
                max_k_strike = rounded_spot * 1.25
                strikes = np.arange(
                    round(min_k_strike / strike_step) * strike_step,
                    round(max_k_strike / strike_step) * strike_step + strike_step,
                    strike_step,
                )

                for k_strike in strikes:
                    log_m = np.log(k_strike / fwd)
                    svi_w = svi_a + svi_b * (
                        svi_rho * (log_m - svi_m) + np.sqrt((log_m - svi_m) ** 2 + svi_sigma**2)
                    )
                    clean_iv = np.sqrt(max(svi_w, 1e-4) / tte)

                    # Compute Black-Scholes call and put prices
                    c_clean = float(
                        black_scholes_price(spot, k_strike, tte, clean_iv, is_call=True, r=self.r, q=self.q)
                    )
                    p_clean = float(
                        black_scholes_price(spot, k_strike, tte, clean_iv, is_call=False, r=self.r, q=self.q)
                    )

                    # Add noise to option prices to induce calendar and butterfly violations
                    # 1. Base relative noise (~1.5%)
                    c_noise = self.rng.normal(0, max(0.5, 0.018 * c_clean))
                    p_noise = self.rng.normal(0, max(0.5, 0.018 * p_clean))

                    # 2. Occasional arbitrage inducing glitch (5% chance per quote)
                    if self.rng.random() < 0.05:
                        glitch = self.rng.uniform(-4.0, 4.0)
                        c_noise += glitch
                        p_noise += glitch

                    c_price = max(c_clean + c_noise, max(fwd - k_strike, 0.0) * np.exp(-self.r * tte) + 0.5)
                    p_price = max(p_clean + p_noise, max(k_strike - fwd, 0.0) * np.exp(-self.r * tte) + 0.5)

                    spread = max(1.0, 0.02 * c_price)
                    quotes.append(
                        OptionQuote(
                            strike=float(k_strike),
                            tte=float(tte),
                            is_call=True,
                            price=float(round(c_price, 2)),
                            bid=float(round(max(0.05, c_price - spread / 2), 2)),
                            ask=float(round(c_price + spread / 2, 2)),
                        )
                    )
                    quotes.append(
                        OptionQuote(
                            strike=float(k_strike),
                            tte=float(tte),
                            is_call=False,
                            price=float(round(p_price, 2)),
                            bid=float(round(max(0.05, p_price - spread / 2), 2)),
                            ask=float(round(p_price + spread / 2, 2)),
                        )
                    )

            yield RawChainSnapshot(
                timestamp=ts,
                symbol=symbol,
                spot_price=float(round(spot, 2)),
                quotes=quotes,
                shock_flag=shock_event,
            )
