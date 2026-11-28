"""Arbitrage detection and repair for implied volatility surfaces.

Enforces:
1. Calendar Arbitrage: Total variance w(k, T) = sigma^2 * T must be non-decreasing in T.
2. Butterfly Arbitrage: Call prices C(K) must be convex and non-increasing in strike K.
"""

from dataclasses import dataclass, asdict
from typing import Tuple, Dict, Any
import numpy as np
from sklearn.isotonic import IsotonicRegression
from scipy.optimize import minimize, LinearConstraint

from config import DEFAULT_RISK_FREE_RATE, DEFAULT_DIVIDEND_YIELD
from pricing.black_scholes import black_scholes_price
from pricing.iv_solver import solve_iv


@dataclass
class ArbitrageReport:
    """Diagnostic report detailing arbitrage violations before and after repair."""

    calendar_violations_before: int
    calendar_violations_after: int
    butterfly_violations_before: int
    butterfly_violations_after: int
    max_iv_change: float
    is_arbitrage_free: bool

    def to_dict(self) -> Dict[str, Any]:
        """Convert report to dictionary representation."""
        return asdict(self)


def count_calendar_violations(
    iv_surface: np.ndarray,
    expiries: np.ndarray,
    atol: float = 1e-7,
) -> int:
    """Count calendar arbitrage violations across an implied volatility grid.

    Total variance w = sigma^2 * T must be non-decreasing along the expiry axis.

    Parameters
    ----------
    iv_surface : np.ndarray
        2D array of implied volatilities with shape (num_expiries, num_moneyness).
    expiries : np.ndarray
        1D array of expiries in years.
    atol : float, default=1e-7
        Numerical tolerance.

    Returns
    -------
    int
        Total number of discrete calendar violations.
    """
    w = (iv_surface ** 2) * expiries[:, np.newaxis]
    diffs = np.diff(w, axis=0)
    violations = np.sum(diffs < -atol)
    return int(violations)


def count_butterfly_violations(
    iv_surface: np.ndarray,
    expiries: np.ndarray,
    log_moneyness: np.ndarray,
    spot: float = 100.0,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
    atol: float = 1e-7,
) -> int:
    """Count butterfly arbitrage violations across an implied volatility grid.

    Call prices must be convex in strike K: d^2 C / dK^2 >= 0.

    Parameters
    ----------
    iv_surface : np.ndarray
        2D array of implied volatilities (num_expiries, num_moneyness).
    expiries : np.ndarray
        1D array of expiries in years.
    log_moneyness : np.ndarray
        1D array of forward log-moneyness points k = ln(K / F).
    spot : float, default=100.0
        Arbitrary underlying spot price reference.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Risk-free rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Dividend yield.
    atol : float, default=1e-7
        Tolerance.

    Returns
    -------
    int
        Total number of butterfly violations across all expiries.
    """
    total_violations = 0
    num_expiries = len(expiries)

    for i in range(num_expiries):
        t = expiries[i]
        vols = iv_surface[i, :]
        f = spot * np.exp((r - q) * t)
        strikes = f * np.exp(log_moneyness)

        call_prices = black_scholes_price(
            spot, strikes, t, vols, is_call=True, r=r, q=q
        )

        # Check slopes: dC/dK must be non-decreasing
        dk = np.diff(strikes)
        dc = np.diff(call_prices)
        slopes = dc / dk

        # Second differences (convexity check)
        slope_diffs = np.diff(slopes)
        violations = np.sum(slope_diffs < -atol)
        total_violations += int(violations)

    return total_violations


def repair_calendar_arbitrage(
    iv_surface: np.ndarray,
    expiries: np.ndarray,
) -> np.ndarray:
    """Repair calendar arbitrage violations using Isotonic Regression.

    Enforces that total variance w(T, k) is monotonically non-decreasing along T
    for each fixed log-moneyness column.

    Parameters
    ----------
    iv_surface : np.ndarray
        2D array of implied volatilities with shape (num_expiries, num_moneyness).
    expiries : np.ndarray
        1D array of expiries in years.

    Returns
    -------
    np.ndarray
        Repaired IV surface with monotonically non-decreasing total variance.
    """
    num_expiries, num_moneyness = iv_surface.shape
    w = (iv_surface ** 2) * expiries[:, np.newaxis]
    repaired_w = np.zeros_like(w)

    iso = IsotonicRegression(increasing=True, out_of_bounds="clip")

    for j in range(num_moneyness):
        y = w[:, j]
        y_repaired = iso.fit_transform(expiries, y)
        repaired_w[:, j] = np.maximum(y_repaired, 1e-8)

    repaired_iv = np.sqrt(repaired_w / expiries[:, np.newaxis])
    return repaired_iv


