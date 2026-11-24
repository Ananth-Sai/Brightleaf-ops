from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


def _build_engine() -> Engine:
    """Connect to PostgreSQL if available; fall back to local SQLite if Docker/Postgres is down."""
    url = settings.database_url
    if url.startswith("postgresql"):
        try:
            pg_engine = create_engine(
                url,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 2},
            )
            with pg_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return pg_engine
        except Exception:
            sqlite_url = "sqlite:///./brightleaf.db"
            return create_engine(
                sqlite_url,
                connect_args={"check_same_thread": False},
            )
    return create_engine(url)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
