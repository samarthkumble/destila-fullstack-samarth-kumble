"""The chase list: which action gains the most units this month if it is done today.

For every order that will miss units, each blocking part is turned into an action
(approve a PO, chase a supplier, raise a PO, finish a quality check). We then re-run
just that order with the action done today, in all saved simulated months, and
count the units gained. "Done today" uses realistic waits (see actions.py): an
approved PO still needs the supplier's usual delivery time, a chased supplier
delivers in 7 days, a new PO takes the usual new-PO time. If no single action gains much because the order needs
several things together, the smallest set that does is shown as ONE item.
Plan mistakes (a product the order never asked for) are not chased: they are listed
separately for the planner.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .asof import State
from .engine import part_reason
from . import actions as act_
from .whatif import run_order

TOGETHER = 0.5   # if the best single action gains under half of "fix everything", look for a set
MAX_TOGETHER = 3  # an item is at most 3 actions; an order needing more shows them in its own view


def people(t):
    return t["people"].set_index("person_id").name


def describe(state: State, t: dict, so: str, rm: str, reason: str) -> dict:
    """Plain-words action, its owner, and the PO / supplier it is about."""
    ppl = people(t)
    po = state.po[(state.po.so_id == so) & (state.po.rm_code == rm)]
    vendors = t["vendors"].set_index("vendor_id").name
    part = t["products"].set_index("product_code").name.get(rm, rm)
    po_id = po.po_id.iloc[0] if len(po) else None
    vendor_id = po.vendor_id.iloc[0] if len(po) else None
    vendor = vendors.get(vendor_id) if vendor_id else None
    buyer = ppl.get(po.buyer_id.iloc[0]) if len(po) else None
    if buyer is None:   # no PO: the buyer who handles this order's other POs
        others = state.po[state.po.so_id == so].buyer_id
        buyer = ppl.get(others.mode().iloc[0]) if len(others) else ppl.get("P07")
    text, owner = {
        "BOM not approved": (f"Approve the parts list for {so}", ppl.get("P11")),
        "No PO raised": (f"Raise a PO for {part}", buyer),
        "Ordered too little": (f"Raise a PO for the rest of {part}", buyer),
        "PO waiting for approval": (f"Approve {po_id}", ppl.get("P07")),
        "In quality check": (f"Finish the quality check of {part}", ppl.get("P13")),
        "Short or rejected": (f"Replace short or rejected {part} from {vendor}", buyer),
    }.get(reason, (f"Chase {vendor} for {po_id}", buyer))
    k = act_.kind(reason)
    return dict(action=text, owner=owner, reason=reason, kind=k, assumes=act_.ASSUMES[k], po_id=po_id,
                supplier=vendor, supplier_id=vendor_id, parts=[rm], part_names=[part])


def order_need(state: State, so: str, month_end) -> pd.DataFrame:
    """Units still to build for this order up to month end (incl. last month's), per product
    and part: columns fg_code, remaining, rm_code, qty_per_fg."""
    st_lines = state.plan[(state.plan.so_id == so) & (state.plan.build_date <= month_end)]
    built_before = state.builds[state.builds.so_id == so].groupby("fg_code").built_qty.sum()
    pl = st_lines.groupby("fg_code").planned_qty.sum().sub(built_before, fill_value=0).clip(lower=0)
    bom = state.bom[["fg_code", "rm_code", "qty_per_fg"]]
    return pl.rename("remaining").reset_index().merge(bom, on="fg_code")


def build(state: State, t: dict, fc, month: str, lines: pd.DataFrame, progress=None) -> tuple[list, list]:
    """Return (chase items ranked by units gained, plan mistakes)."""
    today = state.as_of
    month_end = pd.Timestamp(month + "-01") + pd.offsets.MonthEnd(0)
    on_order = set(zip(t["sales_order_lines"].so_id, t["sales_order_lines"].fg_code))
    uses = t["bom"].groupby("rm_code").fg_code.agg(set)
    month_fgs = lines.groupby("so_id").fg_code.agg(set)

    # plan mistakes: lines for a product the order never asked for
    bad = lines[[(s, f) not in on_order for s, f in zip(lines.so_id, lines.fg_code)]]
    mistakes = []
    for (so, fg), g in bad.groupby(["so_id", "fg_code"]):
        ordered = ", ".join(sorted(f for s_, f in on_order if s_ == so))
        mistakes.append(dict(so_id=so, fg_code=fg, ordered=ordered, planned=int(g.planned_qty.sum()),
                             will_miss=int(round((g.planned_qty - g.forecast_built).sum())),
                             action=f"Fix the plan for {so}: it builds {fg}, the order is for {ordered}",
                             owner=people(t).get("P05")))

    items = []
    n_orders = fc.parts.so_id.nunique()
    for k, (so, parts) in enumerate(fc.parts.groupby("so_id")):
        if progress:
            progress("Ranking what to chase", k, n_orders)
        fgs = month_fgs.get(so, set())
        acts = {}
        for rm in parts.rm_code:
            if rm == "(BOM)":
                continue
            used_by = fgs & uses.get(rm, set())
            if used_by and all((so, f) not in on_order for f in used_by):
                continue    # only blocks a plan mistake
            d = describe(state, t, so, rm, part_reason(state, so, rm, month_end))
            key = d["po_id"] or (d["reason"], rm)
            if key in acts:
                acts[key]["parts"].append(rm)
                acts[key]["part_names"] += d["part_names"]
            else:
                acts[key] = d
        if not acts:
            continue
        acts = list(acts.values())
        rows = np.where(lines.so_id.to_numpy() == so)[0]
        base = fc.line_draws[rows].sum(0).mean()
        plan_lines = order_need(state, so, month_end)

        def gain(chosen):
            new = run_order(state, month, so, act_.apply(state, fc.events, so, chosen, plan_lines))
            return float(new.sum(0).mean() - base) if new.size else 0.0

        singles = sorted(((gain([a]), i) for i, a in enumerate(acts)), reverse=True)
        best_gain, best_i = singles[0]
        full = gain(acts) if len(acts) > 1 else best_gain
        chosen, got = [acts[best_i]], best_gain
        if len(acts) > 1 and best_gain < TOGETHER * full:
            # add actions one at a time, biggest step first, until we reach 90% of "everything"
            left = [a for i, a in enumerate(acts) if i != best_i]
            while left and got < 0.9 * full and len(chosen) < MAX_TOGETHER:
                step = max(((gain(chosen + [a]), j) for j, a in enumerate(left)))
                chosen.append(left.pop(step[1]))
                got = step[0]
        if len(chosen) > 1 and got < 1:
            chosen, got = [acts[best_i]], best_gain   # a set that gains nothing is not worth showing
        items.append(dict(so_id=so, together=len(chosen) > 1, units_gained=round(got),
                          actions=chosen, units_if_all_done=round(full), actions_on_order=len(acts)))
        # every other single action of this order stays available for the full list
        for g_, i in singles:
            if acts[i] not in chosen and g_ >= 1:
                items.append(dict(so_id=so, together=False, units_gained=round(g_), actions=[acts[i]],
                                  units_if_all_done=round(full), actions_on_order=len(acts)))
    items.sort(key=lambda x: -x["units_gained"])
    for it in items:
        a = it["actions"]
        if len(a) == 1:
            it["title"] = a[0]["action"]
        else:
            it["title"] = " + ".join(x["action"] for x in a) + (" (both needed)" if len(a) == 2 else f" (all {len(a)} needed)")
        it["owners"] = sorted({x["owner"] for x in a if x["owner"]})
    return items, mistakes