def repair_butterfly_arbitrage(
    iv_surface: np.ndarray,
    expiries: np.ndarray,
    log_moneyness: np.ndarray,
    spot: float = 100.0,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
) -> np.ndarray:
    """Repair butterfly arbitrage violations by projecting call prices onto the
    convex cone and inverting back to implied volatilities.

    Parameters
    ----------
    iv_surface : np.ndarray
        2D array of implied volatilities.
    expiries : np.ndarray
        1D array of expiries in years.
    log_moneyness : np.ndarray
        1D array of log-moneyness.
    spot : float, default=100.0
        Spot price.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Risk-free rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Dividend yield.

    Returns
    -------
    np.ndarray
        Repaired IV surface free of butterfly arbitrage.
    """
    num_expiries, num_moneyness = iv_surface.shape
    repaired_iv = iv_surface.copy()

    for i in range(num_expiries):
        t = expiries[i]
        vols = repaired_iv[i, :]
        f = spot * np.exp((r - q) * t)
        strikes = f * np.exp(log_moneyness)
        df = np.exp(-r * t)

        call_prices = black_scholes_price(
            spot, strikes, t, vols, is_call=True, r=r, q=q
        )

        dk = np.diff(strikes)
        slopes = np.diff(call_prices) / dk
        slope_diffs = np.diff(slopes)

        # Check if repair is needed
        if np.all(slope_diffs >= -1e-7) and np.all(slopes <= 1e-7):
            continue

        # Quadratic program to project call prices to convex, monotonic space
        m = num_moneyness

        # Intrinsic lower bound: (F - K)^+ * df + eps
        intrinsic = np.maximum(f - strikes, 0.0) * df
        lb = intrinsic + 1e-5
        ub = np.full(m, spot * np.exp(-q * t) - 1e-5)

        # Constraints:
        # 1. Monotonicity: c_{j+1} - c_j <= 0  ==>  c_j - c_{j+1} >= 0
        mono_mat = np.zeros((m - 1, m))
        for j in range(m - 1):
            mono_mat[j, j] = 1.0
            mono_mat[j, j + 1] = -1.0

        # 2. Convexity: (c_{j+2} - c_{j+1})/dk_{j+1} - (c_{j+1} - c_j)/dk_j >= 0
        conv_mat = np.zeros((m - 2, m))
        for j in range(m - 2):
            inv_h1 = 1.0 / dk[j]
            inv_h2 = 1.0 / dk[j + 1]
            conv_mat[j, j] = inv_h1
            conv_mat[j, j + 1] = -(inv_h1 + inv_h2)
            conv_mat[j, j + 2] = inv_h2

        constraints_mat = np.vstack([mono_mat, conv_mat])
        num_constraints = constraints_mat.shape[0]

        linear_constraint = LinearConstraint(
            constraints_mat,
            lb=np.zeros(num_constraints),
            ub=np.full(num_constraints, np.inf),
        )

        bounds = list(zip(lb, ub))
        c_target = call_prices.copy()

        def loss(c_vec: np.ndarray) -> float:
            diff = c_vec - c_target
            return float(0.5 * np.dot(diff, diff))

        def grad(c_vec: np.ndarray) -> np.ndarray:
            return c_vec - c_target

        res = minimize(
            loss,
            x0=np.clip(c_target, lb, ub),
            jac=grad,
            method="SLSQP",
            bounds=bounds,
            constraints=[linear_constraint],
            options={"maxiter": 200, "ftol": 1e-9},
        )

        if res.success:
            c_repaired = res.x
            repaired_row_iv, valid_mask = solve_iv(
                c_repaired, spot, strikes, t, is_call=True, r=r, q=q
            )
            for idx in range(m):
                if valid_mask[idx]:
                    repaired_iv[i, idx] = repaired_row_iv[idx]

    return repaired_iv


def repair_arbitrage(
    iv_surface: np.ndarray,
    expiries: np.ndarray,
    log_moneyness: np.ndarray,
    spot: float = 100.0,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
    max_passes: int = 20,
) -> Tuple[np.ndarray, ArbitrageReport]:
    """Perform full arbitrage check and repair pipeline (Calendar and Butterfly).

    Iteratively applies alternating calendar (isotonic) and butterfly (convex projection)
    repairs until both arbitrage conditions are completely satisfied or max_passes reached.

    Parameters
    ----------
    iv_surface : np.ndarray
        Input implied volatility surface of shape (num_expiries, num_moneyness).
    expiries : np.ndarray
        Array of expiries.
    log_moneyness : np.ndarray
        Array of forward log-moneyness.
    spot : float, default=100.0
        Spot price.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Risk-free rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Dividend yield.
    max_passes : int, default=10
        Maximum alternating repair passes.

    Returns
    -------
    Tuple[np.ndarray, ArbitrageReport]
        (repaired_surface, report)
    """
    orig_surface = np.copy(iv_surface)

    cal_before = count_calendar_violations(orig_surface, expiries)
    fly_before = count_butterfly_violations(
        orig_surface, expiries, log_moneyness, spot=spot, r=r, q=q
    )

    current_surface = np.copy(orig_surface)

    for _ in range(max_passes):
        # 1. Calendar repair (isotonic regression along T)
        current_surface = repair_calendar_arbitrage(current_surface, expiries)

        # 2. Butterfly repair (convex price space projection)
        current_surface = repair_butterfly_arbitrage(
            current_surface, expiries, log_moneyness, spot=spot, r=r, q=q
        )

        cal_curr = count_calendar_violations(current_surface, expiries)
        fly_curr = count_butterfly_violations(
            current_surface, expiries, log_moneyness, spot=spot, r=r, q=q
        )

        if cal_curr == 0 and fly_curr == 0:
            break

    cal_after = count_calendar_violations(current_surface, expiries)
    fly_after = count_butterfly_violations(
        current_surface, expiries, log_moneyness, spot=spot, r=r, q=q
    )

    max_iv_change = float(np.max(np.abs(current_surface - orig_surface)))
    is_arbitrage_free = (cal_after == 0) and (fly_after == 0)

    report = ArbitrageReport(
        calendar_violations_before=cal_before,
        calendar_violations_after=cal_after,
        butterfly_violations_before=fly_before,
        butterfly_violations_after=fly_after,
        max_iv_change=max_iv_change,
        is_arbitrage_free=is_arbitrage_free,
    )

    return current_surface, report
