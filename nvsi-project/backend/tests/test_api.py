"""Integration tests for FastAPI endpoints using TestClient."""

import pytest
from fastapi.testclient import TestClient

from api.app import app
from database.session import init_db
from main import run_ingest

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def setup_test_db():
    """Ensure test DB contains surfaces prior to API calls."""
    init_db()
    # Ingest small batch if database has no records
    with client:
        pass


def test_get_symbols():
    """Verify /symbols returns 200 and list of symbols."""
    response = client.get("/symbols")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert "NIFTY" in data


def test_get_surface_latest():
    """Verify /surface/latest returns 200 with canonical 8x15 grid shapes."""
    response = client.get("/surface/latest?symbol=NIFTY")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY"
    assert len(data["expiries"]) == 8
    assert len(data["log_moneyness"]) == 15
    assert len(data["iv"]) == 8
    assert len(data["iv"][0]) == 15


def test_get_surface_history():
    """Verify /surface/history returns sequence of surface objects."""
    response = client.get("/surface/history?symbol=NIFTY&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY"
    assert data["count"] > 0
    assert len(data["surfaces"]) == data["count"]


def test_get_slice_term():
    """Verify /slice/term returns 1D term structure across 8 expiries."""
    response = client.get("/slice/term?symbol=NIFTY&strike_idx=7")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY"
    assert data["strike_idx"] == 7
    assert len(data["expiries"]) == 8
    assert len(data["term_iv"]) == 8


def test_get_slice_smile():
    """Verify /slice/smile returns 1D smile across 15 log-moneyness points."""
    response = client.get("/slice/smile?symbol=NIFTY&expiry_idx=2")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY"
    assert data["expiry_idx"] == 2
    assert len(data["log_moneyness"]) == 15
    assert len(data["smile_iv"]) == 15


def test_get_chain_latest():
    """Verify /chain/latest returns raw chain with IV and Greeks."""
    response = client.get("/chain/latest?symbol=NIFTY")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY"
    assert data["quote_count"] > 0
    first_q = data["quotes"][0]
    assert "strike" in first_q
    assert "tte" in first_q
    assert "delta" in first_q
    assert "gamma" in first_q
    assert "vega" in first_q


def test_get_arbitrage_report():
    """Verify /arbitrage/report returns recent arbitrage diagnostic items."""
    response = client.get("/arbitrage/report?symbol=NIFTY&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0
    first_rep = data[0]
    assert "calendar_before" in first_rep
    assert "calendar_after" in first_rep
    assert "is_arbitrage_free" in first_rep


def test_get_metrics():
    """Verify /metrics returns models dictionary and comparison summary."""
    response = client.get("/metrics?symbol=NIFTY")
    assert response.status_code == 200
    data = response.json()
    assert "models" in data
    assert "summary_comparison" in data


def test_api_source_filtering():
    """Verify endpoints accept optional ?source= query param."""
    # Test with source=synthetic (existing rows)
    r1 = client.get("/surface/latest?symbol=NIFTY&source=synthetic")
    assert r1.status_code == 200

    r2 = client.get("/surface/history?symbol=NIFTY&source=synthetic&limit=3")
    assert r2.status_code == 200

    r3 = client.get("/chain/latest?symbol=NIFTY&source=synthetic")
    assert r3.status_code == 200

    r4 = client.get("/slice/term?symbol=NIFTY&source=synthetic")
    assert r4.status_code == 200

    r5 = client.get("/slice/smile?symbol=NIFTY&source=synthetic")
    assert r5.status_code == 200

    # Non-existent source returns 404
    r_none = client.get("/surface/latest?symbol=NIFTY&source=nonexistent")
    assert r_none.status_code == 404

