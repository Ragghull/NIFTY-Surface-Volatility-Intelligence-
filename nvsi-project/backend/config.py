"""Global configuration module for NVSI.

Defines the canonical volatility surface grid, interest rate assumptions,
and system paths to ensure consistent representations across all modules.
"""

from dataclasses import dataclass, field
import os
from typing import Tuple
import numpy as np


# Risk-free rate and dividend yield assumptions
DEFAULT_RISK_FREE_RATE: float = 0.065  # r = 6.5% constant annual risk-free rate
DEFAULT_DIVIDEND_YIELD: float = 0.0    # q = 0% dividend yield
MIN_OPTION_PRICE: float = 1.0          # Drop penny options with price < Rs 1.0


# Canonical Surface Grid: 8 Expiries x 15 Log-Moneyness points
# Expiries in years (TTE): 7d, 14d, 30d, 60d, 90d, 180d, 270d, 365d
CANONICAL_EXPIRIES_DAYS: Tuple[int, ...] = (7, 14, 30, 60, 90, 180, 270, 365)
CANONICAL_EXPIRIES: np.ndarray = np.array(
    [d / 365.0 for d in CANONICAL_EXPIRIES_DAYS], dtype=np.float64
)

# Forward log-moneyness: k = ln(K / F)
# 15 symmetric points spanning [-0.35, +0.35] centered at 0.0 (ATM)
CANONICAL_LOG_MONEYNESS: np.ndarray = np.linspace(-0.35, 0.35, 15, dtype=np.float64)

GRID_NUM_EXPIRIES: int = len(CANONICAL_EXPIRIES)
GRID_NUM_MONEYNESS: int = len(CANONICAL_LOG_MONEYNESS)
CANONICAL_SURFACE_SHAPE: Tuple[int, int] = (GRID_NUM_EXPIRIES, GRID_NUM_MONEYNESS)


@dataclass(frozen=True)
class GridConfig:
    """Immutable configuration holding grid definitions."""

    expiries: np.ndarray = field(default_factory=lambda: np.copy(CANONICAL_EXPIRIES))
    log_moneyness: np.ndarray = field(default_factory=lambda: np.copy(CANONICAL_LOG_MONEYNESS))
    r: float = DEFAULT_RISK_FREE_RATE
    q: float = DEFAULT_DIVIDEND_YIELD

    @property
    def shape(self) -> Tuple[int, int]:
        return (len(self.expiries), len(self.log_moneyness))


DEFAULT_GRID_CONFIG = GridConfig()

# Database configuration
DEFAULT_DB_PATH: str = os.getenv("NVSI_DB_PATH", "nvsi.db")
DEFAULT_DB_URL: str = f"sqlite:///{DEFAULT_DB_PATH}"

# Provider configurations
UPSTOX_BASE_URL: str = "https://api.upstox.com/v2"
