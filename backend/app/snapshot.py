"""Calculate the forecast once and save it, so screens open in a second or two.

`python -m app.snapshot` (run after app.load) builds the snapshot for the default
month and as-of date and stores it in the database (table core_snapshot /
core.snapshot). The API loads it at start-up. Every screen reads from this one
object, so the same number is the same everywhere.

Rounding rule: units are rounded once, per plan line. Days, orders, products and
the month are sums of those rounded lines, so totals always add up.
"""
from __future__ import annotations

import pickle
import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sqlalchemy import Column, LargeBinary, MetaData, String, Table, select

import dataclasses

from . import chase, startnow
from .asof import State, known_at
from .data import tables
from .db import engine, is_sqlite
from .forecast import forecast
from . import actions
from .chase import order_need
from .whatif import run_order

MODEL, SEED = "F", 0
DEFAULT = ("2026-12", "2026-12-15")
MONTHS = ["2026-10", "2026-11", "2026-12", "2027-01"]   # all saved at start-up, as of DEFAULT[1]
FIRST_TO_LAST = ["2026-12", "2027-01", "2026-11", "2026-10"]   # December first: it is the one people open


@dataclass
class Snapshot:
    month: str
    as_of: str
    model: str
    lines: pd.DataFrame            # per plan line of the month, rounded units
    line_draws: np.ndarray         # units per line per simulated month
    month_draws_units: np.ndarray  # month units per simulated month
    events: list                   # supply draws, for what-if
    parts: pd.DataFrame            # per (order, part): expected units held back
    chase: list
    plan_mistakes: list
    catch_up_units: float
    po_month_end_chance: dict = field(default_factory=dict)  # po_line_id -> chance usable by month end
    draft: bool = False            # the month's plan is a draft (January)
    past: bool = False             # the month ended before as_of: numbers are what was built
    start_now: list = field(default_factory=list)  # draft month: what to start now, last safe day
    state: State | None = None     # rebuilt on load (cheap), not stored

    # ------------------------------------------------------------- numbers
    @property
    def planned(self):
        return int(self.lines.planned_qty.sum())

    def totals(self, df: pd.DataFrame) -> dict:
        planned, built, exp = int(df.planned_qty.sum()), int(df.built.sum()), int(df.expected.sum())
        priced = df.unit_price.notna()
        return dict(planned=planned, built=built, still_expected=exp - built, will_miss=planned - exp,
                    expected=exp, score=exp / planned if planned else None,
                    rupees_at_risk=round(float(df.loc[priced, "rupees_at_risk"].sum())),
                    unpriced_units_at_risk=int(df.loc[~priced, "will_miss"].sum()))

    def score_range(self, units: np.ndarray | None = None):
        u = self.month_draws_units if units is None else units
        return float(np.percentile(u, 10) / self.planned), float(np.percentile(u, 90) / self.planned)


def build(month: str, as_of: str, progress=None) -> Snapshot:
    t = tables()
    state = known_at(t, as_of)
    month_start = pd.Timestamp(month + "-01")
    month_end = month_start + pd.offsets.MonthEnd(0)
    draft = not ((state.plan.build_date >= month_start) & (state.plan.build_date <= month_end)).any()
    if draft:   # no final plan yet: use the draft (January), and say so on every screen
        p = t["production_plan"]
        d = p[(p.plan_status == "draft") & p.valid & (p.build_date >= month_start) & (p.build_date <= month_end)]
        state = dataclasses.replace(state, plan=pd.concat([state.plan, d], ignore_index=True))
    past = month_end < pd.Timestamp(as_of)
    if past:    # nothing left to simulate: what was really built BY MONTH END (the score's rule)
        state = known_at(t, month_end + pd.Timedelta(days=1))
        fc = forecast(state, month, "A")
        fc.line_draws = fc.lines.forecast_built.to_numpy(dtype=float)[:, None]
        fc.events, fc.parts = [[]], fc.parts.iloc[0:0]
    else:
        fc = forecast(state, month, MODEL, seed=SEED, progress=progress)
    lines = fc.lines.copy()
    lines["built"] = lines.built_before.round().astype(int)
    lines["expected"] = np.maximum(lines.forecast_built.round(), lines.built).astype(int)
    lines["will_miss"] = (lines.planned_qty - lines.expected).astype(int)
    lines["still_expected"] = lines.expected - lines.built
    lines["rupees_at_risk"] = lines.will_miss * lines.unit_price
    lines = lines.reset_index(drop=True)

    items, mistakes = chase.build(state, t, fc, month, lines, progress=progress)
    chance = {}
    for ev in fc.events:
        for e in ev:
            if e.source.startswith("PO-"):
                chance[e.source] = chance.get(e.source, 0) + (e.date <= month_end) / len(fc.events)
    snap = Snapshot(month, as_of, MODEL if not past else "built", lines, fc.line_draws, fc.line_draws.sum(0),
                    fc.events, fc.parts, items, mistakes, float(fc.result.catch_up_units), chance,
                    draft=draft, past=past, start_now=startnow.build(state, t, month) if draft else [])
    snap.state = state
    return snap


# ------------------------------------------------------------- save / load
def _table():
    meta = MetaData(schema=None if is_sqlite() else "core")
    name = "core_snapshot" if is_sqlite() else "snapshot"
    return Table(name, meta, Column("key", String, primary_key=True), Column("blob", LargeBinary))


def save(snap: Snapshot) -> None:
    tbl = _table()
    tbl.metadata.create_all(engine())
    state, snap.state = snap.state, None
    blob = pickle.dumps(snap)
    snap.state = state
    key = f"{snap.month}|{snap.as_of}|{MODEL}"
    with engine().begin() as con:
        con.execute(tbl.delete().where(tbl.c.key == key))
        con.execute(tbl.insert().values(key=key, blob=blob))


