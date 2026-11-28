"""Unit tests for SurfaceBuilder and SyntheticProvider end-to-end integration."""

import numpy as np
import pytest

from config import CANONICAL_SURFACE_SHAPE
from iv_surface.builder import SurfaceBuilder
from ingestion.synthetic_provider import SyntheticProvider


def test_synthetic_provider_generation():
    """Verify SyntheticProvider produces valid snapshots with quotes and occasional shocks."""
    provider = SyntheticProvider(seed=42)
    snapshots = list(provider.fetch_snapshots(symbol="NIFTY", limit=10))

    assert len(snapshots) == 10
    for snap in snapshots:
        assert snap.symbol == "NIFTY"
        assert snap.spot_price > 0
        assert len(snap.quotes) > 0
        # Check call and put quotes present
        calls = [q for q in snap.quotes if q.is_call]
        puts = [q for q in snap.quotes if not q.is_call]
        assert len(calls) > 0
        assert len(puts) > 0


def test_surface_builder_output_shape_and_repair():
    """Verify SurfaceBuilder produces exact (8, 15) tensor with zero residual arbitrage."""
    provider = SyntheticProvider(seed=101)
    builder = SurfaceBuilder()

    # Ingest 3 snapshots and build surfaces
    snapshots = list(provider.fetch_snapshots(symbol="BANKNIFTY", limit=3))
    for snap in snapshots:
        surface_tensor, report = builder.build_surface(snap)

        assert surface_tensor.shape == CANONICAL_SURFACE_SHAPE
        assert np.all(np.isfinite(surface_tensor))
        assert np.all(surface_tensor > 0.0)
        assert report.calendar_violations_after == 0
        assert report.butterfly_violations_after == 0
        assert report.is_arbitrage_free is True
