"""Database engine and session management for NVSI."""

from contextlib import contextmanager
from typing import Generator, Optional
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session

from config import DEFAULT_DB_URL
from database.models import Base

_engine = None
_session_factory = None


def get_engine(db_url: Optional[str] = None):
    """Retrieve or create SQLAlchemy engine."""
    global _engine, _session_factory
    url = db_url or DEFAULT_DB_URL
    if _engine is None or str(_engine.url) != url:
        _engine = create_engine(
            url,
            connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
            echo=False,
        )
        _session_factory = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def init_db(db_url: Optional[str] = None) -> None:
    """Initialize database schema, creating all tables if they do not exist."""
    engine = get_engine(db_url)
    Base.metadata.create_all(engine)

    # Backward-compatible migration: ensure 'source' column exists in existing tables
    inspector = inspect(engine)
    for table_name in ["surfaces", "raw_chains", "metrics"]:
        if table_name in inspector.get_table_names():
            cols = [c["name"] for c in inspector.get_columns(table_name)]
            if "source" not in cols:
                with engine.begin() as conn:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN source VARCHAR(32) DEFAULT 'synthetic'")
                    )


@contextmanager
def get_session(db_url: Optional[str] = None) -> Generator[Session, None, None]:
    """Transactional session context manager.

    Automatically commits transaction on normal exit, rolls back on exception,
    and cleanly closes the session.
    """
    global _session_factory
    get_engine(db_url)
    session: Session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
