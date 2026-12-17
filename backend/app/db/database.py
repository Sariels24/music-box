from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=5000;")
    finally:
        cursor.close()


def create_db_engine(db_path: Path | None = None) -> Engine:
    target_path = db_path or settings.db_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{target_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine: Engine | None = None) -> None:
    from app.db import models  # noqa: F401
    from app.db.seed import seed_default_taxonomy

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)

    # Lightweight additive migration for existing SQLite databases
    with eng.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(tag_dimensions)")).all()}
        if "is_visible" not in cols:
            conn.execute(text("ALTER TABLE tag_dimensions ADD COLUMN is_visible BOOLEAN NOT NULL DEFAULT 1"))

    with sessionmaker(bind=eng, autoflush=False, autocommit=False)() as session:
        seed_default_taxonomy(session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
