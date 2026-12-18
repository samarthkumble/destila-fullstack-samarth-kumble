"""Every screen, read from the ONE saved snapshot, so the same number is the same everywhere.

month -> day -> order -> product -> parts -> PO -> supplier

Units are rounded once per plan line (see snapshot.py). A day, an order, a product
and the month are sums of those lines, so they always add up across screens.
Part, PO and supplier screens explain WHY units are missed; their numbers
(chance, expected parts) come from the same 200 saved simulated months.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from . import chase as ch
from .data import tables
from .engine import part_reason, usable_now
from .snapshot import Snapshot


def _d(x):
    return None if x is None or pd.isna(x) else pd.Timestamp(x).strftime("%Y-%m-%d")


def _num(x):
    return None if x is None or pd.isna(x) else float(x)


def _month_end(snap):
    return pd.Timestamp(snap.month + "-01") + pd.offsets.MonthEnd(0)


@lru_cache(maxsize=4)
def _names():
    t = tables()
    return (t["products"].set_index("product_code").name.to_dict(),
            t["vendors"].set_index("vendor_id").name.to_dict(),
            t["people"].set_index("person_id").name.to_dict(),
            t["customers"].set_index("customer_id").name.to_dict() if "customers" in t else {})


_pools: dict = {}


def _pool(snap):
    if id(snap) not in _pools:
        _pools[id(snap)] = usable_now(snap.state)
    return _pools[id(snap)]


def _rows(df: pd.DataFrame, by: list[str]) -> list[dict]:
    """Roll lines up: planned / built / still expected / will miss / rupees, whole units."""
    out = []
    for key, g in df.groupby(by, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        r = {k: (_d(v) if k == "build_date" else v) for k, v in zip(by, key)}
        r.update(totals(g))
        out.append(r)
    return out


def totals(df: pd.DataFrame) -> dict:
    planned, built, exp = int(df.planned_qty.sum()), int(df.built.sum()), int(df.expected.sum())
    priced = df.unit_price.notna()
    return dict(planned=planned, built=built, still_expected=exp - built, will_miss=planned - exp,
                expected=exp, score=exp / planned if planned else None,
                rupees_at_risk=round(float(df.loc[priced, "rupees_at_risk"].sum())),
                unpriced_units_at_risk=int(df.loc[~priced, "will_miss"].sum()))


def _chase_item(it: dict) -> dict:
    return dict(so_id=it["so_id"], title=it["title"], together=it["together"],
                units_gained=it["units_gained"], units_if_all_done=it["units_if_all_done"],
                owners=it["owners"],
                actions=[dict(action=a["action"], owner=a["owner"], reason=a["reason"], kind=a["kind"],
                              assumes=a["assumes"], po_id=a["po_id"], supplier=a["supplier"],
                              supplier_id=a["supplier_id"], parts=a["parts"], part_names=a["part_names"])
                         for a in it["actions"]])


# --------------------------------------------------------------------- month
def month(snap: Snapshot) -> dict:
    tot = totals(snap.lines)
    lo, hi = snap.score_range()
    # the chase list shows one item per order (its best), so one order can't fill the top 3
    seen, top = set(), []
    for it in snap.chase:
        if it["so_id"] not in seen:
            seen.add(it["so_id"])
            top.append(_chase_item(it))
    # the CEO's question: the ONE job that gains the most units on its own
    singles = [i for i in snap.chase if len(i["actions"]) == 1]
    best = _chase_item(max(singles, key=lambda i: i["units_gained"])) if singles else None
    return dict(month=snap.month, as_of=snap.as_of, model=snap.model, draws=len(snap.month_draws_units),
                **tot, score_low=lo, score_high=hi,
                catch_up_units=round(snap.catch_up_units),
                days=_rows(snap.lines, ["build_date"]),
                chase=top, best_single=best, plan_mistakes=snap.plan_mistakes,
                draft=getattr(snap, "draft", False), past=getattr(snap, "past", False),
                start_now=getattr(snap, "start_now", []))


# --------------------------------------------------------------------- data problems
PROBLEMS = {   # code -> plain-words title, in the order shown
    "build_row_repeated": "The same build appears more than once on a day",
    "po_line_duplicate": "PO lines copied twice",
    "plan_on_cancelled_order": "Plan builds for a cancelled order",
    "plan_product_not_on_order": "Plan builds a product the order never asked for",
    "bom_not_approved": "Parts list (BOM) not approved yet",
    "ordered_less_than_needed": "POs order less than the order needs",
    "po_over_received": "More received than ordered",
    "receipt_no_quality_check": "Delivered but not quality checked",
    "receipt_no_gate_date": "Delivery has no gate-entry date",
    "receipt_booked_before_gate": "Delivery booked before it reached the gate",
    "receipt_on_unapproved_po": "Delivery against a PO that was never approved",
    "receipt_before_approval": "Delivery booked before its PO was approved",
    "part_price_outlier": "Part price far below its usual price",
    "part_missing_from_stock_records": "Part used but missing from stock snapshots",
    "part_never_purchased": "Small parts never bought on a PO",
    "so_due_before_created": "Order due before it was created",
}


def data_problems() -> list[dict]:
    from .db import read_table
    df = read_table("data_issues")
    out = []
    for code, g in df.groupby("code"):
        out.append(dict(code=code, title=PROBLEMS.get(code, code.replace("_", " ")), table=g.table_name.iloc[0],
                        rows=int(len(g)), action=g.action.iloc[0],
                        examples=[dict(record=r.record_key, detail=r.detail) for r in g.head(3).itertuples()]))
    order = list(PROBLEMS)
    out.sort(key=lambda p: order.index(p["code"]) if p["code"] in order else 99)
    return out


# --------------------------------------------------------------------- day
def day(snap: Snapshot, date: str) -> dict:
    d = pd.Timestamp(date)
    lines = snap.lines[snap.lines.build_date == d]
    if lines.empty:
        return None
    prod, _, _, _ = _names()
    orders = _rows(lines, ["so_id", "fg_code"])
    for o in orders:
        o["product"] = prod.get(o["fg_code"], o["fg_code"])
        o["why"] = _top_reason(snap, o["so_id"], o["fg_code"]) if o["will_miss"] > 0 else None
    on_day = {(r.so_id, r.fg_code): 0 for r in lines.itertuples()}
    for r in lines.itertuples():   # whole units per line, like every other number
        on_day[(r.so_id, r.fg_code)] += int(min(round(r.forecast_on_day), r.expected))
    for o in orders:
        o["on_day"] = on_day[(o["so_id"], o["fg_code"])]
    return dict(date=date, as_of=snap.as_of, month=snap.month, **totals(lines), on_day=sum(on_day.values()),
                past=d < pd.Timestamp(snap.as_of), rows=orders)


def _top_reason(snap, so, fg):
    """The part of THIS product that holds back the most units of this order, in plain words."""
    st = snap.state
    if fg in set(st.bom.loc[st.bom.bom_status != "approved", "fg_code"]):
        return "Parts list (BOM) not approved"
    if not ((st.so_lines.so_id == so) & (st.so_lines.fg_code == fg)).any():
        return "Plan mistake: product not on the order"
    used = set(st.bom.loc[st.bom.fg_code == fg, "rm_code"])
    p = snap.parts[(snap.parts.so_id == so) & snap.parts.rm_code.isin(used)]
    if p.empty:
        return None
    rm = p.iloc[0].rm_code
    prod, _, _, _ = _names()
    return f"{prod.get(rm, rm)}: {part_reason(st, so, rm, _month_end(snap))}"


# --------------------------------------------------------------------- order
def order(snap: Snapshot, so: str) -> dict:
    lines = snap.lines[snap.lines.so_id == so]
    if lines.empty:
        return None
    t = tables()
    prod, _, ppl, cust = _names()
    so_row = t["sales_orders"].set_index("so_id").loc[so] if so in set(t["sales_orders"].so_id) else None
    products = _rows(lines, ["fg_code"])
    for p in products:
        p["product"] = prod.get(p["fg_code"], p["fg_code"])
        p["ordered"] = bool(((snap.state.so_lines.so_id == so) & (snap.state.so_lines.fg_code == p["fg_code"])).any())
    items = [_chase_item(i) for i in snap.chase if i["so_id"] == so]
    leftovers = snap.state.plan[(snap.state.plan.so_id == so) &
                                (snap.state.plan.build_date < pd.Timestamp(snap.month + "-01"))]
    info = {}
    if so_row is not None:
        info = dict(customer=cust.get(so_row.get("customer_id"), so_row.get("customer_id")),
                    due_date=_d(so_row.get("due_date")), salesperson=ppl.get(so_row.get("salesperson_id")))
    return dict(so_id=so, month=snap.month, as_of=snap.as_of, **info, **totals(lines),
                days=_rows(lines, ["build_date"]), products=products, chase=items,
                plan_mistakes=[m for m in snap.plan_mistakes if m["so_id"] == so],
                has_leftovers=bool(len(leftovers)))


# --------------------------------------------------------------------- product -> parts
def product(snap: Snapshot, so: str, fg: str) -> dict:
    lines = snap.lines[(snap.lines.so_id == so) & (snap.lines.fg_code == fg)]
    if lines.empty:
        return None
    st, month_end = snap.state, _month_end(snap)
    prod, vend, _, _ = _names()
    need = ch.order_need(st, so, month_end)
    pool = _pool(snap)
    held = snap.parts[snap.parts.so_id == so].set_index("rm_code").units_held
    # parts usable by month end in each simulated month (pool now + supply arriving by month end)
    arrive = {}
    for ev in snap.events:
        got = {}
        for e in ev:
            if e.so_id == so and e.date <= month_end:
                got[e.rm_code] = got.get(e.rm_code, 0.0) + e.qty
        for rm, q in got.items():
            arrive.setdefault(rm, []).append(q)
    n = len(snap.events)
    bom = st.bom[st.bom.fg_code == fg]
    parts = []
    for b in bom.itertuples():
        rm = b.rm_code
        consumable = rm in st.consumables
        need_rm = float((need[need.rm_code == rm].remaining * need[need.rm_code == rm].qty_per_fg).sum())
        now = pool.get((so, rm), 0.0)
        po = st.po[(st.po.so_id == so) & (st.po.rm_code == rm)]
        open_qty = float((po.qty - po.qty_received).clip(lower=0).sum())
        rc = st.receipts[(st.receipts.so_id == so) & (st.receipts.rm_code == rm) & ~st.receipts.checked]
        qs = np.array(arrive.get(rm, []) + [0.0] * (n - len(arrive.get(rm, []))))
        enough = float(((now + qs) >= need_rm - 1e-9).mean()) if n else None
        short = not consumable and now < need_rm - 1e-9
        parts.append(dict(
            rm_code=rm, part=prod.get(rm, rm), qty_per_unit=float(b.qty_per_fg), consumable=consumable,
            needed=round(need_rm), usable_now=round(now), waiting_qc=round(float(rc.qty.sum())),
            on_open_po=round(open_qty), expected_by_month_end=round(now + float(qs.mean())) if n else None,
            chance_enough=1.0 if consumable or not short else enough,
            reason=part_reason(st, so, rm, month_end) if short else None,
            units_held=round(float(held.get(rm, 0.0))),
            # product units this part alone cannot cover by month end (expected parts vs need)
            units_short=0 if consumable or n == 0 else
            int(max(0.0, need_rm - (now + float(qs.mean()))) // float(b.qty_per_fg)),
            pos=[dict(po_id=p.po_id, po_line_id=p.po_line_id, supplier=vend.get(p.vendor_id), supplier_id=p.vendor_id)
                 for p in po.itertuples()]))
    parts.sort(key=lambda p: (-p["units_short"], -p["units_held"], p["consumable"]))
    return dict(so_id=so, fg_code=fg, product=prod.get(fg, fg), month=snap.month, as_of=snap.as_of,
                bom_status=str(bom.bom_status.iloc[0]) if len(bom) else "missing",
                **totals(lines), days=_rows(lines, ["build_date"]), parts=parts)


# --------------------------------------------------------------------- PO
def _late_stats(po_lines: pd.DataFrame, receipts: pd.DataFrame) -> dict:
    first = receipts.groupby("po_line_id").grn_date.min()
    arrived = po_lines[po_lines.po_line_id.isin(first.index)].copy()
    arrived["first_grn"] = arrived.po_line_id.map(first)
    late = (arrived.first_grn.dt.normalize() - arrived.promised_date.dt.normalize()).dt.days
    lead = (arrived.first_grn - arrived.created_at).dt.days
    passed = receipts.qty_passed.sum()
    checked = receipts[receipts.checked].qty.sum()
    return dict(lines_arrived=int(len(arrived)), share_late=float((late > 0).mean()) if len(arrived) else None,
                median_days_late=float(late[late > 0].median()) if (late > 0).any() else 0.0,
                median_lead_days=float(lead.median()) if len(arrived) else None,
                share_passed_qc=float(passed / checked) if checked else None)


def po(snap: Snapshot, po_id: str) -> dict:
    st = snap.state
    lines = st.po[st.po.po_id == po_id]
    if lines.empty:
        return None
    prod, vend, ppl, _ = _names()
    h = lines.iloc[0]
    rc = st.receipts[st.receipts.po_id == po_id]
    out_lines = []
    for l in lines.itertuples():
        r = rc[rc.po_line_id == l.po_line_id]
        out_lines.append(dict(po_line_id=l.po_line_id, rm_code=l.rm_code, part=prod.get(l.rm_code, l.rm_code),
                              qty=float(l.qty), received=float(l.qty_received),
                              passed_qc=float(r.qty_passed.sum()), waiting_qc=float(r[~r.checked].qty.sum()),
                              promised_date=_d(l.promised_date),
                              chance_by_month_end=min(1.0, snap.po_month_end_chance.get(l.po_line_id, 0.0))
                              if l.qty > l.qty_received else None,
                              units_held=round(float(snap.parts[(snap.parts.so_id == l.so_id) &
                                                                (snap.parts.rm_code == l.rm_code)].units_held.sum()))))
    items = [_chase_item(i) for i in snap.chase if any(a["po_id"] == po_id for a in i["actions"])]
    return dict(po_id=po_id, so_id=h.so_id, supplier=vend.get(h.vendor_id), supplier_id=h.vendor_id,
                lane=h.lane, buyer=ppl.get(h.buyer_id), created=_d(h.created_at),
                approved=_d(h.approved_at) if h.approved else None,
                status="approved" if h.approved else "waiting for approval",
                approver=None if h.approved else ppl.get("P07"),
                lines=out_lines,
                receipts=[dict(receipt_id=r.receipt_id, po_line_id=r.po_line_id, arrived=_d(r.grn_date),
                               qty=float(r.qty), checked=_d(r.checked_at) if r.checked else None,
                               passed=_num(r.qty_passed), rejected=_num(r.qty_rejected))
                          for r in rc.sort_values("grn_date").itertuples()],
                chase=items, month=snap.month, as_of=snap.as_of)


# --------------------------------------------------------------------- supplier
def supplier(snap: Snapshot, vendor_id: str) -> dict:
    st = snap.state
    lines = st.po[st.po.vendor_id == vendor_id]
    t = tables()
    v = t["vendors"].set_index("vendor_id")
    if vendor_id not in v.index:
        return None
    prod, _, _, _ = _names()
    rc = st.receipts[st.receipts.vendor_id == vendor_id]
    open_ = lines[lines.qty > lines.qty_received]
    month_lines = set(snap.lines.so_id)
    held = snap.parts.set_index(["so_id", "rm_code"]).units_held
    open_rows = [dict(po_id=l.po_id, po_line_id=l.po_line_id, so_id=l.so_id, part=prod.get(l.rm_code, l.rm_code),
                      open_qty=float(l.qty - l.qty_received), promised_date=_d(l.promised_date),
                      approved=bool(l.approved),
                      chance_by_month_end=min(1.0, snap.po_month_end_chance.get(l.po_line_id, 0.0)),
                      units_held=round(float(held.get((l.so_id, l.rm_code), 0.0))),
                      this_month=l.so_id in month_lines)
                 for l in open_.sort_values("promised_date").itertuples()]
    open_rows.sort(key=lambda r: -r["units_held"])
    return dict(supplier_id=vendor_id, supplier=v.loc[vendor_id, "name"], lane=v.loc[vendor_id, "lane"],
                country=v.loc[vendor_id].get("country"), as_of=snap.as_of, month=snap.month,
                history=_late_stats(lines, rc), po_lines=int(len(lines)), open_lines=open_rows)


# --------------------------------------------------------------------- what-if screen
def whatif_orders(snap: Snapshot) -> list[dict]:
    """Orders that will miss units this month, biggest miss first."""
    out = _rows(snap.lines, ["so_id"])
    return sorted([o for o in out if o["will_miss"] > 0], key=lambda o: -o["will_miss"])


def whatif_options(snap: Snapshot, so: str) -> dict | None:
    """What can be moved for this order: its open POs, parts waiting in QC, and parts with
    no PO (or too little ordered). Each with when the forecast expects it now."""
    lines = snap.lines[snap.lines.so_id == so]
    if lines.empty:
        return None
    st, month_end = snap.state, _month_end(snap)
    prod, vend, _, _ = _names()
    from . import actions
    need = ch.order_need(st, so, month_end)
    when = {}
    for ev in snap.events:
        for e in ev:
            if e.so_id == so:
                when.setdefault(e.source, []).append(e.date)
    n = len(snap.events)

    def forecast(src):
        d = sorted(when.get(src, []))
        if not d:
            return None, 0.0
        med = d[len(d) // 2] if len(d) == n else None
        return (_d(med) if med is not None and med.year < 2090 else None), sum(x <= month_end for x in d) / n

    pos = []
    for po_id, g in st.po[(st.po.so_id == so) & (st.po.qty > st.po.qty_received)].groupby("po_id"):
        h = g.iloc[0]
        ls = []
        for l in g.itertuples():
            med, chance = forecast(l.po_line_id)
            ls.append(dict(po_line_id=l.po_line_id, part=prod.get(l.rm_code, l.rm_code), open_qty=float(l.qty - l.qty_received),
                           promised=_d(l.promised_date), forecast_date=med, chance=min(1.0, chance)))
        pos.append(dict(po_id=po_id, supplier=vend.get(h.vendor_id), approved=bool(h.approved), lines=ls))
    qc = []
    for r in st.receipts[(st.receipts.so_id == so) & ~st.receipts.checked].itertuples():
        med, chance = forecast(r.receipt_id)
        qc.append(dict(receipt_id=r.receipt_id, part=prod.get(r.rm_code, r.rm_code), qty=float(r.qty),
                       forecast_date=med, chance=min(1.0, chance)))
    missing = []
    for rm, g in need.groupby("rm_code"):
        if rm in st.consumables:
            continue
        q = actions.shortfall(st, so, rm, float((g.remaining * g.qty_per_fg).sum()))
        if q > 0:
            missing.append(dict(rm_code=rm, part=prod.get(rm, rm), qty=round(q)))
    return dict(so_id=so, as_of=snap.as_of, month=snap.month, **totals(lines), pos=pos, qc=qc, missing=missing)


def short_parts(snap: Snapshot, so: str, exclude: set) -> list[dict]:
    """Bought parts this order is still short of by month end (expected usable < needed),
    leaving out the parts in `exclude`. Used to explain a what-if that changes little."""
    st, month_end = snap.state, _month_end(snap)
    prod, _, _, _ = _names()
    need = ch.order_need(st, so, month_end)
    pool = _pool(snap)
    n = len(snap.events) or 1
    got = {}
    for ev in snap.events:
        for e in ev:
            if e.so_id == so and e.date <= month_end:
                got[e.rm_code] = got.get(e.rm_code, 0.0) + e.qty / n
    out = []
    for rm, g in need.groupby("rm_code"):
        if rm in st.consumables or rm in exclude:
            continue
        q = float((g.remaining * g.qty_per_fg).sum())
        have = pool.get((so, rm), 0.0) + got.get(rm, 0.0)
        if have < q - 0.5:
            out.append(dict(rm_code=rm, part=prod.get(rm, rm), short=round(q - have),
                            reason=part_reason(st, so, rm, month_end)))
    return sorted(out, key=lambda x: -x["short"])
