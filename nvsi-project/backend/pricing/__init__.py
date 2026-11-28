"""Pricing and quantitative options mathematics package."""

from pricing.black_scholes import black_scholes_price, black_scholes_greeks
from pricing.iv_solver import solve_iv
from pricing.arbitrage import (
    ArbitrageReport,
    count_calendar_violations,
    count_butterfly_violations,
    repair_calendar_arbitrage,
    repair_butterfly_arbitrage,
    repair_arbitrage,
)

__all__ = [
    "black_scholes_price",
    "black_scholes_greeks",
    "solve_iv",
    "ArbitrageReport",
    "count_calendar_violations",
    "count_butterfly_violations",
    "repair_calendar_arbitrage",
    "repair_butterfly_arbitrage",
    "repair_arbitrage",
]
