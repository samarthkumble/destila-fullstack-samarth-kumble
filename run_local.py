"""Run everything without Docker or Postgres (SQLite file). Works on Windows, macOS, Linux.

    python run_local.py                      # data/ folder next to this file
    python run_local.py C:\\path\\to\\data   # or give the data folder
    python run_local.py --backtest           # also print the back-tests (adds several minutes)

Installs the Python packages, builds the screens (if Node.js is installed), loads the
data, runs the tests, then serves http://localhost:8000 straight away; the months are
worked out in the background (December first) and saved.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
backend = root / "backend"
args = [a for a in sys.argv[1:] if not a.startswith("--")]
data = Path(args[0]).resolve() if args else root / "data"
if not (data / "tables").is_dir():
    sys.exit(f"No tables/ folder in {data}. Copy the take-home data/ folder there, or pass its path.")

env = dict(os.environ, DATA_DIR=str(data),
           DATABASE_URL=os.environ.get("DATABASE_URL", "sqlite:///" + (backend / "destila.db").as_posix()))


def run(*args):
    print(">", " ".join(args), flush=True)
    subprocess.run([sys.executable, *args], cwd=backend, env=env, check=True)


run("-m", "pip", "install", "-q", "-r", "requirements.txt")
npm = shutil.which("npm")
if npm:   # build the screens (needs Node.js); without it only the API runs
    print("> npm install && npm run build", flush=True)
    subprocess.run([npm, "install", "--silent"], cwd=root / "frontend", check=True)
    subprocess.run([npm, "run", "build"], cwd=root / "frontend", check=True)
    env["FRONTEND_DIST"] = str(root / "frontend" / "dist")
else:
    print("Node.js not found: skipping the screens, the API still runs.")
run("-m", "app.load")
if "--backtest" in sys.argv:
    run("-m", "app.backtest", "A", "G", "H", "F")
run("-m", "pytest", "-q", "-p", "no:cacheprovider")
print("Open http://localhost:8000 now (Ctrl+C to stop). It shows progress while the months are worked out.")
run("-m", "uvicorn", "app.api:app", "--port", "8000")
