"""Settings read from environment variables, with defaults for local runs."""
import os
from pathlib import Path

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://postgres@/destila?host=/tmp/pg"
)
# Folder holding tables/*.csv (and bonus/). Never committed to git.
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
