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


def migrate_add_columns(engine: Engine) -> list[str]:
    """Add columns that exist in the models but not yet in the SQLite file.

    Add-only and SQLite-only: enough to keep prototype data across schema
    additions. New columns must be nullable. Missing indexes are created too.
    Returns the "table.column" names that were added."""
    added = []
    present = []
    with engine.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            existing = {row[1] for row in conn.exec_driver_sql(f'PRAGMA table_info("{table.name}")')}
            if not existing:
                continue  # create_all makes new tables
            present.append(table)
            for column in table.columns:
                if column.name in existing:
                    continue
                if not column.nullable:
                    raise RuntimeError(f"cannot add NOT NULL column {table.name}.{column.name}; reset the database")
                col_type = column.type.compile(dialect=engine.dialect)
                conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}')
                added.append(f"{table.name}.{column.name}")
        for table in present:
            for index in table.indexes:
                index.create(conn, checkfirst=True)
    return added


def init_db() -> None:
    import clinic_api.models  # noqa: F401  registers the tables

    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    migrate_add_columns(engine)


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
