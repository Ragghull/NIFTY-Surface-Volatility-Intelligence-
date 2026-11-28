"""Data ingestion package."""

from ingestion.base import DataProvider
from ingestion.synthetic_provider import SyntheticProvider
from ingestion.upstox_provider import UpstoxProvider, enforce_four_quarter_window
from ingestion.bhavcopy_provider import BhavcopyProvider

__all__ = [
    "DataProvider",
    "SyntheticProvider",
    "UpstoxProvider",
    "BhavcopyProvider",
    "enforce_four_quarter_window",
]
