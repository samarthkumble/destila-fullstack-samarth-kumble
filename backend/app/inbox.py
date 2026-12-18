"""Bonus: the Value Chain Inbox (data/bonus/value_chain_inbox.csv), one row per part per
product per order, checked against our own tables.

Two traps handled here:
  * value_at_risk is the PRODUCT's value, repeated on every part row of that product.
    Totals count it once per (order, product), never per row.
  * The export is a separate system. Each row is checked against our data as of the
    same date; any difference is listed on the row, not silently fixed.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

from .asof import known_at
from .data import tables
from .db import read_table
from .engine import part_reason, usable_now

STAGES = ["BOM not approved", "PO not raised", "PO awaiting approval", "PO raised (with supplier)",
          "Partly received", "In quality check", "Received, short"]
SEVERITY = ["Critical", "Warning", "Watch"]
AS_OF = "2026-12-15"

# which of our own reasons (engine.part_reason) fit each inbox stage
FITS = {
    "BOM not approved": {"BOM not approved"},
    "PO not raised": {"No PO raised"},
    "PO awaiting approval": {"PO waiting for approval"},
    "PO raised (with supplier)": {"Supplier late", "Promised after month end", "Expected after build date"},
    "Partly received": {"Supplier late", "Promised after month end", "Expected after build date", "Ordered too little"},
    "In quality check": {"In quality check"},
    "Received, short": {"Short or rejected", "Ordered too little"},
}


def _num(x):
    return None if pd.isna(x) else float(x)


@lru_cache(maxsize=1)
def inbox() -> dict:
    try:
        df = read_table("value_chain_inbox")
    except Exception:
        return dict(rows=[], available=False)
    t = tables()
    st = known_at(t, AS_OF)
    pool = usable_now(st)
    so_ok = set(t["sales_orders"].so_id)
    cancelled = set(t["sales_orders"].loc[t["sales_orders"].status == "cancelled", "so_id"])
    on_order = set(zip(t["sales_order_lines"].so_id, t["sales_order_lines"].fg_code))
    in_bom = set(zip(t["bom"].fg_code, t["bom"].rm_code))
    per = t["bom"].set_index(["fg_code", "rm_code"]).qty_per_fg
    pol = t["purchase_order_lines"].merge(t["purchase_orders"], on="po_id")
    po_rows = pol.groupby("po_id")
    vendors = t["vendors"].set_index("vendor_id").name
    plan = t["production_plan"]
    plan = plan[plan.valid]
    # the export's planned_qty is everything still planned from the as-of date on (December's
    # rest plus January's draft), and build_date is the next planned day: checked the same way
    ahead = plan[plan.build_date >= pd.Timestamp(AS_OF)]
    plan_qty = ahead.groupby(["so_id", "fg_code"]).planned_qty.sum()
    next_day = ahead.groupby(["so_id", "fg_code"]).build_date.min().dt.strftime("%Y-%m-%d")
    price = t["sales_order_lines"].set_index(["so_id", "fg_code"]).unit_price

    rows = []
    for i, r in enumerate(df.itertuples()):
        issues = []
        if r.so_id not in so_ok:
            issues.append(f"{r.so_id} is not in our sales orders")
        elif r.so_id in cancelled:
            issues.append(f"{r.so_id} is cancelled: nothing to build")
        elif (r.so_id, r.fg_code) not in on_order:
            issues.append(f"{r.so_id} never ordered {r.fg_code} (plan mistake)")
        if (r.fg_code, r.rm_code) not in in_bom:
            issues.append(f"{r.rm_code} is not in the parts list of {r.fg_code}")
        else:
            need = r.planned_qty * per.get((r.fg_code, r.rm_code))
            if abs(need - r.qty_needed) > 0.5:
                issues.append(f"qty needed {r.qty_needed:,} but plan x parts list gives {need:,.0f}")
        pq = plan_qty.get((r.so_id, r.fg_code))
        if pq is None and r.so_id not in cancelled:
            issues.append(f"nothing planned for {r.fg_code} on {r.so_id} from {AS_OF} on")
        elif pq is not None:
            if abs(pq - r.planned_qty) > 0.5:
                issues.append(f"planned {r.planned_qty:,} but our plan from {AS_OF} on says {pq:,.0f}")
            if next_day.get((r.so_id, r.fg_code)) != r.build_date:
                issues.append(f"next build {r.build_date} but our plan says {next_day.get((r.so_id, r.fg_code))}")
        if isinstance(r.po_id, str) and r.po_id:
            if r.po_id not in po_rows.groups:
                issues.append(f"{r.po_id} is not in our POs")
            else:
                g = po_rows.get_group(r.po_id)
                if r.so_id not in set(g.so_id):
                    issues.append(f"{r.po_id} is for {', '.join(sorted(set(g.so_id)))}, not {r.so_id}")
                if r.rm_code not in set(g.rm_code):
                    issues.append(f"{r.po_id} does not order {r.rm_code}")
                v = vendors.get(g.vendor_id.iloc[0])
                if isinstance(r.vendor, str) and v != r.vendor:
                    issues.append(f"supplier is {v} in our POs, not {r.vendor}")
        usable = pool.get((r.so_id, r.rm_code), 0.0)
        if abs(usable - r.qty_usable) > 0.5 and r.rm_code not in st.consumables:
            issues.append(f"inbox says {r.qty_usable:,} usable; our receipts, checks and builds give {usable:,.0f}")
        p = price.get((r.so_id, r.fg_code))
        if p is not None and not pd.isna(r.value_at_risk) and abs(p * r.planned_qty - r.value_at_risk) > 1:
            issues.append(f"value at risk {r.value_at_risk:,.0f} but price x planned gives {p * r.planned_qty:,.0f}")
        month_end = pd.Timestamp(r.build_date) + pd.offsets.MonthEnd(0)
        ours = part_reason(st, r.so_id, r.rm_code, month_end) if r.rm_code not in st.consumables else None
        bom_pending = r.fg_code in set(st.bom.loc[st.bom.bom_status != "approved", "fg_code"])
        if bom_pending:
            ours = "BOM not approved"
        if ours and ours not in FITS.get(r.stage, set()):
            issues.append(f"stage '{r.stage}' but our data says '{ours}'")
        rows.append(dict(id=i, customer=r.customer, so_id=r.so_id, so_due_date=r.so_due_date, so_value=_num(r.so_value),
                         fg_code=r.fg_code, fg_name=r.fg_name, build_date=r.build_date, planned_qty=int(r.planned_qty),
                         value_at_risk=_num(r.value_at_risk), rm_code=r.rm_code, rm_name=r.rm_name,
                         qty_needed=int(r.qty_needed), qty_usable=int(r.qty_usable), stage=r.stage, owner=r.owner,
                         days_in_stage=int(r.days_in_stage), root_cause=r.root_cause, severity=r.severity,
                         vendor=r.vendor if isinstance(r.vendor, str) else None,
                         po_id=r.po_id if isinstance(r.po_id, str) else None, mismatches=issues))
    return dict(available=True, as_of=AS_OF, stages=STAGES, severities=SEVERITY, rows=rows)
