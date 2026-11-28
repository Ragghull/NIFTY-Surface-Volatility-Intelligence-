"""Rebuild bhavcopy surfaces from cached files in data/raw/."""

import glob
import json
import os
import re
from datetime import datetime
import numpy as np

from database.session import get_session, init_db
from database.models import RawChainModel, SurfaceModel, ArbitrageReportModel, PredictionModel
from ingestion.bhavcopy_provider import BhavcopyProvider
from iv_surface.builder import SurfaceBuilder
from config import DEFAULT_DB_URL

def rebuild():
    init_db(DEFAULT_DB_URL)
    with get_session(DEFAULT_DB_URL) as session:
        # Check current synthetic count
        syn_count = session.query(SurfaceModel).filter(SurfaceModel.source == 'synthetic').count()
        print(f"Existing synthetic surfaces (to keep untouched): {syn_count}")

        # Delete existing bhavcopy NIFTY surfaces and associated records
        bhav_surface_ids = [
            row[0] for row in session.query(SurfaceModel.id).filter(
                SurfaceModel.source == 'bhavcopy',
                SurfaceModel.symbol == 'NIFTY'
            ).all()
        ]
        print(f"Found {len(bhav_surface_ids)} existing bhavcopy surfaces to replace.")

        if bhav_surface_ids:
            session.query(ArbitrageReportModel).filter(
                ArbitrageReportModel.surface_id.in_(bhav_surface_ids)
            ).delete(synchronize_session=False)

            session.query(PredictionModel).filter(
                PredictionModel.surface_id.in_(bhav_surface_ids)
            ).delete(synchronize_session=False)

            session.query(SurfaceModel).filter(
                SurfaceModel.id.in_(bhav_surface_ids)
            ).delete(synchronize_session=False)

        session.query(RawChainModel).filter(
            RawChainModel.source == 'bhavcopy',
            RawChainModel.symbol == 'NIFTY'
        ).delete(synchronize_session=False)
        session.commit()
        print("Cleared old bhavcopy records for NIFTY.")

    # Ingest from cached files in data/raw
    provider = BhavcopyProvider(raw_data_dir="data/raw", days=400, min_price=1.0, otm_only=True)
    builder = SurfaceBuilder()

    # Find all cached dates
    files = sorted(glob.glob("data/raw/bhav_*.csv"))
    cached_dates = []
    for f in files:
        m = re.search(r"bhav_(\d{4}-\d{2}-\d{2})\.csv", f)
        if m:
            cached_dates.append(datetime.strptime(m.group(1), "%Y-%m-%d").date())

    cached_dates.sort()
    print(f"Ingesting {len(cached_dates)} cached dates from {cached_dates[0]} to {cached_dates[-1]}...")

    total_snapshots = 0
    total_cal_before = 0
    total_cal_after = 0
    total_fly_before = 0
    total_fly_after = 0
    max_iv_changes = []

    with get_session(DEFAULT_DB_URL) as session:
        for snapshot in provider.fetch_snapshots(symbol="NIFTY", trading_days=cached_dates):
            total_snapshots += 1

            # 1. Raw chain
            raw_model = RawChainModel(
                timestamp=snapshot.timestamp,
                symbol=snapshot.symbol,
                spot_price=snapshot.spot_price,
                shock_flag=snapshot.shock_flag,
                source="bhavcopy",
                payload=json.dumps([q.to_dict() for q in snapshot.quotes]),
            )
            session.add(raw_model)
            session.flush()

            # 2. Surface & repair
            surface_tensor, arb_report = builder.build_surface(snapshot)

            total_cal_before += arb_report.calendar_violations_before
            total_cal_after += arb_report.calendar_violations_after
            total_fly_before += arb_report.butterfly_violations_before
            total_fly_after += arb_report.butterfly_violations_after
            max_iv_changes.append(arb_report.max_iv_change)

            surface_model = SurfaceModel(
                timestamp=snapshot.timestamp,
                symbol=snapshot.symbol,
                source="bhavcopy",
                grid=json.dumps(surface_tensor.tolist()),
                shock_flag=snapshot.shock_flag,
            )
            session.add(surface_model)
            session.flush()

            # 3. Arbitrage report
            report_model = ArbitrageReportModel(
                surface_id=surface_model.id,
                timestamp=snapshot.timestamp,
                symbol=snapshot.symbol,
                calendar_before=arb_report.calendar_violations_before,
                calendar_after=arb_report.calendar_violations_after,
                butterfly_before=arb_report.butterfly_violations_before,
                butterfly_after=arb_report.butterfly_violations_after,
                max_iv_change=arb_report.max_iv_change,
                is_arbitrage_free=arb_report.is_arbitrage_free,
            )
            session.add(report_model)

        session.commit()
        print(f"Stored {total_snapshots} new bhavcopy surfaces.")

    # Compute shock_flag_v2
    with get_session(DEFAULT_DB_URL) as session:
        surfaces = session.query(SurfaceModel).filter(
            SurfaceModel.source == 'bhavcopy',
            SurfaceModel.symbol == 'NIFTY'
        ).order_by(SurfaceModel.timestamp.asc()).all()

        atm_ivs = []
        for s in surfaces:
            grid = s.get_grid()
            atm_ivs.append(grid[0][7])  # Front expiry, ATM log-moneyness (index 7 = 0.0)

        atm_diffs = [abs(atm_ivs[i] - atm_ivs[i-1]) for i in range(1, len(atm_ivs))]
        threshold_v2 = float(np.percentile(atm_diffs, 95))
        print(f"ATM IV change 95th percentile threshold (shock_flag_v2): {threshold_v2:.6f}")

        v2_count = 0
        v1_count = 0
        for i, s in enumerate(surfaces):
            if s.shock_flag:
                v1_count += 1
            if i > 0 and abs(atm_ivs[i] - atm_ivs[i-1]) >= threshold_v2:
                s.shock_flag_v2 = True
                v2_count += 1
            else:
                s.shock_flag_v2 = False

        # Also update raw_chains shock_flag_v2
        raw_chains = session.query(RawChainModel).filter(
            RawChainModel.source == 'bhavcopy',
            RawChainModel.symbol == 'NIFTY'
        ).order_by(RawChainModel.timestamp.asc()).all()
        for i, r in enumerate(raw_chains):
            if i > 0 and abs(atm_ivs[i] - atm_ivs[i-1]) >= threshold_v2:
                r.shock_flag_v2 = True
            else:
                r.shock_flag_v2 = False

        session.commit()

        # B5 Statistics
        mean_iv_change = float(np.mean(max_iv_changes)) if max_iv_changes else 0.0
        max_iv_change = float(np.max(max_iv_changes)) if max_iv_changes else 0.0
        pct_above_002 = float(np.mean([ch > 0.02 for ch in max_iv_changes])) * 100.0 if max_iv_changes else 0.0
        solver_success_rate = (provider.total_iv_success / provider.total_iv_solved * 100.0) if provider.total_iv_solved > 0 else 0.0

        latest_date = surfaces[-1].timestamp.strftime("%Y-%m-%d")

        print("\n================== B5 REBUILD SUMMARY ==================")
        print(f"Surfaces stored (bhavcopy):     {len(surfaces)}")
        print(f"Latest date:                    {latest_date}")
        print(f"IV solver success rate:         {solver_success_rate:.2f}% ({provider.total_iv_success}/{provider.total_iv_solved})")
        print(f"Calendar violations before/after: {total_cal_before} -> {total_cal_after}")
        print(f"Butterfly violations before/after:{total_fly_before} -> {total_fly_after}")
        print(f"Mean max IV change from repair: {mean_iv_change:.6f}")
        print(f"Max IV change from repair:      {max_iv_change:.6f}")
        print(f"Surfaces with max change > 0.02: {pct_above_002:.2f}%")
        print(f"Old shock days (v1 count):      {v1_count}")
        print(f"New shock days (v2 count):      {v2_count}")

if __name__ == '__main__':
    rebuild()
