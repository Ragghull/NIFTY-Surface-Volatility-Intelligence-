"""Black-Scholes pricing and Greeks calculation module.
"""

from typing import Union, Tuple
import numpy as np
from scipy.special import ndtr

from config import DEFAULT_RISK_FREE_RATE, DEFAULT_DIVIDEND_YIELD


def _norm_pdf(x: np.ndarray) -> np.ndarray:
    """Standard normal probability density function."""
    return np.exp(-0.5 * x * x) / np.sqrt(2.0 * np.pi)


def black_scholes_price(
    spot: Union[float, np.ndarray],
    strike: Union[float, np.ndarray],
    tte: Union[float, np.ndarray],
    vol: Union[float, np.ndarray],
    is_call: Union[bool, np.ndarray] = True,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
) -> np.ndarray:
    """Calculate European option prices using vectorized Black-Scholes formula.

    Supports forward-based pricing with constant risk-free rate r and dividend yield q.
    Handles edge cases gracefully: T <= 0, vol <= 0, and broadcasted array shapes.

    Parameters
    ----------
    spot : float or np.ndarray
        Current underlying asset price S.
    strike : float or np.ndarray
        Option strike price K.
    tte : float or np.ndarray
        Time to expiry in years T.
    vol : float or np.ndarray
        Implied / annualized volatility sigma.
    is_call : bool or np.ndarray, default=True
        True for Call options, False for Put options.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Annual risk-free interest rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Annual continuous dividend yield.

    Returns
    -------
    np.ndarray
        Theoretical Black-Scholes option price(s).
    """
    s_arr, k_arr, t_arr, v_arr, call_arr = np.broadcast_arrays(
        spot, strike, tte, vol, is_call
    )
    s_arr = np.asarray(s_arr, dtype=np.float64)
    k_arr = np.asarray(k_arr, dtype=np.float64)
    t_arr = np.asarray(t_arr, dtype=np.float64)
    v_arr = np.asarray(v_arr, dtype=np.float64)
    call_arr = np.asarray(call_arr, dtype=bool)

    price = np.zeros_like(s_arr, dtype=np.float64)

    # Intrinsic calculation for expiration or zero volatility
    df = np.exp(-r * t_arr)
    forward = s_arr * np.exp((r - q) * t_arr)
    call_intrinsic = np.maximum(forward - k_arr, 0.0) * df
    put_intrinsic = np.maximum(k_arr - forward, 0.0) * df
    intrinsic = np.where(call_arr, call_intrinsic, put_intrinsic)

    # Valid mask for standard Black-Scholes calculation
    valid = (t_arr > 1e-12) & (v_arr > 1e-12) & (s_arr > 0) & (k_arr > 0)

    # Populate invalid/edge cases with discounted intrinsic value
    price[~valid] = intrinsic[~valid]

    if np.any(valid):
        s_val = s_arr[valid]
        k_val = k_arr[valid]
        t_val = t_arr[valid]
        v_val = v_arr[valid]
        c_val = call_arr[valid]

        sqrt_t = np.sqrt(t_val)
        v_sqrt_t = v_val * sqrt_t

        # Forward-based d1 and d2
        f_val = s_val * np.exp((r - q) * t_val)
        d1 = (np.log(f_val / k_val) + 0.5 * v_val * v_val * t_val) / v_sqrt_t
        d2 = d1 - v_sqrt_t

        df_val = np.exp(-r * t_val)
        nd1 = ndtr(d1)
        nd2 = ndtr(d2)

        call_p = df_val * (f_val * nd1 - k_val * nd2)
        n_minus_d1 = ndtr(-d1)
        n_minus_d2 = ndtr(-d2)
        put_p = df_val * (k_val * n_minus_d2 - f_val * n_minus_d1)

        val_prices = np.where(c_val, call_p, put_p)
        # Numerical protection: ensure option price is not below intrinsic
        val_prices = np.maximum(val_prices, intrinsic[valid])
        price[valid] = val_prices

    return price


