"""Implied Volatility (IV) solver using vectorized Newton-Raphson with Brentq fallback.
"""

from typing import Tuple, Union
import numpy as np
from scipy.optimize import brentq

from config import DEFAULT_RISK_FREE_RATE, DEFAULT_DIVIDEND_YIELD
from pricing.black_scholes import black_scholes_price, black_scholes_greeks


def solve_iv(
    price: Union[float, np.ndarray],
    spot: Union[float, np.ndarray],
    strike: Union[float, np.ndarray],
    tte: Union[float, np.ndarray],
    is_call: Union[bool, np.ndarray] = True,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
    tol: float = 1e-7,
    max_iter: int = 40,
    bounds: Tuple[float, float] = (1e-4, 5.0),
) -> Tuple[np.ndarray, np.ndarray]:
    """Solve for implied volatility using vectorized Newton-Raphson seeded with
    Brenner-Subrahmanyam approximation, with fallback to Brent's method for
    difficult or non-converging points.

    Parameters
    ----------
    price : float or np.ndarray
        Market option price.
    spot : float or np.ndarray
        Underlying spot price.
    strike : float or np.ndarray
        Option strike price.
    tte : float or np.ndarray
        Time to expiry in years.
    is_call : bool or np.ndarray, default=True
        True for Call, False for Put.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Risk-free rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Dividend yield.
    tol : float, default=1e-7
        Absolute tolerance for price error.
    max_iter : int, default=40
        Maximum Newton-Raphson iterations.
    bounds : Tuple[float, float], default=(1e-4, 5.0)
        Lower and upper volatility bounds for solver.

    Returns
    -------
    Tuple[np.ndarray, np.ndarray]
        (iv, valid)
        iv: np.ndarray of implied volatilities (np.nan where invalid)
        valid: boolean mask indicating successful convergence within bounds
    """
    p_arr, s_arr, k_arr, t_arr, c_arr = np.broadcast_arrays(
        price, spot, strike, tte, is_call
    )
    p_arr = np.asarray(p_arr, dtype=np.float64)
    s_arr = np.asarray(s_arr, dtype=np.float64)
    k_arr = np.asarray(k_arr, dtype=np.float64)
    t_arr = np.asarray(t_arr, dtype=np.float64)
    c_arr = np.asarray(c_arr, dtype=bool)

    orig_shape = p_arr.shape
    p_flat = p_arr.ravel()
    s_flat = s_arr.ravel()
    k_flat = k_arr.ravel()
    t_flat = t_arr.ravel()
    c_flat = c_arr.ravel()

    n = len(p_flat)
    iv = np.full(n, np.nan, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)

    # Calculate theoretical bounds
    df = np.exp(-r * t_flat)
    exp_qt = np.exp(-q * t_flat)
    forward = s_flat * np.exp((r - q) * t_flat)

    call_intrinsic = np.maximum(forward - k_flat, 0.0) * df
    put_intrinsic = np.maximum(k_flat - forward, 0.0) * df
    intrinsic = np.where(c_flat, call_intrinsic, put_intrinsic)

    call_upper = s_flat * exp_qt
    put_upper = k_flat * df
    upper_bound = np.where(c_flat, call_upper, put_upper)

    # Initial valid candidate mask: price strictly between intrinsic and upper bound, T > 0
    candidate_mask = (
        (t_flat > 1e-8)
        & (s_flat > 0)
        & (k_flat > 0)
        & (p_flat > intrinsic + 1e-12)
        & (p_flat < upper_bound - 1e-12)
    )

    if not np.any(candidate_mask):
        return iv.reshape(orig_shape), valid.reshape(orig_shape)

    # Brenner-Subrahmanyam (1988) starting point:
    # sigma_0 ~ sqrt(2*pi / T) * (Price / S)
    sigma_current = np.zeros(n, dtype=np.float64)
    cand_idx = np.where(candidate_mask)[0]

    sqrt_2pi = np.sqrt(2.0 * np.pi)
    seed = (
        sqrt_2pi
        / np.sqrt(t_flat[cand_idx])
        * (p_flat[cand_idx] / s_flat[cand_idx])
    )
    sigma_current[cand_idx] = np.clip(seed, 0.05, 1.5)

    # Vectorized Newton-Raphson loop on candidates
    active = cand_idx.copy()
    for _ in range(max_iter):
        if len(active) == 0:
            break

        cur_p = black_scholes_price(
            s_flat[active],
            k_flat[active],
            t_flat[active],
            sigma_current[active],
            c_flat[active],
            r=r,
            q=q,
        )
        _, _, cur_vega, _, _ = black_scholes_greeks(
            s_flat[active],
            k_flat[active],
            t_flat[active],
            sigma_current[active],
            c_flat[active],
            r=r,
            q=q,
        )

        diff = cur_p - p_flat[active]
        conv_step = np.abs(diff) < tol

        # Mark converged ones
        converged_sub_idx = np.where(conv_step)[0]
        for sub_i in converged_sub_idx:
            idx = active[sub_i]
            if bounds[0] <= sigma_current[idx] <= bounds[1]:
                iv[idx] = sigma_current[idx]
                valid[idx] = True

        # Keep iterating on non-converged points that have reasonable vega
        keep = ~conv_step & (cur_vega > 1e-8)
        if not np.any(keep):
            break

        active_indices = active[keep]
        steps = diff[keep] / cur_vega[keep]
        new_sigma = sigma_current[active_indices] - steps
        # Dampen / clip updates
        sigma_current[active_indices] = np.clip(new_sigma, bounds[0], bounds[1])
        active = active_indices

    # Identify points that failed Newton-Raphson but are candidates -> Fall back to Brentq
    failed_mask = candidate_mask & ~valid
    failed_indices = np.where(failed_mask)[0]

    for idx in failed_indices:
        s_val = s_flat[idx]
        k_val = k_flat[idx]
        t_val = t_flat[idx]
        p_val = p_flat[idx]
        c_val = c_flat[idx]

        def objective(sigma_try: float) -> float:
            return float(
                black_scholes_price(s_val, k_val, t_val, sigma_try, c_val, r=r, q=q)
                - p_val
            )

        try:
            f_low = objective(bounds[0])
            f_high = objective(bounds[1])
            if f_low * f_high <= 0:
                sol = brentq(objective, bounds[0], bounds[1], xtol=1e-8, maxiter=100)
                iv[idx] = sol
                valid[idx] = True
        except (ValueError, RuntimeError):
            # Not bracketed or failure to converge
            pass

    return iv.reshape(orig_shape), valid.reshape(orig_shape)
