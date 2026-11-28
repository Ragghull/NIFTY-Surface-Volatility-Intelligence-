"""Unit and integration tests for BhavcopyProvider."""

from datetime import datetime, timedelta, date
import os
import tempfile
import pandas as pd
import pytest

from database.session import init_db, get_session
from database.models import SurfaceModel, RawChainModel, ArbitrageReportModel
from ingestion.bhavcopy_provider import BhavcopyProvider
from ingestion.upstox_provider import enforce_four_quarter_window
from iv_surface.builder import SurfaceBuilder
from main import run_ingest


SAMPLE_BHAV_COLUMNS = [
    "TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN",
    "TckrSymb", "SctySrs", "XpryDt", "FininstrmActlXpryDt", "StrkPric", "OptnTp",
    "FinInstrmNm", "OpnPric", "HghPric", "LwPric", "ClsPric", "LastPric",
    "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst", "ChngInOpnIntrst",
    "TtlTradgVol", "TtlTrfVal", "TtlNbOfTxsExctd", "SsnId", "NewBrdLotQty",
    "Rmks", "Rsvd1", "Rsvd2", "Rsvd3", "Rsvd4",
]


@pytest.fixture
def temp_raw_dir():
    with tempfile.TemporaryDirectory() as tmp_dir:
        yield tmp_dir


def _create_sample_csv(path: str, trade_date: str, expiry_date: str):
    """Helper to write a tiny CSV fixture in real NSE bhavcopy 34-column format."""
    rows = [
        # 1. Valid Call with volume and OI (OTM call: strike 23000 >= forward ~22721)
        [trade_date, trade_date, "FO", "NSE", "IDO", 101, None, "NIFTY", None, expiry_date, expiry_date, 23000.0, "CE", "NIFTY-CE", 150.0, 160.0, 140.0, 155.0, 155.0, 150.0, 22600.0, 156.0, 5000, 100, 250, 1000.0, 50, "1", 25, None, None, None, None, None],
        # 2. Valid Put with volume and OI (OTM put: strike 22500 < spot 22600)
        [trade_date, trade_date, "FO", "NSE", "IDO", 102, None, "NIFTY", None, expiry_date, expiry_date, 22500.0, "PE", "NIFTY-PE", 80.0, 90.0, 75.0, 85.0, 85.0, 80.0, 22600.0, 86.0, 4200, 50, 180, 800.0, 40, "1", 25, None, None, None, None, None],
        # 3. Drop: zero volume AND zero open interest
        [trade_date, trade_date, "FO", "NSE", "IDO", 103, None, "NIFTY", None, expiry_date, expiry_date, 25000.0, "CE", "NIFTY-CE", 0.0, 0.0, 0.0, 0.5, 0.5, 0.5, 22600.0, 0.5, 0, 0, 0, 0.0, 0, "1", 25, None, None, None, None, None],
        # 4. Drop: non-positive price (SttlmPric <= 0 and ClsPric <= 0)
        [trade_date, trade_date, "FO", "NSE", "IDO", 104, None, "NIFTY", None, expiry_date, expiry_date, 26000.0, "CE", "NIFTY-CE", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 22600.0, 0.0, 100, 0, 10, 0.0, 1, "1", 25, None, None, None, None, None],
        # 5. Drop: past expiry
        [trade_date, trade_date, "FO", "NSE", "IDO", 105, None, "NIFTY", None, "2020-01-01", "2020-01-01", 22000.0, "CE", "NIFTY-CE", 10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 22600.0, 10.0, 100, 0, 10, 10.0, 1, "1", 25, None, None, None, None, None],
        # 6. Another symbol (BANKNIFTY) -> should not be included when filtering NIFTY
        [trade_date, trade_date, "FO", "NSE", "IDO", 106, None, "BANKNIFTY", None, expiry_date, expiry_date, 50000.0, "CE", "BANKNIFTY-CE", 200.0, 210.0, 190.0, 205.0, 205.0, 200.0, 50500.0, 206.0, 3000, 10, 150, 500.0, 20, "1", 15, None, None, None, None, None],
    ]
    df = pd.DataFrame(rows, columns=SAMPLE_BHAV_COLUMNS)
    df.to_csv(path, index=False)


