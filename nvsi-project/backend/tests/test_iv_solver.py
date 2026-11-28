"""Unit tests for Implied Volatility solver and round-trip precision."""

import numpy as np
import pytest

from pricing.black_scholes import black_scholes_price
from pricing.iv_solver import solve_iv


def test_iv_round_trip_wide_grid():
    """Verify that pricing and then solving for IV recovers the original volatility
    within 1e-6 tolerance across a wide grid of strikes, expiries, and volatilities.
    """
    spot = 100.0
    strikes = np.array([85.0, 90.0, 95.0, 100.0, 105.0, 110.0, 115.0])
    expiries = np.array([0.15, 0.25, 0.50, 1.00, 2.00])
    vols = np.array([0.12, 0.20, 0.35, 0.50, 0.75])
    r = 0.065
    q = 0.0

    # Test both Call and Put
    for is_call in [True, False]:
        k_m, t_m, v_m = np.meshgrid(strikes, expiries, vols, indexing="ij")

        # 1. Generate Black-Scholes benchmark prices
        prices = black_scholes_price(
            spot, k_m, t_m, v_m, is_call=is_call, r=r, q=q
        )

        # 2. Recover implied volatilities
        solved_iv, valid = solve_iv(
            prices, spot, k_m, t_m, is_call=is_call, r=r, q=q, tol=1e-8
        )

        assert np.all(valid), f"All points on wide grid must converge for is_call={is_call}"

        iv_errors = np.abs(solved_iv - v_m)
        max_error = np.max(iv_errors)
        mean_error = np.mean(iv_errors)

        assert max_error < 1e-6, (
            f"IV round-trip max error {max_error:.2e} exceeded 1e-6 threshold "
            f"(mean error: {mean_error:.2e}, is_call={is_call})"
        )


def test_iv_invalid_prices():
    """Verify solver properly flags non-converging points and prices below intrinsic."""
    spot = 100.0
    strike = 100.0
    tte = 0.5
    r = 0.065

    # Price below intrinsic
    intrinsic = spot - strike * np.exp(-r * tte)
    below_intrinsic_price = intrinsic - 5.0

    iv_sol, valid = solve_iv(below_intrinsic_price, spot, strike, tte, is_call=True, r=r)
    assert not valid
    assert np.isnan(iv_sol)

    # Price above upper bound (Call cannot exceed Spot)
    above_spot_price = spot + 10.0
    iv_sol2, valid2 = solve_iv(above_spot_price, spot, strike, tte, is_call=True, r=r)
    assert not valid2
    assert np.isnan(iv_sol2)
