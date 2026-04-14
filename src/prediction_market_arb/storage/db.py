"""Database engine/session helpers."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from prediction_market_arb.storage.tables import Base


def make_engine(database_url: str) -> Engine:
    """Build SQLAlchemy engine."""

    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, future=True, connect_args=connect_args)


def init_db(engine: Engine) -> None:
    """Create all tables if absent."""

    Base.metadata.create_all(engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create configured sessionmaker."""

    return sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