_cache: dict = {}


def clear() -> None:
    """Forget every saved month (the data was reloaded)."""
    tbl = _table()
    tbl.metadata.create_all(engine())
    with engine().begin() as con:
        con.execute(tbl.delete())
    _cache.clear()


def saved_months(as_of: str = DEFAULT[1]) -> set:
    tbl = _table()
    tbl.metadata.create_all(engine())
    with engine().connect() as con:
        keys = [r[0] for r in con.execute(select(tbl.c.key))]
    return {k.split("|")[0] for k in keys if k.split("|")[1] == as_of}


def saved(month: str = DEFAULT[0], as_of: str = DEFAULT[1]) -> Snapshot | None:
    """The saved snapshot, or None if it was never calculated."""
    key = f"{month}|{as_of}|{MODEL}"
    if key in _cache:
        return _cache[key]
    tbl = _table()
    tbl.metadata.create_all(engine())
    with engine().connect() as con:
        row = con.execute(select(tbl.c.blob).where(tbl.c.key == key)).first()
    if not row:
        return None
    snap = pickle.loads(row[0])
    me = pd.Timestamp(month + "-01") + pd.offsets.MonthEnd(0)
    snap.state = known_at(tables(), me + pd.Timedelta(days=1) if snap.past else as_of)
    if snap.draft:
        t, ms = tables(), pd.Timestamp(month + "-01")
        p = t["production_plan"]
        d = p[(p.plan_status == "draft") & p.valid & (p.build_date >= ms) & (p.build_date <= ms + pd.offsets.MonthEnd(0))]
        snap.state = dataclasses.replace(snap.state, plan=pd.concat([snap.state.plan, d], ignore_index=True))
    _cache[key] = snap
    return snap


def get(month: str = DEFAULT[0], as_of: str = DEFAULT[1]) -> Snapshot:
    """Saved snapshot (built and saved on first use if missing)."""
    key = f"{month}|{as_of}|{MODEL}"
    snap = saved(month, as_of)
    if snap is None:
        snap = build(month, as_of)
        save(snap)
        _cache[key] = snap
    return snap


# ------------------------------------------------------------- what-if
def what_if(snap: Snapshot, so: str, acts: list[dict]) -> dict:
    """Re-run only order `so` with the actions done (see actions.py); everything else stays as saved.
    acts: [{"kind": "approve"|"chase", "po_id"}, {"kind": "new_po"|"qc", "parts": [rm]},
           {"kind": "date", "source": po_line_id or receipt_id, "date"}, {"kind": "date", "rm_code", "date", "qty"?}]"""
    rows = np.where(snap.lines.so_id.to_numpy() == so)[0]
    month_end = pd.Timestamp(snap.month + "-01") + pd.offsets.MonthEnd(0)
    events = actions.apply(snap.state, snap.events, so, acts, order_need(snap.state, so, month_end))
    new = run_order(snap.state, snap.month, so, events)
    old_units = snap.line_draws[rows].sum(0)
    new_units = new.sum(0) if new.size else np.zeros_like(old_units)
    month_units = snap.month_draws_units - old_units + new_units
    lo, hi = snap.score_range(month_units)
    before = snap.totals(snap.lines)
    order_before = int(snap.lines.iloc[rows].expected.sum())
    # same rounding as the saved lines: per line, never below what is already built
    built = snap.lines.iloc[rows].built.to_numpy()
    order_after = int(np.maximum(np.round(new.mean(1)), built).sum()) if new.size else order_before
    expected = before["expected"] - order_before + order_after
    return dict(so_id=so, actions=acts,
                order_planned=int(snap.lines.iloc[rows].planned_qty.sum()),
                order_expected_before=order_before, order_expected_after=order_after,
                month_expected_before=before["expected"], month_expected_after=expected,
                score_before=before["score"], score_after=expected / snap.planned,
                score_low_before=snap.score_range()[0], score_high_before=snap.score_range()[1],
                score_low_after=lo, score_high_after=hi)


def _build_for_pool(month: str) -> Snapshot:
    from . import progress as pg
    s = build(month, DEFAULT[1], progress=lambda step, done, total: pg.report(month, step, done, total))
    pg.report(month, "Saving", 1, 1)
    s.state = None   # rebuilt on load; keeps the hand-over between processes small
    return s


if __name__ == "__main__":
    # import by name so the saved object refers to app.snapshot.Snapshot, not __main__
    import os
    from concurrent.futures import ProcessPoolExecutor, as_completed

    from app import snapshot as m
    from app import progress as pg
    months = sys.argv[1:] or m.FIRST_TO_LAST
    pg.clear()
    for month in months:
        pg.report(month, "Waiting", 0, 1)
    def done(month, s):
        m.save(s)
        pg.report(month, "Ready", 1, 1)
        tot = s.totals(s.lines)
        print(f"Saved {month} as of {DEFAULT[1]}{' (draft plan)' if s.draft else ''}{' (month over)' if s.past else ''}: "
              f"{tot['score']:.1%} of {tot['planned']:,} units; chase list {len(s.chase)} items, "
              f"plan mistakes {len(s.plan_mistakes)}, start now {len(s.start_now)}", flush=True)

    # the first month (December) alone, so it gets the whole machine and is ready first
    first, rest = months[0], months[1:]
    done(first, m._build_for_pool(first))
    # then the other months side by side, each saved as soon as it is done
    if rest:
        with ProcessPoolExecutor(max_workers=min(len(rest), os.cpu_count() or 1, 3)) as pool:
            jobs = {pool.submit(m._build_for_pool, month): month for month in rest}
            for job in as_completed(jobs):
                done(jobs[job], job.result())
