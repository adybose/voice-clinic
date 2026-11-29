"""SQLite engine and sessions (SQLModel)."""

from collections.abc import Iterator

from sqlalchemy import Engine, event
from sqlmodel import Session, SQLModel, create_engine

from clinic_api.config import get_settings

_engine: Engine | None = None


def make_engine(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        path = get_settings().clinic_db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        _engine = make_engine(f"sqlite:///{path}")
    return _engine


def set_engine(engine: Engine | None) -> None:
    """Swap the engine (tests use a temporary database)."""
    global _engine
    _engine = engine


def init_db() -> None:
    import clinic_api.models  # noqa: F401  registers the tables

    SQLModel.metadata.create_all(get_engine())


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
