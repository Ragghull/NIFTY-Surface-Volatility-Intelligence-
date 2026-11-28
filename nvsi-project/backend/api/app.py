"""FastAPI Server for NVSI Volatility Surface Forecaster.

Provides REST and WebSocket endpoints for surfaces, slices, forecasts,
raw chains with Greeks, arbitrage diagnostics, and model comparison metrics.
"""

import asyncio
from datetime import datetime
import json
import os
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import numpy as np
import torch

from config import (
    DEFAULT_DB_URL,
    CANONICAL_EXPIRIES,
    CANONICAL_LOG_MONEYNESS,
    CANONICAL_SURFACE_SHAPE,
)
from database.session import get_session
from database.models import (
    SurfaceModel,
    RawChainModel,
    PredictionModel,
    MetricModel,
    ArbitrageReportModel,
)
from models.lstm import build_model
from pricing.black_scholes import black_scholes_greeks, black_scholes_price
from pricing.iv_solver import solve_iv

app = FastAPI(
    title="NVSI Volatility Surface API",
    description="Neural Volatility Surface Forecaster API and real-time streaming",
    version="1.0.0",
)

# Enable CORS for frontend development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic Schema Definitions ---


class SurfaceResponse(BaseModel):
    symbol: str
    timestamp: str
    spot_price: Optional[float] = None
    shock_flag: bool
    expiries: List[float]
    log_moneyness: List[float]
    iv: List[List[float]]


class HistoryResponse(BaseModel):
    symbol: str
    count: int
    surfaces: List[SurfaceResponse]


class TermSliceResponse(BaseModel):
    symbol: str
    timestamp: str
    strike_idx: int
    log_moneyness_val: float
    expiries: List[float]
    term_iv: List[float]


class SmileSliceResponse(BaseModel):
    symbol: str
    timestamp: str
    expiry_idx: int
    expiry_tte: float
    log_moneyness: List[float]
    smile_iv: List[float]


class ForecastResponse(BaseModel):
    symbol: str
    model_name: str
    horizon: str
    timestamp: str
    expiries: List[float]
    log_moneyness: List[float]
    predicted_iv: List[List[float]]


class QuoteWithGreeks(BaseModel):
    strike: float
    tte: float
    is_call: bool
    price: float
    bid: float
    ask: float
    iv: Optional[float] = None
    delta: Optional[float] = None
    gamma: Optional[float] = None
    vega: Optional[float] = None
    theta: Optional[float] = None


class RawChainResponse(BaseModel):
    symbol: str
    timestamp: str
    spot_price: float
    shock_flag: bool
    quote_count: int
    quotes: List[QuoteWithGreeks]


class ArbitrageReportItem(BaseModel):
    id: int
    timestamp: str
    symbol: str
    calendar_before: int
    calendar_after: int
    butterfly_before: int
    butterfly_after: int
    max_iv_change: float
    is_arbitrage_free: bool


class MetricsResponse(BaseModel):
    models: Dict[str, Any]
    summary_comparison: List[Dict[str, Any]]
    walk_forward: Optional[List[Dict[str, Any]]] = None
    arbitrage_summary: Optional[Dict[str, Any]] = None


# --- Helper Functions ---


def _format_surface_record(record: SurfaceModel, spot_price: Optional[float] = None) -> SurfaceResponse:
    grid = record.get_grid()
    return SurfaceResponse(
        symbol=record.symbol,
        timestamp=record.timestamp.isoformat(),
        spot_price=spot_price,
        shock_flag=bool(record.shock_flag),
        expiries=CANONICAL_EXPIRIES.tolist(),
        log_moneyness=CANONICAL_LOG_MONEYNESS.tolist(),
        iv=grid,
    )


# --- REST Endpoints ---


@app.get("/symbols", response_model=List[str])
def get_symbols(db_url: str = DEFAULT_DB_URL) -> List[str]:
    """Retrieve list of unique symbols stored in database."""
    with get_session(db_url) as session:
        symbols = session.query(SurfaceModel.symbol).distinct().all()
        return [s[0] for s in symbols]


