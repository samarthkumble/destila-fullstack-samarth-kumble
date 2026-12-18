"""For a month that has not started (January, a DRAFT plan): what must be started now,
and the last safe day to start it.

For every order planned in the month and every bought part it needs:
  * the parts list is not approved      -> approve it (NPD head)
  * a PO is waiting for approval        -> approve it (purchase head)
  * stock + open POs + QC are not enough -> raise a PO for the rest (the order's buyer)

Last safe day = the first planned build that needs the part, minus how long it usually
takes, measured on POs that arrived before the as-of date. We use the time that 8 in 10
POs beat (the 80th percentile), for that supplier if it has 10 or more deliveries, else
its lane (domestic / import), else all suppliers. If that day has passed, it says so.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .asof import State
from .engine import usable_now

MIN_SAMPLES = 10
SAFE = 80   # percentile


def _waits(state: State) -> pd.DataFrame:
    rc = state.receipts[state.receipts.checked & (state.receipts.qty_passed > 0)]
    first = rc.groupby("po_line_id").checked_at.min().dt.normalize()
    po = state.po.copy()
    po["usable"] = po.po_line_id.map(first)
    po = po[po.usable.notna()]
    po["raise_days"] = (po.usable - po.created_at.dt.normalize()).dt.days
    po["after_approval_days"] = (po.usable - po.approved_at.dt.normalize()).dt.days.clip(lower=0)
    return po


def _p(w: pd.DataFrame, col: str, vendor, lane) -> int:
    for g in (w[w.vendor_id == vendor], w[w.lane == lane], w):
        x = g[col].dropna()
        if len(x) >= MIN_SAMPLES or g is w:
            return int(np.ceil(np.percentile(x, SAFE))) if len(x) else 30
    return 30


def build(state: State, t: dict, month: str) -> list[dict]:
    T = state.as_of.normalize()
    start = pd.Timestamp(month + "-01")
    end = start + pd.offsets.MonthEnd(0)
    plan = state.plan[(state.plan.build_date <= end)]
    month_orders = sorted(set(plan.loc[plan.build_date >= start, "so_id"]))
    built = state.builds.groupby(["so_id", "fg_code"]).built_qty.sum()
    w = _waits(state)
    pool = usable_now(state)
    ppl = t["people"].set_index("person_id").name
    prod = t["products"].set_index("product_code").name
    vend = t["vendors"].set_index("vendor_id").name
    lanes = t["vendors"].set_index("vendor_id").lane
    usual = state.po.groupby("rm_code").vendor_id.agg(lambda v: v.value_counts().index[0])
    pending = set(state.bom.loc[state.bom.bom_status != "approved", "fg_code"])
    bom = state.bom[~state.bom.rm_code.isin(state.consumables)]
    out = []

    for so in month_orders:
        lines = plan[plan.so_id == so].sort_values("build_date")
        # what is still to build up to month end, oldest first (last month's leftovers included)
        rem = lines.groupby("fg_code").planned_qty.sum().sub(
            pd.Series({f: built.get((so, f), 0) for f in lines.fg_code.unique()}), fill_value=0).clip(lower=0)
        # the first build OF THIS MONTH that needs it (earlier months' needs are on their own screens)
        first_day = lines[lines.build_date >= max(start, T)].groupby("fg_code").build_date.min()
        in_month = lines[lines.build_date >= start].groupby("fg_code").planned_qty.sum()
        buyer_ids = state.po[state.po.so_id == so].buyer_id
        buyer = ppl.get(buyer_ids.mode().iloc[0]) if len(buyer_ids) else ppl.get("P07")
        for fg in sorted(f for f in rem.index if rem[f] > 0 and f in pending and f in in_month.index):
            need_day = first_day.get(fg, start)
            by = need_day - pd.Timedelta(days=_p(w, "raise_days", None, None))
            out.append(dict(so_id=so, kind="bom", action=f"Approve the parts list for {prod.get(fg, fg)}",
                            owner=ppl.get("P11"), need_day=need_day, last_safe_day=by, products=[fg],
                            units=int(in_month.get(fg, 0)), wait_days=int((need_day - by).days)))
        need = rem[rem > 0].rename("remaining").reset_index().merge(bom, on="fg_code")
        need = need[~need.fg_code.isin(pending)]
        for rm, g in need.groupby("rm_code"):
            fgs = sorted(set(g.fg_code) & set(in_month.index))
            if not fgs:
                continue   # only last month's leftovers need it; the month screen covers those
            qty = float((g.remaining * g.qty_per_fg).sum())
            need_day = min(first_day.get(f, start) for f in fgs)
            units = int(sum(in_month.get(f, 0) for f in fgs))
            po = state.po[(state.po.so_id == so) & (state.po.rm_code == rm)]
            open_ = po[po.qty > po.qty_received]
            rc = state.receipts[(state.receipts.so_id == so) & (state.receipts.rm_code == rm) & ~state.receipts.checked]
            have = pool.get((so, rm), 0.0) + float((open_.qty - open_.qty_received).sum()) + float(rc.qty.sum())
            for p in open_[~open_.approved].drop_duplicates("po_id").itertuples():
                days = _p(w, "after_approval_days", p.vendor_id, p.lane)
                out.append(dict(so_id=so, kind="approve", action=f"Approve {p.po_id} ({prod.get(rm, rm)}, {vend.get(p.vendor_id)})",
                                po_id=p.po_id, owner=ppl.get("P07"), need_day=need_day,
                                last_safe_day=need_day - pd.Timedelta(days=days), products=fgs, units=units, wait_days=days))
            short = qty - have
            if short > 0.5:
                v = usual.get(rm)
                days = _p(w, "raise_days", v, lanes.get(v))
                out.append(dict(so_id=so, kind="raise", action=f"Raise a PO for {short:,.0f} {prod.get(rm, rm)}"
                                + (f" (usually {vend.get(v)})" if v else ""),
                                owner=buyer, need_day=need_day, last_safe_day=need_day - pd.Timedelta(days=days),
                                products=fgs, units=units, wait_days=days))
    for o in out:
        o["late"] = bool(o["last_safe_day"] < T)
        o["days_left"] = int((o["last_safe_day"] - T).days)
        o["need_day"] = o["need_day"].strftime("%Y-%m-%d")
        o["last_safe_day"] = o["last_safe_day"].strftime("%Y-%m-%d")
    out.sort(key=lambda o: (o["last_safe_day"], -o["units"]))
    return out
