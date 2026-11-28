"""NVSI CLI entrypoint for ingestion, ML model training, and API server."""

import argparse
import json
import sys
from typing import Optional
import uvicorn

from config import DEFAULT_DB_URL
from database.session import init_db, get_session
from database.models import RawChainModel, SurfaceModel, ArbitrageReportModel
from iv_surface.builder import SurfaceBuilder
from ingestion.synthetic_provider import SyntheticProvider
from ingestion.upstox_provider import UpstoxProvider
from ingestion.bhavcopy_provider import BhavcopyProvider
from models.trainer import SurfaceTrainer


def run_ingest(
    provider_name: str,
    symbol: str,
    limit: Optional[int] = None,
    days: Optional[int] = None,
    db_url: str = DEFAULT_DB_URL,
) -> None:
    """Run full ingestion, surface calibration, arbitrage repair, and database persistence."""
    print(f"[NVSI] Initializing database at {db_url}...")
    init_db(db_url)

    provider_name = provider_name.lower()
    if provider_name == "synthetic":
        provider = SyntheticProvider()
        source = "synthetic"
        if limit is None and days is None:
            limit = 50
    elif provider_name == "upstox":
        provider = UpstoxProvider()
        source = "upstox"
        if limit is None and days is None:
            limit = 50
    elif provider_name == "bhavcopy":
        provider = BhavcopyProvider(days=days or 365)
        source = "bhavcopy"
    else:
        raise ValueError(
            f"Unknown provider '{provider_name}'. Must be 'synthetic', 'upstox', or 'bhavcopy'."
        )

    builder = SurfaceBuilder()

    print(f"[NVSI] Ingesting for {symbol} using {provider_name} provider (limit={limit}, days={days})...")

    total_snapshots = 0
    total_cal_before = 0
    total_cal_after = 0
    total_fly_before = 0
    total_fly_after = 0
    total_shocks = 0
    max_iv_change_overall = 0.0

    with get_session(db_url) as session:
        for snapshot in provider.fetch_snapshots(symbol=symbol, limit=limit):
            # Idempotency check: prevent duplicate insertion for (symbol, timestamp, source)
            existing_surface = (
                session.query(SurfaceModel)
                .filter(
                    SurfaceModel.symbol == snapshot.symbol,
                    SurfaceModel.timestamp == snapshot.timestamp,
                    SurfaceModel.source == source,
                )
                .first()
            )
            if existing_surface:
                print(f"  [Idempotent] Skipping existing snapshot for {snapshot.symbol} on {snapshot.timestamp.date()} ({source})")
                continue

            total_snapshots += 1
            if snapshot.shock_flag:
                total_shocks += 1

            # 1. Store raw chain snapshot
            raw_model = RawChainModel(
                timestamp=snapshot.timestamp,
                symbol=snapshot.symbol,
                spot_price=snapshot.spot_price,
                shock_flag=snapshot.shock_flag,
                source=source,
                payload=json.dumps([q.to_dict() for q in snapshot.quotes]),
            )
            session.add(raw_model)
            session.flush()

            # 2. Build and repair surface
            surface_tensor, arb_report = builder.build_surface(snapshot)

            # Update stats
            total_cal_before += arb_report.calendar_violations_before
            total_cal_after += arb_report.calendar_violations_after
            total_fly_before += arb_report.butterfly_violations_before
            total_fly_after += arb_report.butterfly_violations_after
            if arb_report.max_iv_change > max_iv_change_overall:
                max_iv_change_overall = arb_report.max_iv_change

            # 3. Store surface
            surface_model = SurfaceModel(
                timestamp=snapshot.timestamp,
                symbol=snapshot.symbol,
                source=source,
                grid=json.dumps(surface_tensor.tolist()),
                shock_flag=snapshot.shock_flag,
            )
            session.add(surface_model)
            session.flush()

            # 4. Store arbitrage report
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

            if total_snapshots % 10 == 0 or total_snapshots == limit:
                print(
                    f"  Processed {total_snapshots} snapshots | Spot: {snapshot.spot_price:.1f} | "
                    f"Shock: {snapshot.shock_flag} | Cal Viols: {arb_report.calendar_violations_before}->{arb_report.calendar_violations_after} | "
                    f"Fly Viols: {arb_report.butterfly_violations_before}->{arb_report.butterfly_violations_after}"
                )

    print("\n================== INGESTION REPORT ==================")
    print(f"Provider:                     {provider_name}")
    print(f"Symbol:                       {symbol}")
    print(f"Source Tag:                   {source}")
    print(f"Total Snapshots Ingested:     {total_snapshots}")
    print(f"Regime Shock Events:          {total_shocks}")
    print(f"Calendar Violations Before:   {total_cal_before}")
    print(f"Calendar Violations After:    {total_cal_after}")
    print(f"Butterfly Violations Before:  {total_fly_before}")
    print(f"Butterfly Violations After:   {total_fly_after}")
    print(f"Max IV Repair Change:         {max_iv_change_overall:.6f}")
    print(f"Database Rows Stored:")
    print(f"  - raw_chains:               {total_snapshots}")
    print(f"  - surfaces (8x15 tensors):  {total_snapshots}")
    print(f"  - arbitrage_reports:        {total_snapshots}")

    if isinstance(provider, BhavcopyProvider):
        print("\n--- Bhavcopy Provider Diagnostics ---")
        print(f"Cached Days Loaded:           {provider.cached_days_loaded}")
        print(f"API Days Downloaded:          {provider.downloaded_days}")
        print(f"Days Skipped (count):         {len(provider.days_skipped)}")
        for skip_d, skip_r in provider.days_skipped:
            print(f"   * {skip_d}: {skip_r}")
        print(f"Rows Dropped (0 Vol & 0 OI):  {provider.rows_dropped_zero_vol_oi}")
        print(f"Rows Dropped (Zero Price):    {provider.rows_dropped_zero_price}")
        print(f"Rows Dropped (Past Expiry):   {provider.rows_dropped_past_expiry}")
        total_dropped = (
            provider.rows_dropped_zero_vol_oi
            + provider.rows_dropped_zero_price
            + provider.rows_dropped_past_expiry
        )
        print(f"Total Option Rows Dropped:    {total_dropped}")
        print(f"Total Quotes Processed:       {provider.total_quotes_processed}")
        if provider.total_iv_solved > 0:
            success_rate = (provider.total_iv_success / provider.total_iv_solved) * 100.0
            print(f"IV Solver Success Rate:       {success_rate:.2f}% ({provider.total_iv_success}/{provider.total_iv_solved})")
    print("======================================================\n")


