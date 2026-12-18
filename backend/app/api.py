"""HTTP API. Run:  uvicorn app.api:app --reload"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles

from . import backtest as bt
from .asof import known_at
from .data import tables
from .db import read_table
from .engine import MODELS, group
from .forecast import forecast
from . import drill, snapshot
from .supply import DRAWS

app = FastAPI(title="Destila Plan Readiness")
FRONTEND = Path(os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df.astype(object).where(df.notna(), None).to_dict("records")


def _check(month: str, model: str):
    if model not in MODELS and model not in DRAWS and model != "hindsight":
        raise HTTPException(400, f"unknown model {model}")
    try:
        pd.Timestamp(month + "-01")
    except ValueError:
        raise HTTPException(400, "month must be YYYY-MM")


_calc: dict = {}   # the start-up calculation process, if one is running


@app.on_event("startup")
def start_calculation():
    """Open at once. If any month is not saved yet, work the months out in a separate
    process (December first) while the website shows a 'calculating' page."""
    missing = [m for m in snapshot.FIRST_TO_LAST if m not in snapshot.saved_months()]
    if missing:
        import subprocess
        import sys
        _calc["proc"] = subprocess.Popen([sys.executable, "-m", "app.snapshot", *missing],
                                         cwd=Path(__file__).resolve().parents[1])
    import threading

    def warm():
        from . import inbox
        inbox.inbox()
    threading.Thread(target=warm, daemon=True).start()


@app.get("/api/status")
def status():
    """Which months are ready, and how far the calculation of the others has got."""
    from . import progress
    ready = snapshot.saved_months()
    prog = progress.read()
    proc = _calc.get("proc")
    failed = proc is not None and proc.poll() not in (None, 0)
    months = []
    for m in snapshot.FIRST_TO_LAST:
        p = prog.get(m, {})
        months.append(dict(month=m, ready=m in ready, step="Ready" if m in ready else p.get("step", "Waiting"),
                           done=p.get("done", 0), total=p.get("total", 1)))
    return dict(months=months, all_ready=all(x["ready"] for x in months), failed=failed)


def _snap(month: str, as_of: str):
    _check(month, "F")
    if month not in snapshot.MONTHS or as_of != snapshot.DEFAULT[1]:
        raise HTTPException(404, f"saved months are {', '.join(snapshot.MONTHS)} as of {snapshot.DEFAULT[1]}")
    s = snapshot.saved(month, as_of)
    if s is None:
        raise HTTPException(503, "calculating")
    return s


def _found(x, what):
    if x is None:
        raise HTTPException(404, f"{what} not found in {snapshot.DEFAULT[0]}")
    return x


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/score")
def get_score(month: str = "2026-12", as_of: str = "2026-12-15", model: str = "F"):
    """Score for a month as of a date, with rollups by day, order and product."""
    _check(month, model)
    fc = forecast(known_at(tables(), as_of), month, model)
    r = fc.result
    return dict(summary=fc.summary(),
                by_day=_records(group(fc.lines, ["build_date"])),
                by_order=_records(group(fc.lines, ["so_id"])),
                by_product=_records(group(fc.lines, ["fg_code"])),
                lines=_records(fc.lines),
                blockers=_records(r.blockers))


@app.get("/api/month")
def get_month(month: str = "2026-12", as_of: str = "2026-12-15"):
    """The month screen, from the saved forecast: every screen reads the same numbers."""
    return drill.month(_snap(month, as_of))


@app.get("/api/day/{date}")
def get_day(date: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.day(_snap(month, as_of), date), f"plan day {date}")


@app.get("/api/order/{so_id}")
def get_order(so_id: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.order(_snap(month, as_of), so_id), f"order {so_id}")


@app.get("/api/order/{so_id}/product/{fg_code}")
def get_product(so_id: str, fg_code: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.product(_snap(month, as_of), so_id, fg_code), f"{fg_code} on {so_id}")


@app.get("/api/po/{po_id}")
def get_po(po_id: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.po(_snap(month, as_of), po_id), f"PO {po_id}")


@app.get("/api/supplier/{vendor_id}")
def get_supplier(vendor_id: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.supplier(_snap(month, as_of), vendor_id), f"supplier {vendor_id}")


@app.get("/api/whatif/orders")
def get_whatif_orders(month: str = "2026-12", as_of: str = "2026-12-15"):
    return drill.whatif_orders(_snap(month, as_of))


@app.get("/api/whatif/options/{so_id}")
def get_whatif_options(so_id: str, month: str = "2026-12", as_of: str = "2026-12-15"):
    return _found(drill.whatif_options(_snap(month, as_of), so_id), f"order {so_id}")


@app.get("/api/months")
def get_months():
    """Months on the picker, each saved at start-up."""
    return dict(months=snapshot.MONTHS, as_of=snapshot.DEFAULT[1], default=snapshot.DEFAULT[0])


@app.get("/api/data-problems")
def get_data_problems():
    return drill.data_problems()


@app.get("/api/inbox")
def get_inbox():
    from . import inbox
    return inbox.inbox()


@app.get("/api/trust")
def get_trust():
    """The back-test behind the score (python -m app.trust writes it)."""
    f = Path(__file__).resolve().parent / "results" / "trust.json"
    if not f.exists():
        raise HTTPException(404, "run python -m app.trust first")
    import json
    return json.loads(f.read_text())


class WhatIf(BaseModel):
    so_id: str
    actions: list[dict]   # [{"kind": "approve", "po_id": "PO-5247"}] or {"kind": "date", "source": "PO-5247-1", "date": "2026-12-20"}
    month: str = "2026-12"
    as_of: str = "2026-12-15"


@app.post("/api/whatif")
def post_whatif(w: WhatIf):
    """Re-run only this order with the actions done (about 0.2 s); the rest of the month stays as saved."""
    snap = _snap(w.month, w.as_of)
    if w.so_id not in set(snap.lines.so_id):
        raise HTTPException(404, f"order {w.so_id} has no plan in {w.month}")
    r = snapshot.what_if(snap, w.so_id, w.actions)
    moved = set()
    for a in w.actions:   # parts this what-if already changes
        if a.get("rm_code"):
            moved.add(a["rm_code"])
        src = a.get("source") or a.get("po_id")
        if src:
            moved |= set(snap.state.po.loc[snap.state.po.po_id == "-".join(src.split("-")[:2]), "rm_code"])
            moved |= set(snap.state.receipts.loc[snap.state.receipts.receipt_id == src, "rm_code"])
        moved |= set(a.get("parts", []))
    r["still_short"] = drill.short_parts(snap, w.so_id, moved)[:5]
    return r


@app.get("/api/backtest")
def get_backtest(month: str = "2026-11", as_of: str | None = None, model: str = "F"):
    _check(month, model)
    r = bt.run(tables(), month, as_of, model)
    return {k: (_records(v) if isinstance(v, pd.DataFrame) else v) for k, v in r.items()}


@app.get("/api/data-issues")
def data_issues(code: str | None = Query(None)):
    df = read_table("data_issues")
    summary = df.groupby(["code", "action"]).size().reset_index(name="rows")
    if code:
        df = df[df.code == code]
    return dict(summary=_records(summary), rows=_records(df.head(500)))


# The built React app, served from the same address (mounted last so /api wins).
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