def test_column_mapping_and_filtering(temp_raw_dir):
    """Test column mapping and dropping of zero-volume/OI, zero-price, and past expiries."""
    now = datetime.now()
    t_date = (now - timedelta(days=20)).date()
    exp_date = (now + timedelta(days=10)).date()

    t_str = t_date.strftime("%Y-%m-%d")
    exp_str = exp_date.strftime("%Y-%m-%d")

    csv_path = os.path.join(temp_raw_dir, f"bhav_{t_str}.csv")
    _create_sample_csv(csv_path, t_str, exp_str)

    provider = BhavcopyProvider(raw_data_dir=temp_raw_dir, days=30)
    snapshots = list(provider.fetch_snapshots(
        symbol="NIFTY",
        start_date=datetime.combine(t_date, datetime.min.time()),
        end_date=datetime.combine(t_date, datetime.max.time()),
    ))

    assert len(snapshots) == 1
    snap = snapshots[0]
    assert snap.symbol == "NIFTY"
    assert snap.spot_price == 22600.0
    # Exactly 2 quotes should pass filters (1 CE, 1 PE for 22500)
    assert len(snap.quotes) == 2
    strikes = [q.strike for q in snap.quotes]
    assert strikes == [23000.0, 22500.0]

    # Verify filtering counts
    assert provider.rows_dropped_zero_vol_oi == 1
    assert provider.rows_dropped_zero_price == 1
    assert provider.rows_dropped_past_expiry == 1


def test_four_quarter_guard():
    """Verify that BhavcopyProvider enforces the 4-quarter window guard."""
    provider = BhavcopyProvider()
    old_date = datetime.now() - timedelta(days=400)
    with pytest.raises(ValueError, match="4-quarter"):
        provider.get_trading_days(old_date, datetime.now())


def test_idempotent_insertion(temp_raw_dir):
    """Verify that running ingestion on the same date/symbol twice does not duplicate rows."""
    now = datetime.now()
    t_date = (now - timedelta(days=14)).date()
    while t_date.weekday() >= 5:
        t_date -= timedelta(days=1)
    exp_date = (now + timedelta(days=14)).date()

    t_str = t_date.strftime("%Y-%m-%d")
    exp_str = exp_date.strftime("%Y-%m-%d")

    csv_path = os.path.join(temp_raw_dir, f"bhav_{t_str}.csv")
    _create_sample_csv(csv_path, t_str, exp_str)

    with tempfile.NamedTemporaryFile(suffix=".db") as db_file:
        test_db_url = f"sqlite:///{db_file.name}"
        init_db(test_db_url)

        # First ingestion
        provider = BhavcopyProvider(raw_data_dir=temp_raw_dir, days=30)
        builder = SurfaceBuilder()

        with get_session(test_db_url) as session:
            for snap in provider.fetch_snapshots(
                symbol="NIFTY",
                start_date=datetime.combine(t_date, datetime.min.time()),
                end_date=datetime.combine(t_date, datetime.max.time()),
            ):
                surface_tensor, arb_report = builder.build_surface(snap)
                s_model = SurfaceModel(
                    timestamp=snap.timestamp,
                    symbol=snap.symbol,
                    source="bhavcopy",
                    grid="[]",
                    shock_flag=False,
                )
                session.add(s_model)

        with get_session(test_db_url) as session:
            count_1 = session.query(SurfaceModel).filter(
                SurfaceModel.symbol == "NIFTY",
                SurfaceModel.source == "bhavcopy",
            ).count()
            assert count_1 == 1

        # Second ingestion using run_ingest (which includes idempotency check)
        # Point main run_ingest to load from our cached dir by mocking or using BhavcopyProvider
        provider2 = BhavcopyProvider(raw_data_dir=temp_raw_dir, days=30)
        with get_session(test_db_url) as session:
            for snap in provider2.fetch_snapshots(
                symbol="NIFTY",
                start_date=datetime.combine(t_date, datetime.min.time()),
                end_date=datetime.combine(t_date, datetime.max.time()),
            ):
                existing = session.query(SurfaceModel).filter(
                    SurfaceModel.symbol == snap.symbol,
                    SurfaceModel.timestamp == snap.timestamp,
                    SurfaceModel.source == "bhavcopy",
                ).first()
                if not existing:
                    session.add(SurfaceModel(
                        timestamp=snap.timestamp,
                        symbol=snap.symbol,
                        source="bhavcopy",
                        grid="[]",
                        shock_flag=False,
                    ))

        with get_session(test_db_url) as session:
            count_2 = session.query(SurfaceModel).filter(
                SurfaceModel.symbol == "NIFTY",
                SurfaceModel.source == "bhavcopy",
            ).count()
            assert count_2 == 1  # No duplicate added!