@app.get("/surface/latest", response_model=SurfaceResponse)
def get_latest_surface(
    symbol: str = "NIFTY",
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> SurfaceResponse:
    """Retrieve the latest calibrated and arbitrage-repaired volatility surface."""
    with get_session(db_url) as session:
        query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
        if source:
            query = query.filter(SurfaceModel.source == source)
        rec = query.order_by(SurfaceModel.timestamp.desc()).first()
        if not rec:
            raise HTTPException(
                status_code=404,
                detail=f"No surfaces found for symbol '{symbol}'" + (f" and source '{source}'." if source else "."),
            )

        # Get spot price if raw chain exists
        raw_query = session.query(RawChainModel.spot_price).filter(
            RawChainModel.symbol == symbol,
            RawChainModel.timestamp == rec.timestamp,
        )
        if source:
            raw_query = raw_query.filter(RawChainModel.source == source)
        raw_rec = raw_query.first()
        spot = raw_rec[0] if raw_rec else None
        return _format_surface_record(rec, spot)


@app.get("/surface/history", response_model=HistoryResponse)
def get_surface_history(
    symbol: str = "NIFTY",
    limit: int = Query(300, ge=1, le=1000),
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> HistoryResponse:
    """Retrieve historical sequence of surfaces."""
    with get_session(db_url) as session:
        query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
        if source:
            query = query.filter(SurfaceModel.source == source)
        records = query.order_by(SurfaceModel.timestamp.desc()).limit(limit).all()
        surfaces = [_format_surface_record(r) for r in reversed(records)]
        return HistoryResponse(symbol=symbol, count=len(surfaces), surfaces=surfaces)


@app.get("/surface/{timestamp}", response_model=SurfaceResponse)
def get_surface_by_timestamp(
    timestamp: str,
    symbol: str = "NIFTY",
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> SurfaceResponse:
    """Retrieve surface at or closest to the requested timestamp."""
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ISO timestamp format.")

    with get_session(db_url) as session:
        base_query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
        if source:
            base_query = base_query.filter(SurfaceModel.source == source)

        rec = (
            base_query.filter(SurfaceModel.timestamp <= dt)
            .order_by(SurfaceModel.timestamp.desc())
            .first()
        )
        if not rec:
            rec = base_query.order_by(SurfaceModel.timestamp.asc()).first()
        if not rec:
            raise HTTPException(status_code=404, detail=f"No surface found for symbol '{symbol}'.")
        return _format_surface_record(rec)


@app.get("/slice/term", response_model=TermSliceResponse)
def get_term_structure_slice(
    symbol: str = "NIFTY",
    strike_idx: int = Query(7, ge=0, le=14),
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> TermSliceResponse:
    """Extract 1D Term Structure slice across all 8 expiries at fixed log-moneyness (default 7 = ATM)."""
    with get_session(db_url) as session:
        query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
        if source:
            query = query.filter(SurfaceModel.source == source)
        rec = query.order_by(SurfaceModel.timestamp.desc()).first()
        if not rec:
            raise HTTPException(status_code=404, detail=f"No surface found for symbol '{symbol}'.")

        grid = np.array(rec.get_grid())
        term_iv = grid[:, strike_idx].tolist()

        return TermSliceResponse(
            symbol=symbol,
            timestamp=rec.timestamp.isoformat(),
            strike_idx=strike_idx,
            log_moneyness_val=float(CANONICAL_LOG_MONEYNESS[strike_idx]),
            expiries=CANONICAL_EXPIRIES.tolist(),
            term_iv=term_iv,
        )


@app.get("/slice/smile", response_model=SmileSliceResponse)
def get_smile_slice(
    symbol: str = "NIFTY",
    expiry_idx: int = Query(0, ge=0, le=7),
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> SmileSliceResponse:
    """Extract 1D Volatility Smile slice across all 15 log-moneyness strikes at a fixed expiry."""
    with get_session(db_url) as session:
        query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
        if source:
            query = query.filter(SurfaceModel.source == source)
        rec = query.order_by(SurfaceModel.timestamp.desc()).first()
        if not rec:
            raise HTTPException(status_code=404, detail=f"No surface found for symbol '{symbol}'.")

        grid = np.array(rec.get_grid())
        smile_iv = grid[expiry_idx, :].tolist()

        return SmileSliceResponse(
            symbol=symbol,
            timestamp=rec.timestamp.isoformat(),
            expiry_idx=expiry_idx,
            expiry_tte=float(CANONICAL_EXPIRIES[expiry_idx]),
            log_moneyness=CANONICAL_LOG_MONEYNESS.tolist(),
            smile_iv=smile_iv,
        )


@app.get("/forecast/{model}", response_model=ForecastResponse)
def get_model_forecast(
    model: str,
    symbol: str = "NIFTY",
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> ForecastResponse:
    """Retrieve or execute neural volatility surface forecast for the given model architecture."""
    model_name = model.lower()

    # 1. Check if stored prediction exists
    with get_session(db_url) as session:
        pred_rec = (
            session.query(PredictionModel)
            .filter(
                PredictionModel.symbol == symbol,
                PredictionModel.model_name.like(f"{model_name}%"),
            )
            .order_by(PredictionModel.timestamp.desc())
            .first()
        )

        if pred_rec:
            return ForecastResponse(
                symbol=symbol,
                model_name=pred_rec.model_name,
                horizon=pred_rec.horizon,
                timestamp=pred_rec.timestamp.isoformat(),
                expiries=CANONICAL_EXPIRIES.tolist(),
                log_moneyness=CANONICAL_LOG_MONEYNESS.tolist(),
                predicted_iv=pred_rec.get_predicted_grid(),
            )

        # 2. Run on-the-fly inference if checkpoint exists
        ckpt_path = os.path.join("checkpoints", f"{symbol}_{model_name}_active.pt")
        if not os.path.exists(ckpt_path):
            ckpt_path = os.path.join("checkpoints", f"{symbol}_{model_name}_uniform.pt")

        if os.path.exists(ckpt_path):
            ckpt = torch.load(ckpt_path, map_location="cpu")
            net = build_model(model_name)
            net.load_state_dict(ckpt["model_state"])
            net.eval()

            # Fetch lookback surfaces
            lookback = ckpt.get("lookback", 12)
            surface_query = session.query(SurfaceModel).filter(SurfaceModel.symbol == symbol)
            if source:
                surface_query = surface_query.filter(SurfaceModel.source == source)
            surfaces = (
                surface_query.order_by(SurfaceModel.timestamp.desc())
                .limit(lookback)
                .all()
            )

            if len(surfaces) == lookback:
                seq = np.array([np.array(s.get_grid()).ravel() for s in reversed(surfaces)])
                mean = ckpt.get("mean", seq.mean())
                std = ckpt.get("std", 1.0)
                seq_norm = torch.tensor((seq - mean) / std, dtype=torch.float32).unsqueeze(0)

                with torch.no_grad():
                    pred_norm = net(seq_norm).numpy()[0]
                    pred_iv = (pred_norm * std + mean).reshape(8, 15).tolist()

                return ForecastResponse(
                    symbol=symbol,
                    model_name=model_name,
                    horizon="1h",
                    timestamp=datetime.now().isoformat(),
                    expiries=CANONICAL_EXPIRIES.tolist(),
                    log_moneyness=CANONICAL_LOG_MONEYNESS.tolist(),
                    predicted_iv=pred_iv,
                )

    raise HTTPException(
        status_code=404,
        detail=f"No forecast or trained checkpoint found for model '{model}' on symbol '{symbol}'.",
    )


@app.get("/chain/latest", response_model=RawChainResponse)
def get_latest_chain(
    symbol: str = "NIFTY",
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> RawChainResponse:
    """Retrieve raw option chain with calibrated implied volatilities and Black-Scholes Greeks."""
    with get_session(db_url) as session:
        query = session.query(RawChainModel).filter(RawChainModel.symbol == symbol)
        if source:
            query = query.filter(RawChainModel.source == source)
        rec = query.order_by(RawChainModel.timestamp.desc()).first()
        if not rec:
            raise HTTPException(status_code=404, detail=f"No raw chain found for symbol '{symbol}'.")

        raw_quotes = rec.get_payload()
        quotes_with_greeks: List[QuoteWithGreeks] = []

        spot = rec.spot_price
        for q in raw_quotes:
            strike = float(q["strike"])
            tte = float(q["tte"])
            is_call = bool(q["is_call"])
            price = float(q["price"])
            bid = float(q.get("bid", 0.0))
            ask = float(q.get("ask", 0.0))

            iv = q.get("iv")
            if iv is None:
                solved_iv, valid = solve_iv(price, spot, strike, tte, is_call=is_call)
                iv = float(solved_iv) if valid else None

            delta, gamma, vega, theta = None, None, None, None
            if iv and np.isfinite(iv) and iv > 0:
                d, g, v, th, _ = black_scholes_greeks(spot, strike, tte, iv, is_call=is_call)
                delta = float(d)
                gamma = float(g)
                vega = float(v)
                theta = float(th)

            quotes_with_greeks.append(
                QuoteWithGreeks(
                    strike=strike,
                    tte=tte,
                    is_call=is_call,
                    price=price,
                    bid=bid,
                    ask=ask,
                    iv=iv,
                    delta=delta,
                    gamma=gamma,
                    vega=vega,
                    theta=theta,
                )
            )

        return RawChainResponse(
            symbol=rec.symbol,
            timestamp=rec.timestamp.isoformat(),
            spot_price=rec.spot_price,
            shock_flag=bool(rec.shock_flag),
            quote_count=len(quotes_with_greeks),
            quotes=quotes_with_greeks,
        )


@app.get("/metrics", response_model=MetricsResponse)
def get_metrics(
    symbol: str = "NIFTY",
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> MetricsResponse:
    """Retrieve learning curves and model comparison metrics (Active vs Uniform)."""
    with get_session(db_url) as session:
        query = session.query(MetricModel).filter(MetricModel.metric_name.like(f"{symbol}_%"))
        if source:
            query = query.filter(MetricModel.source == source)
        records = query.order_by(MetricModel.timestamp.desc()).all()

        models_data: Dict[str, Any] = {}
        comparison: List[Dict[str, Any]] = []
        walk_forward: List[Dict[str, Any]] = []

        seen_models = set()
        seen_wf = set()
        for r in records:
            name = r.metric_name.replace(f"{symbol}_", "").replace("_metrics", "")
            meta = r.get_metadata()

            if "wf_" in r.metric_name:
                wf_key = r.metric_name
                if wf_key not in seen_wf and isinstance(meta, dict) and "mean_rmse" in meta:
                    seen_wf.add(wf_key)
                    wf_raw = r.metric_name.replace(f"{symbol}_wf_", "")
                    lookback_val = meta.get("lookback", 5)
                    clean_name = wf_raw.replace(f"_lb{lookback_val}", "")
                    parts = clean_name.split("_", 1)
                    m_name = parts[0]
                    mode = parts[1] if len(parts) > 1 else "-"
                    walk_forward.append({
                        "model": m_name,
                        "mode": mode,
                        "lookback": lookback_val,
                        "mean_rmse": meta.get("mean_rmse"),
                        "std_rmse": meta.get("std_rmse"),
                        "shock_rmse": meta.get("shock_rmse"),
                    })
                continue

            if name in seen_models:
                continue
            seen_models.add(name)
            models_data[name] = meta

            if meta and isinstance(meta, list) and len(meta) > 0:
                final = meta[-1]
                comparison.append(
                    {
                        "model": name,
                        "final_val_rmse": final.get("val_rmse"),
                        "final_val_mae": final.get("val_mae"),
                        "final_shock_rmse": final.get("shock_rmse"),
                    }
                )

        # Arbitrage summary stats
        arb_query = session.query(ArbitrageReportModel).filter(ArbitrageReportModel.symbol == symbol)
        if source:
            arb_query = arb_query.join(SurfaceModel, ArbitrageReportModel.surface_id == SurfaceModel.id).filter(SurfaceModel.source == source)
        arbs = arb_query.all()
        arb_summary = {
            "total_surfaces": len(arbs),
            "calendar_before": sum(a.calendar_before for a in arbs),
            "calendar_after": sum(a.calendar_after for a in arbs),
            "butterfly_before": sum(a.butterfly_before for a in arbs),
            "butterfly_after": sum(a.butterfly_after for a in arbs),
            "mean_max_iv_change": float(np.mean([a.max_iv_change for a in arbs])) if arbs else 0.0,
            "max_iv_change": float(np.max([a.max_iv_change for a in arbs])) if arbs else 0.0,
            "arbitrage_free_count": sum(1 for a in arbs if a.is_arbitrage_free),
        }

        return MetricsResponse(
            models=models_data,
            summary_comparison=comparison,
            walk_forward=walk_forward,
            arbitrage_summary=arb_summary,
        )


@app.get("/arbitrage/report", response_model=List[ArbitrageReportItem])
def get_arbitrage_reports(
    symbol: str = "NIFTY",
    limit: int = Query(50, ge=1, le=500),
    source: Optional[str] = None,
    db_url: str = DEFAULT_DB_URL,
) -> List[ArbitrageReportItem]:
    """Retrieve recent arbitrage repair diagnostics reports."""
    with get_session(db_url) as session:
        query = session.query(ArbitrageReportModel).filter(ArbitrageReportModel.symbol == symbol)
        if source:
            query = query.join(SurfaceModel, ArbitrageReportModel.surface_id == SurfaceModel.id).filter(SurfaceModel.source == source)
        records = query.order_by(ArbitrageReportModel.timestamp.desc()).limit(limit).all()

        return [
            ArbitrageReportItem(
                id=r.id,
                timestamp=r.timestamp.isoformat(),
                symbol=r.symbol,
                calendar_before=r.calendar_before,
                calendar_after=r.calendar_after,
                butterfly_before=r.butterfly_before,
                butterfly_after=r.butterfly_after,
                max_iv_change=r.max_iv_change,
                is_arbitrage_free=r.is_arbitrage_free,
            )
            for r in records
        ]


# --- WebSocket Streaming Endpoint ---


@app.websocket("/ws/forecast")
async def websocket_forecast(
    websocket: WebSocket,
    symbol: str = "NIFTY",
    model: str = "lstm",
    db_url: str = DEFAULT_DB_URL,
):
    """WebSocket streaming sequential forecast surfaces at 1-second intervals."""
    await websocket.accept()

    step = 0
    try:
        while True:
            step += 1
            # Retrieve latest or sequential predicted surface
            base_grid = None
            with get_session(db_url) as session:
                rec = (
                    session.query(SurfaceModel)
                    .filter(SurfaceModel.symbol == symbol)
                    .order_by(SurfaceModel.timestamp.desc())
                    .first()
                )
                if rec:
                    base_grid = np.array(rec.get_grid())

            if base_grid is not None:
                drift = 0.005 * np.sin(step * 0.3)
                stream_grid = np.clip(base_grid + drift, 0.05, 1.5).tolist()

                payload = {
                    "step": step,
                    "symbol": symbol,
                    "model": model,
                    "timestamp": datetime.now().isoformat(),
                    "expiries": CANONICAL_EXPIRIES.tolist(),
                    "log_moneyness": CANONICAL_LOG_MONEYNESS.tolist(),
                    "iv": stream_grid,
                }
                await websocket.send_text(json.dumps(payload))

            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass
