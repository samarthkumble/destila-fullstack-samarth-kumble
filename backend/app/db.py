"""Database connection helpers. Works with Postgres (default) or SQLite (no-Docker run).

Postgres keeps two schemas, raw and core. SQLite has no schemas, so the same
tables are named raw_<table> and core_<table> instead.
"""
from functools import lru_cache

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from . import config


@lru_cache
def engine() -> Engine:
    return create_engine(config.DATABASE_URL, future=True)


def is_sqlite() -> bool:
    return engine().dialect.name == "sqlite"


def _where(schema: str, name: str) -> tuple[str | None, str]:
    return (None, f"{schema}_{name}") if is_sqlite() else (schema, name)


def create_schemas() -> None:
    if not is_sqlite():
        with engine().begin() as con:
            con.execute(text("CREATE SCHEMA IF NOT EXISTS raw"))
            con.execute(text("CREATE SCHEMA IF NOT EXISTS core"))


def write_table(df: pd.DataFrame, name: str, schema: str = "core") -> None:
    sch, tbl = _where(schema, name)
    df.to_sql(tbl, engine(), schema=sch, if_exists="replace", index=False)


def read_table(name: str, schema: str = "core") -> pd.DataFrame:
    """Read one cleaned table."""
    sch, tbl = _where(schema, name)
    return pd.read_sql_table(tbl, engine(), schema=sch)
