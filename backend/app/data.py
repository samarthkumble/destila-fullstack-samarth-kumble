"""Load the cleaned tables from Postgres once per process."""
from functools import lru_cache

from .db import read_table
from .load import TABLES


@lru_cache
def tables() -> dict:
    return {t: read_table(t) for t in TABLES}
