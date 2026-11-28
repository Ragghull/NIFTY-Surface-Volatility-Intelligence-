"""Unit tests for Arbitrage detection and repair algorithms."""

import numpy as np
import pytest

from config import CANONICAL_EXPIRIES, CANONICAL_LOG_MONEYNESS
from pricing.arbitrage import (
    count_calendar_violations,
    count_butterfly_violations,
    repair_calendar_arbitrage,
    repair_butterfly_arbitrage,
    repair_arbitrage,
)


def test_calendar_arbitrage_repair():
    """Verify that isotonic regression completely removes calendar arbitrage violations."""
    expiries = CANONICAL_EXPIRIES
    num_expiries = len(expiries)
    num_k = len(CANONICAL_LOG_MONEYNESS)

    # Construct surface with severe calendar violations:
    # Set high IV at short expiry and low IV at long expiry such that total variance w decreases
    violating_surface = np.zeros((num_expiries, num_k))
    for i in range(num_expiries):
        # Decay IV rapidly with T
        violating_surface[i, :] = 0.50 / (expiries[i] ** 0.65)

    violations_before = count_calendar_violations(violating_surface, expiries)
    assert violations_before > 0, "Synthesized surface must contain calendar violations"

    repaired_surface = repair_calendar_arbitrage(violating_surface, expiries)
    violations_after = count_calendar_violations(repaired_surface, expiries)

    assert violations_after == 0, (
        f"Calendar repair must leave 0 violations, found {violations_after}"
    )


def test_butterfly_arbitrage_repair():
    """Verify that convex price projection completely eliminates butterfly violations."""
    expiries = np.array([0.1, 0.5, 1.0])
    log_moneyness = np.linspace(-0.25, 0.25, 11)

    # Base flat vol of 0.20
    surface = np.full((len(expiries), len(log_moneyness)), 0.20)

    # Introduce a concave 'bump' in the middle of strike smile to violate convexity
    surface[:, 5] = 0.45  # ATM spike creates non-convex call prices (negative butterfly)

    violations_before = count_butterfly_violations(surface, expiries, log_moneyness)
    assert violations_before > 0, "Spike must induce butterfly violations"

    repaired_surface = repair_butterfly_arbitrage(surface, expiries, log_moneyness)
    violations_after = count_butterfly_violations(
        repaired_surface, expiries, log_moneyness
    )

    assert violations_after == 0, (
        f"Butterfly repair must leave 0 violations, found {violations_after}"
    )


def test_full_arbitrage_repair_leaves_zero_violations():
    """Verify that the full multi-pass repair pipeline resolves both calendar
    and butterfly arbitrage down to zero violations.
    """
    expiries = CANONICAL_EXPIRIES
    log_moneyness = CANONICAL_LOG_MONEYNESS
    rng = np.random.default_rng(123)

    # Generate synthetic surface with both calendar and butterfly violations
    base_surface = np.full((len(expiries), len(log_moneyness)), 0.22)

    # Invert calendar slope on first two expiries
    base_surface[0, :] = 0.45
    base_surface[1, :] = 0.30

    # Add jagged noise along moneyness to create butterfly violations
    noise = rng.normal(0, 0.05, size=base_surface.shape)
    perturbed_surface = np.clip(base_surface + noise, 0.05, 1.5)

    cal_before = count_calendar_violations(perturbed_surface, expiries)
    fly_before = count_butterfly_violations(perturbed_surface, expiries, log_moneyness)
    assert cal_before > 0 or fly_before > 0, "Must have arbitrage violations prior to repair"

    repaired_surface, report = repair_arbitrage(
        perturbed_surface, expiries, log_moneyness
    )

    assert report.calendar_violations_after == 0, (
        f"Expected 0 calendar violations after repair, got {report.calendar_violations_after}"
    )
    assert report.butterfly_violations_after == 0, (
        f"Expected 0 butterfly violations after repair, got {report.butterfly_violations_after}"
    )
    assert report.is_arbitrage_free is True
    assert report.max_iv_change > 0.0
