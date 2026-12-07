import logging
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

logger = logging.getLogger("mediagent.database")


class Base(DeclarativeBase):
    pass


def _create_active_engine():
    """Connect to PostgreSQL first; fall back to local SQLite only if configured and Postgres is unreachable."""
    pg_url = settings.DATABASE_URL
    if pg_url.startswith("postgresql"):
        try:
            eng = create_engine(pg_url, pool_pre_ping=True, pool_size=5, max_overflow=10)
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Connected to PostgreSQL database.")
            return eng, "postgresql"
        except Exception as exc:
            if not settings.AUTO_SQLITE_FALLBACK:
                raise RuntimeError(f"PostgreSQL connection failed: {exc}") from exc
            logger.warning(
                "PostgreSQL unavailable (%s). Falling back to local SQLite at %s",
                exc,
                settings.sqlite_path,
            )

    sqlite_url = f"sqlite:///{settings.sqlite_path.as_posix()}"
    eng = create_engine(sqlite_url, connect_args={"check_same_thread": False})
    return eng, "sqlite_fallback"


engine, ACTIVE_DB_BACKEND = _create_active_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