def run_train(
    model_name: str,
    symbol: str = "NIFTY",
    mode: str = "active",
    source: str = "synthetic",
    db_url: str = DEFAULT_DB_URL,
    rounds: int = 4,
    warmup: int = 4,
) -> None:
    """Train surface forecaster model using active learning or uniform baseline."""
    trainer = SurfaceTrainer(
        model_name=model_name,
        symbol=symbol,
        source=source,
        db_url=db_url,
    )
    metrics = trainer.train(
        mode=mode,
        warmup_epochs=warmup,
        rounds=rounds,
        epochs_per_round=3,
    )

    final = metrics[-1]
    print(f"\n================== TRAINING SUMMARY: {model_name.upper()} ({mode.upper()}) ==================")
    print(f"Symbol:             {symbol}")
    print(f"Mode:               {mode.upper()}")
    print(f"Final Val RMSE:     {final.val_rmse:.6f}")
    print(f"Final Val MAE:      {final.val_mae:.6f}")
    print(f"Final Shock RMSE:   {final.shock_rmse:.6f}")
    print("=========================================================================\n")


def run_serve(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Start FastAPI uvicorn production server."""
    print(f"[NVSI] Starting FastAPI server on http://{host}:{port} ...")
    uvicorn.run("api.app:app", host=host, port=port, reload=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NVSI: Neural Volatility Surface Forecaster - Backend CLI"
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # Ingest subcommand
    ingest_parser = subparsers.add_parser("ingest", help="Ingest option chains and build surfaces")
    ingest_parser.add_argument(
        "--provider",
        choices=["synthetic", "upstox", "bhavcopy"],
        default="synthetic",
        help="Data ingestion provider",
    )
    ingest_parser.add_argument(
        "--symbol",
        type=str,
        default="NIFTY",
        help="Underlying ticker (e.g. NIFTY, BANKNIFTY)",
    )
    ingest_parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Number of days to ingest (for bhavcopy provider, default: 365)",
    )
    ingest_parser.add_argument(
        "--snapshots",
        type=int,
        default=None,
        help="Number of snapshots to ingest",
    )
    ingest_parser.add_argument(
        "--db-url",
        type=str,
        default=DEFAULT_DB_URL,
        help="SQLAlchemy DB URL",
    )

    # Train subcommand
    train_parser = subparsers.add_parser("train", help="Train neural volatility surface forecaster")
    train_parser.add_argument(
        "--model",
        choices=["lstm", "gru", "transformer"],
        required=True,
        help="Forecaster model architecture",
    )
    train_parser.add_argument(
        "--symbol",
        type=str,
        default="NIFTY",
        help="Underlying symbol",
    )
    train_parser.add_argument(
        "--mode",
        choices=["active", "uniform"],
        default="active",
        help="Training mode: 'active' (active learning) or 'uniform' (baseline)",
    )
    train_parser.add_argument(
        "--source",
        choices=["synthetic", "bhavcopy"],
        default="synthetic",
        help="Surface data source filter (default: synthetic)",
    )
    train_parser.add_argument(
        "--db-url",
        type=str,
        default=DEFAULT_DB_URL,
        help="SQLAlchemy DB URL",
    )

    # Serve subcommand
    serve_parser = subparsers.add_parser("serve", help="Run FastAPI REST and WebSocket server")
    serve_parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Host to bind server",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind server",
    )

    args = parser.parse_args()

    if args.subcommand == "ingest":
        run_ingest(
            provider_name=args.provider,
            symbol=args.symbol,
            limit=args.snapshots,
            days=args.days,
            db_url=args.db_url,
        )
    elif args.subcommand == "train":
        run_train(
            model_name=args.model,
            symbol=args.symbol,
            mode=args.mode,
            source=args.source,
            db_url=args.db_url,
        )
    elif args.subcommand == "serve":
        run_serve(
            host=args.host,
            port=args.port,
        )


if __name__ == "__main__":
    main()
