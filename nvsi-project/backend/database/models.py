"""SQLAlchemy database models for NVSI volatility forecasting system."""

from datetime import datetime
from typing import Any, Dict
import json
from sqlalchemy import (
    Column,
    Integer,
    Float,
    String,
    Boolean,
    DateTime,
    Text,
    ForeignKey,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class RawChainModel(Base):
    """Raw option chain snapshot table."""

    __tablename__ = "raw_chains"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    spot_price = Column(Float, nullable=False)
    shock_flag = Column(Boolean, default=False, nullable=False)
    shock_flag_v2 = Column(Boolean, default=False, nullable=True)
    source = Column(String(32), default="synthetic", server_default="synthetic", nullable=False, index=True)
    payload = Column(Text, nullable=False)  # JSON serialized quotes
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def get_payload(self) -> Dict[str, Any]:
        return json.loads(self.payload)


class SurfaceModel(Base):
    """Standardized 8x15 volatility surface tensor table."""

    __tablename__ = "surfaces"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    source = Column(String(32), default="synthetic", server_default="synthetic", nullable=False, index=True)
    grid = Column(Text, nullable=False)  # JSON serialized 8x15 float array
    shock_flag = Column(Boolean, default=False, nullable=False)
    shock_flag_v2 = Column(Boolean, default=False, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    arbitrage_reports = relationship("ArbitrageReportModel", back_populates="surface")

    def get_grid(self) -> Any:
        return json.loads(self.grid)


class PredictionModel(Base):
    """Neural surface forecast predictions table."""

    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    surface_id = Column(Integer, ForeignKey("surfaces.id"), nullable=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    horizon = Column(String(32), nullable=False)  # e.g., '1h', '1d', '5d'
    predicted_grid = Column(Text, nullable=False)  # JSON serialized predicted tensor
    model_name = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def get_predicted_grid(self) -> Any:
        return json.loads(self.predicted_grid)


class MetricModel(Base):
    """System performance, forecast evaluation, and quant metrics table."""

    __tablename__ = "metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    metric_name = Column(String(64), nullable=False, index=True)
    metric_value = Column(Float, nullable=False)
    source = Column(String(32), default="synthetic", server_default="synthetic", nullable=True, index=True)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def get_metadata(self) -> Any:
        return json.loads(self.metadata_json) if self.metadata_json else {}


class ArbitrageReportModel(Base):
    """Arbitrage diagnostics and repair metrics table."""

    __tablename__ = "arbitrage_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    surface_id = Column(Integer, ForeignKey("surfaces.id"), nullable=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    calendar_before = Column(Integer, nullable=False)
    calendar_after = Column(Integer, nullable=False)
    butterfly_before = Column(Integer, nullable=False)
    butterfly_after = Column(Integer, nullable=False)
    max_iv_change = Column(Float, nullable=False)
    is_arbitrage_free = Column(Boolean, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    surface = relationship("SurfaceModel", back_populates="arbitrage_reports")
