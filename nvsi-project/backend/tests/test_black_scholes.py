"""Unit tests for Black-Scholes pricing and Greeks calculation."""

import numpy as np
import pytest

from pricing.black_scholes import black_scholes_price, black_scholes_greeks


def test_put_call_parity():
    """Verify European Put-Call parity: C - P = S * exp(-qT) - K * exp(-rT)."""
    spots = np.array([50.0, 100.0, 250.0, 1000.0])
    strikes = np.array([40.0, 90.0, 100.0, 110.0, 1200.0])
    ttes = np.array([0.02, 0.1, 0.5, 1.0, 2.0])
    vols = np.array([0.08, 0.20, 0.35, 0.70])
    r = 0.065
    q = 0.0

    # Broadcast to high-dimensional grid
    s_m, k_m, t_m, v_m = np.meshgrid(spots, strikes, ttes, vols, indexing="ij")

    calls = black_scholes_price(s_m, k_m, t_m, v_m, is_call=True, r=r, q=q)
    puts = black_scholes_price(s_m, k_m, t_m, v_m, is_call=False, r=r, q=q)

    # Theoretical parity difference
    expected_diff = s_m * np.exp(-q * t_m) - k_m * np.exp(-r * t_m)
    actual_diff = calls - puts

    max_err = np.max(np.abs(actual_diff - expected_diff))
    assert max_err < 1e-10, f"Put-Call parity violation exceeded tolerance: max error {max_err}"


def test_greeks_finite_difference():
    """Verify analytical Greeks match central finite difference approximations."""
    spot = 100.0
    strike = 105.0
    tte = 0.5
    vol = 0.25
    r = 0.065
    q = 0.0

    delta, gamma, vega, theta, rho = black_scholes_greeks(
        spot, strike, tte, vol, is_call=True, r=r, q=q
    )

    h_s = 1e-4
    p_s_up = black_scholes_price(spot + h_s, strike, tte, vol, is_call=True, r=r, q=q)
    p_s_dn = black_scholes_price(spot - h_s, strike, tte, vol, is_call=True, r=r, q=q)
    p_center = black_scholes_price(spot, strike, tte, vol, is_call=True, r=r, q=q)

    # Delta
    fd_delta = (p_s_up - p_s_dn) / (2.0 * h_s)
    assert np.isclose(delta, fd_delta, rtol=1e-4)

    # Gamma
    fd_gamma = (p_s_up - 2.0 * p_center + p_s_dn) / (h_s * h_s)
    assert np.isclose(gamma, fd_gamma, rtol=1e-3)

    # Vega
    h_v = 1e-4
    p_v_up = black_scholes_price(spot, strike, tte, vol + h_v, is_call=True, r=r, q=q)
    p_v_dn = black_scholes_price(spot, strike, tte, vol - h_v, is_call=True, r=r, q=q)
    fd_vega = (p_v_up - p_v_dn) / (2.0 * h_v)
    assert np.isclose(vega, fd_vega, rtol=1e-4)

    # Theta (-dV/dT)
    h_t = 1e-4
    p_t_up = black_scholes_price(spot, strike, tte + h_t, vol, is_call=True, r=r, q=q)
    p_t_dn = black_scholes_price(spot, strike, tte - h_t, vol, is_call=True, r=r, q=q)
    fd_theta = (p_t_dn - p_t_up) / (2.0 * h_t)
    assert np.isclose(theta, fd_theta, rtol=1e-3)

    # Rho (dV/dr)
    h_r = 1e-4
    p_r_up = black_scholes_price(spot, strike, tte, vol, is_call=True, r=r + h_r, q=q)
    p_r_dn = black_scholes_price(spot, strike, tte, vol, is_call=True, r=r - h_r, q=q)
    fd_rho = (p_r_up - p_r_dn) / (2.0 * h_r)
    assert np.isclose(rho, fd_rho, rtol=1e-4)


def test_edge_cases():
    """Verify T -> 0 and sigma -> 0 edge conditions."""
    spot = 100.0
    strikes = np.array([80.0, 100.0, 120.0])

    # T -> 0
    c_expired = black_scholes_price(spot, strikes, 0.0, 0.20, is_call=True)
    p_expired = black_scholes_price(spot, strikes, 0.0, 0.20, is_call=False)
    assert np.allclose(c_expired, np.maximum(spot - strikes, 0.0))
    assert np.allclose(p_expired, np.maximum(strikes - spot, 0.0))

    # sigma -> 0
    t = 0.5
    r = 0.065
    fwd = spot * np.exp(r * t)
    df = np.exp(-r * t)
    c_zero_vol = black_scholes_price(spot, strikes, t, 0.0, is_call=True, r=r)
    p_zero_vol = black_scholes_price(spot, strikes, t, 0.0, is_call=False, r=r)
    assert np.allclose(c_zero_vol, np.maximum(fwd - strikes, 0.0) * df)
    assert np.allclose(p_zero_vol, np.maximum(strikes - fwd, 0.0) * df)


def test_mixed_array_shapes():
    """Verify broadcasting across scalar, 1D, and 2D arrays."""
    spot = 100.0  # scalar
    strikes = np.array([[90.0, 100.0], [110.0, 120.0]])  # (2, 2)
    tte = np.array([0.5, 1.0])[:, np.newaxis]  # (2, 1)
    vol = 0.20  # scalar

    prices = black_scholes_price(spot, strikes, tte, vol, is_call=True)
    assert prices.shape == (2, 2)
    assert np.all(prices > 0)