def black_scholes_greeks(
    spot: Union[float, np.ndarray],
    strike: Union[float, np.ndarray],
    tte: Union[float, np.ndarray],
    vol: Union[float, np.ndarray],
    is_call: Union[bool, np.ndarray] = True,
    r: float = DEFAULT_RISK_FREE_RATE,
    q: float = DEFAULT_DIVIDEND_YIELD,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Calculate Black-Scholes Greeks: Delta, Gamma, Vega, Theta, Rho.

    Parameters
    ----------
    spot : float or np.ndarray
        Underlying spot price.
    strike : float or np.ndarray
        Strike price.
    tte : float or np.ndarray
        Time to expiry in years.
    vol : float or np.ndarray
        Volatility sigma.
    is_call : bool or np.ndarray, default=True
        True for Call, False for Put.
    r : float, default=DEFAULT_RISK_FREE_RATE
        Annual risk-free interest rate.
    q : float, default=DEFAULT_DIVIDEND_YIELD
        Annual dividend yield.

    Returns
    -------
    Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]
        (delta, gamma, vega, theta, rho)
    """
    s_arr, k_arr, t_arr, v_arr, call_arr = np.broadcast_arrays(
        spot, strike, tte, vol, is_call
    )
    s_arr = np.asarray(s_arr, dtype=np.float64)
    k_arr = np.asarray(k_arr, dtype=np.float64)
    t_arr = np.asarray(t_arr, dtype=np.float64)
    v_arr = np.asarray(v_arr, dtype=np.float64)
    call_arr = np.asarray(call_arr, dtype=bool)

    shape = s_arr.shape
    delta = np.zeros(shape, dtype=np.float64)
    gamma = np.zeros(shape, dtype=np.float64)
    vega = np.zeros(shape, dtype=np.float64)
    theta = np.zeros(shape, dtype=np.float64)
    rho = np.zeros(shape, dtype=np.float64)

    valid = (t_arr > 1e-12) & (v_arr > 1e-12) & (s_arr > 0) & (k_arr > 0)

    # Edge cases (T -> 0 or sigma -> 0)
    invalid = ~valid
    if np.any(invalid):
        s_inv = s_arr[invalid]
        k_inv = k_arr[invalid]
        c_inv = call_arr[invalid]
        # At expiration / zero vol: Delta is step function
        call_itm = s_inv > k_inv
        call_atm = np.isclose(s_inv, k_inv)
        delta_inv_c = np.where(call_itm, 1.0, np.where(call_atm, 0.5, 0.0))
        delta_inv_p = delta_inv_c - 1.0
        delta[invalid] = np.where(c_inv, delta_inv_c, delta_inv_p)
        # Gamma, Vega, Theta, Rho remain 0 for expired/zero-vol options

    if np.any(valid):
        s_val = s_arr[valid]
        k_val = k_arr[valid]
        t_val = t_arr[valid]
        v_val = v_arr[valid]
        c_val = call_arr[valid]

        sqrt_t = np.sqrt(t_val)
        v_sqrt_t = v_val * sqrt_t

        f_val = s_val * np.exp((r - q) * t_val)
        d1 = (np.log(f_val / k_val) + 0.5 * v_val * v_val * t_val) / v_sqrt_t
        d2 = d1 - v_sqrt_t

        pdf_d1 = _norm_pdf(d1)
        nd1 = ndtr(d1)
        nd2 = ndtr(d2)
        n_minus_d2 = ndtr(-d2)

        exp_minus_qt = np.exp(-q * t_val)
        exp_minus_rt = np.exp(-r * t_val)

        # Delta: dV / dS
        delta_call = exp_minus_qt * nd1
        delta_put = exp_minus_qt * (nd1 - 1.0)
        delta[valid] = np.where(c_val, delta_call, delta_put)

        # Gamma: d^2 V / dS^2 (same for call and put)
        gamma[valid] = (exp_minus_qt * pdf_d1) / (s_val * v_sqrt_t)

        # Vega: dV / d_sigma (same for call and put)
        vega[valid] = s_val * exp_minus_qt * sqrt_t * pdf_d1

        # Theta: -dV / dt (annual theta)
        common_theta = -(s_val * exp_minus_qt * pdf_d1 * v_val) / (2.0 * sqrt_t)
        theta_call = common_theta - r * k_val * exp_minus_rt * nd2 + q * s_val * exp_minus_qt * nd1
        theta_put = common_theta + r * k_val * exp_minus_rt * n_minus_d2 - q * s_val * exp_minus_qt * (1.0 - nd1)
        theta[valid] = np.where(c_val, theta_call, theta_put)

        # Rho: dV / dr
        rho_call = k_val * t_val * exp_minus_rt * nd2
        rho_put = -k_val * t_val * exp_minus_rt * n_minus_d2
        rho[valid] = np.where(c_val, rho_call, rho_put)

    return delta, gamma, vega, theta, rho
