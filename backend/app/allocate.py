"""Give each build to a plan line, oldest plan line first.

A build of order X / product Y fills the oldest unfinished plan line for X/Y,
even if that line belongs to last month. This is the one rule used everywhere:
for actuals, for the forecast and for the back-test, so the numbers agree.
"""
from __future__ import annotations

import pandas as pd


def allocate(plan: pd.DataFrame, builds: pd.DataFrame) -> pd.DataFrame:
    """Return one row per (plan line, build) piece: plan_line_id, plan_date, build_date, qty.

    plan:   plan_line_id, so_id, fg_code, build_date, planned_qty
    builds: so_id, fg_code, build_date, built_qty
    Builds that find no open plan line are returned with plan_line_id = None.
    """
    open_lines: dict[tuple, list[list]] = {}
    for r in plan.sort_values(["build_date", "plan_line_id"]).itertuples():
        open_lines.setdefault((r.so_id, r.fg_code), []).append(
            [r.plan_line_id, r.build_date, float(r.planned_qty)])

    out = []
    for b in builds.sort_values("build_date", kind="stable").itertuples():
        q = float(b.built_qty)
        for line in open_lines.get((b.so_id, b.fg_code), []):
            if q <= 0:
                break
            take = min(q, line[2])
            if take > 0:
                line[2] -= take
                q -= take
                out.append((line[0], line[1], b.build_date, take))
        if q > 0:
            out.append((None, pd.NaT, b.build_date, q))
    return pd.DataFrame(out, columns=["plan_line_id", "plan_date", "build_date", "qty"])


def summarise(plan: pd.DataFrame, alloc: pd.DataFrame, cutoff) -> pd.DataFrame:
    """Per plan line: built by cutoff, and built on or before its planned day."""
    a = alloc.dropna(subset=["plan_line_id"])
    a = a[a.build_date <= pd.Timestamp(cutoff)]
    built = a.groupby("plan_line_id").qty.sum()
    on_day = a[a.build_date <= a.plan_date].groupby("plan_line_id").qty.sum()
    out = plan[["plan_line_id", "so_id", "fg_code", "build_date", "planned_qty"]].copy()
    out["built"] = out.plan_line_id.map(built).fillna(0.0)
    out["built_on_day"] = out.plan_line_id.map(on_day).fillna(0.0)
    return out
