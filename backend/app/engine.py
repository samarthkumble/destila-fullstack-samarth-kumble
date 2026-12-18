"""Plan Readiness Score engine.

Idea in one line: a product can only be built from parts that have passed
quality check, so we simulate the rest of the month day by day:
  1. Start with the parts usable today (passed QC minus what builds used).
  2. Add parts on the day the supply model says they become usable.
  3. Each working day, build every plan line that is due (oldest first, never
     early) as far as its scarcest part allows.
The share of the month's planned units built by month end is the score.

The only thing that changes between score versions is the supply model:
when will each open PO really deliver, and how much of it will pass QC.
  - Model A (baseline): trust the supplier's promised date, everything passes.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .allocate import allocate
from .asof import State


# ---------------------------------------------------------------- supply models
@dataclass
class Supply:
    """A quantity of one part for one order, usable from `date`."""
    so_id: str
    rm_code: str
    date: pd.Timestamp
    qty: float
    source: str  # po_line_id or receipt_id


def supply_promises(state: State) -> list[Supply]:
    """Model A: open PO quantity arrives on its promised date (or today if overdue);
    receipts waiting for quality check pass in full today."""
    today = state.as_of
    out = []
    waiting = state.receipts[~state.receipts.checked]
    for r in waiting.itertuples():
        out.append(Supply(r.so_id, r.rm_code, today, float(r.qty), r.receipt_id))
    for r in state.po.itertuples():
        left = float(r.qty) - float(r.qty_received)
        if left > 0:
            out.append(Supply(r.so_id, r.rm_code, max(r.promised_date, today), left, r.po_line_id))
    return out


MODELS = {"A": supply_promises}


# ---------------------------------------------------------------- the simulation
@dataclass
class Result:
    month: str
    as_of: pd.Timestamp
    model: str
    lines: pd.DataFrame                     # one row per plan line of the month
    blockers: pd.DataFrame                  # parts holding back each line at month end
    catch_up_units: float                   # last month's lines built this month (forecast)
    summary: dict = field(default_factory=dict)
    limiting: dict = field(default_factory=dict)  # plan_line_id -> [(part, qty short)]


def usable_now(state: State) -> dict[tuple, float]:
    """Usable stock per (order, part): passed QC before as_of, minus parts used by builds."""
    pool = defaultdict(float)
    passed = state.receipts[state.receipts.checked]
    for (so, rm), q in passed.groupby(["so_id", "rm_code"]).qty_passed.sum().items():
        pool[(so, rm)] += float(q)
    used = state.builds.merge(state.bom[["fg_code", "rm_code", "qty_per_fg"]], on="fg_code")
    used = (used.built_qty * used.qty_per_fg).groupby([used.so_id, used.rm_code]).sum()
    for (so, rm), q in used.items():
        pool[(so, rm)] -= float(q)
    return {k: max(v, 0.0) for k, v in pool.items()}


def working_days(start, end) -> list[pd.Timestamp]:
    """Mon-Sat; the factory never builds on Sunday in the data."""
    return [d for d in pd.date_range(start, end, freq="D") if d.dayofweek != 6]


@dataclass
class Prep:
    """Everything about a month that does not depend on the supply draw. Built once,
    then `simulate` runs fast for each draw (and for each what-if)."""
    month_start: pd.Timestamp
    month_end: pd.Timestamp
    plan: pd.DataFrame
    done: pd.DataFrame
    rows: list
    remaining0: dict
    parts_of: dict
    pending: set
    pool0: dict
    days: list
    month_ids: list = None         # plan lines OF THE MONTH, in plan order (for month_built)
    month_built0: np.ndarray = None


def prepare(state: State, month: str, until=None) -> Prep:
    month_start = pd.Timestamp(month + "-01")
    month_end = month_start + pd.offsets.MonthEnd(0)
    if until is not None:          # score only part of the month (e.g. December up to the 14th)
        month_end = min(month_end, pd.Timestamp(until))
    plan = state.plan[state.plan.build_date <= month_end].copy()
    alloc = allocate(plan, state.builds)
    done = alloc.dropna(subset=["plan_line_id"])
    plan["built_before"] = plan.plan_line_id.map(done.groupby("plan_line_id").qty.sum()).fillna(0.0)
    plan["on_day_before"] = plan.plan_line_id.map(
        done[done.build_date <= done.plan_date].groupby("plan_line_id").qty.sum()).fillna(0.0)
    plan["remaining"] = plan.planned_qty - plan.built_before
    bom = state.bom[~state.bom.rm_code.isin(state.consumables)]
    order = plan.sort_values(["build_date", "plan_line_id"])
    m = plan[plan.build_date >= month_start]
    return Prep(month_start, month_end, plan, done,
                list(order[["plan_line_id", "so_id", "fg_code", "build_date"]].itertuples(index=False)),
                dict(zip(plan.plan_line_id, plan.remaining)),
                {fg: list(zip(g.rm_code, g.qty_per_fg)) for fg, g in bom.groupby("fg_code")},
                set(state.bom.loc[state.bom.bom_status != "approved", "fg_code"]),
                usable_now(state), working_days(state.as_of, month_end),
                list(m.plan_line_id), m.built_before.to_numpy(dtype=float))


def simulate(prep: Prep, events: list[Supply]):
    """Day by day to month end. Returns (units built per line per day, parts short per line)."""
    pool = defaultdict(float, prep.pool0)
    events = sorted(events, key=lambda s: s.date)
    ei = 0
    remaining = dict(prep.remaining0)
    sim = defaultdict(list)          # plan_line_id -> [(day, units)]
    limiting = {}                    # plan_line_id -> parts short at the last attempt
    # A line that could not be built is only tried again once its order's parts change
    # (a delivery, or another line of the order using parts). Same result, far less work.
    version = defaultdict(int)       # so_id -> changes to its parts so far
    stuck_at = {}                    # plan_line_id -> version when it last could build nothing
    for day in prep.days:
        while ei < len(events) and events[ei].date <= day:
            e = events[ei]
            pool[(e.so_id, e.rm_code)] += e.qty
            version[e.so_id] += 1
            ei += 1
        for pl, so, fg, due in prep.rows:
            if due > day:
                break      # rows are sorted by build date: nothing later is due yet
            if remaining[pl] <= 0 or stuck_at.get(pl) == version[so]:
                continue
            if fg in prep.pending:
                limiting[pl] = [("(BOM)", 0.0)]
                stuck_at[pl] = version[so]
                continue
            parts = prep.parts_of.get(fg, [])
            can = min([remaining[pl]] + [math.floor(pool[(so, rm)] / q) for rm, q in parts])
            if can > 0:
                for rm, q in parts:
                    pool[(so, rm)] -= can * q
                remaining[pl] -= can
                sim[pl].append((day, float(can)))
                version[so] += 1
            else:
                stuck_at[pl] = version[so]
            if remaining[pl] > 0:
                limiting[pl] = [(rm, remaining[pl] * q - pool[(so, rm)])
                                for rm, q in parts if pool[(so, rm)] < remaining[pl] * q]
    return sim, limiting


def month_built(prep: Prep, sim) -> np.ndarray:
    """Units built by month end for each plan line OF THE MONTH (fast path for what-if)."""
    return prep.month_built0 + np.array([sum(u for _, u in sim.get(pl, ())) for pl in prep.month_ids], dtype=float)


def score(state: State, month: str, model: str = "A", events: list[Supply] | None = None,
          explain: bool = True, until=None, prep: Prep | None = None) -> Result:
    """Score `month` as of state.as_of. `events` overrides the supply model (used by the
    learned models and the hindsight check)."""
    prep = prep or prepare(state, month, until)
    month_start, month_end, today = prep.month_start, prep.month_end, state.as_of
    events = events if events is not None else MODELS[model](state)
    sim, limiting = simulate(prep, events)
    plan, done = prep.plan.copy(), prep.done

    plan["forecast_built"] = plan.built_before + plan.plan_line_id.map(
        lambda pl: sum(u for _, u in sim.get(pl, [])))
    plan["forecast_on_day"] = plan.on_day_before + [
        sum(u for d, u in sim.get(pl, []) if d <= due) for pl, due in zip(plan.plan_line_id, plan.build_date)]

    in_month = plan.build_date >= month_start
    catch_up = float((plan.loc[~in_month, "forecast_built"] - plan.loc[~in_month, "built_before"]).sum()) \
        + float(done[(done.build_date >= month_start) & (done.plan_date < month_start)].qty.sum())

    lines = plan[in_month].copy()
    price = state.so_lines.set_index(["so_id", "fg_code"]).unit_price
    lines["unit_price"] = [price.get((s, f)) for s, f in zip(lines.so_id, lines.fg_code)]
    lines["units_short"] = lines.planned_qty - lines.forecast_built
    lines["value_at_risk"] = lines.units_short * lines.unit_price

    blockers = _explain(state, lines, limiting, month_end) if explain else pd.DataFrame()
    res = Result(month, today, model, lines.reset_index(drop=True), blockers, catch_up,
                 limiting=limiting)
    res.summary = summarise(res)
    return res


# ---------------------------------------------------------------- explanations
def part_reason(state: State, so: str, rm: str, month_end) -> str:
    """Why one part for one order is short, in plain words, from what was known at as_of."""
    if rm == "(BOM)":
        return "BOM not approved"
    po = state.po[(state.po.so_id == so) & (state.po.rm_code == rm)]
    if po.empty:
        return "No PO raised"
    if not po.approved.any():
        return "PO waiting for approval"
    rc = state.receipts
    if not rc[(rc.so_id == so) & (rc.rm_code == rm) & ~rc.checked].empty:
        return "In quality check"
    open_ = po[po.qty > po.qty_received]
    if not open_.empty:
        if (open_.promised_date > month_end).any():
            return "Promised after month end"
        if (open_.promised_date < state.as_of).any():
            return "Supplier late"
        return "Expected after build date"
    need = state.so_lines[state.so_lines.so_id == so].merge(
        state.bom[state.bom.rm_code == rm], on="fg_code")
    if (need.qty * need.qty_per_fg).sum() > po.qty.sum():
        return "Ordered too little"
    return "Short or rejected"


def _explain(state, lines, limiting, month_end) -> pd.DataFrame:
    rows = []
    short = lines[lines.units_short > 0]
    for r in short.itertuples():
        for rm, short_qty in limiting.get(r.plan_line_id, []):
            rows.append(dict(plan_line_id=r.plan_line_id, so_id=r.so_id, fg_code=r.fg_code,
                             rm_code=rm, part_qty_short=round(short_qty, 1),
                             reason=part_reason(state, r.so_id, rm, month_end)))
    return pd.DataFrame(rows, columns=["plan_line_id", "so_id", "fg_code", "rm_code", "part_qty_short", "reason"])


def summarise(res: Result) -> dict:
    l = res.lines
    planned = float(l.planned_qty.sum())
    priced = l.unit_price.notna()
    return dict(
        month=res.month, as_of=str(res.as_of.date()), model=res.model,
        planned_units=planned,
        forecast_units=float(l.forecast_built.sum()),
        score=float(l.forecast_built.sum() / planned) if planned else None,
        on_day_score=float(l.forecast_on_day.sum() / planned) if planned else None,
        value_at_risk=float(l.loc[priced, "value_at_risk"].sum()),
        unpriced_units_short=float(l.loc[~priced, "units_short"].sum()),
        catch_up_units=res.catch_up_units,
    )


def group(lines: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Roll plan lines up to day / order / product. Totals add up by construction."""
    g = lines.groupby(by).agg(planned=("planned_qty", "sum"), forecast=("forecast_built", "sum"),
                              on_day=("forecast_on_day", "sum"), value_at_risk=("value_at_risk", "sum"))
    g["score"] = g.forecast / g.planned
    return g.reset_index()
