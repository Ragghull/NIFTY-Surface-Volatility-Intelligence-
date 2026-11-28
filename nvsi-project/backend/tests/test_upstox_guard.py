"""Unit tests for the Upstox 4-quarter window historical guard."""

from datetime import datetime, timedelta, date
import pytest

from ingestion.upstox_provider import enforce_four_quarter_window


def test_four_quarter_guard_raises_on_old_dates():
    """Verify that enforce_four_quarter_window raises ValueError on queries > 365 days in the past."""
    now = datetime.now()

    # 400 days in the past -> must raise
    old_dt = now - timedelta(days=400)
    with pytest.raises(ValueError, match="4-quarter"):
        enforce_four_quarter_window(old_dt)

    # Date object > 365 days ago
    old_date = (now - timedelta(days=500)).date()
    with pytest.raises(ValueError, match="4-quarter"):
        enforce_four_quarter_window(old_date)

    # ISO string > 365 days ago
    old_iso = (now - timedelta(days=366)).strftime("%Y-%m-%d")
    with pytest.raises(ValueError, match="4-quarter"):
        enforce_four_quarter_window(old_iso)


def test_four_quarter_guard_passes_on_valid_dates():
    """Verify that recent dates within the 4-quarter (365 days) window pass without error."""
    now = datetime.now()

    # 30 days ago
    valid_dt = now - timedelta(days=30)
    enforce_four_quarter_window(valid_dt)

    # 300 days ago
    valid_date = (now - timedelta(days=300)).date()
    enforce_four_quarter_window(valid_date)

    # ISO string 180 days ago
    valid_iso = (now - timedelta(days=180)).strftime("%Y-%m-%d")
    enforce_four_quarter_window(valid_iso)

    # Today
    enforce_four_quarter_window(now)
