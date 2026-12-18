"""What the factory knew on a given date.

`known_at(tables, as_of)` keeps only rows dated before `as_of` and rebuilds the
fields that the export shows with today's value:
  - PO status        -> approved only if approved_at < as_of
  - qty_received     -> sum of receipts booked before as_of
  - quality checks   -> only checks done before as_of
Nothing dated on or after `as_of` is visible. This is what makes the back-test honest.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class State:
    as_of: pd.Timestamp
    plan: pd.DataFrame          # final plan lines (valid only), all months
    builds: pd.DataFrame        # builds before as_of
    bom: pd.DataFrame
    po: pd.DataFrame            # PO header + line, known at as_of, with rebuilt fields
    receipts: pd.DataFrame      # receipts booked before as_of, with QC result if checked before as_of
    so_lines: pd.DataFrame
    consumables: set[str]
    sales_orders: pd.DataFrame | None = None


def known_at(t: dict[str, pd.DataFrame], as_of) -> State:
    as_of = pd.Timestamp(as_of)
    from .load import consumable_parts

    plan = t["production_plan"]
    plan = plan[(plan.plan_status == "final") & plan.valid].copy()

    builds = t["production_actuals"]
    builds = builds[builds.build_date < as_of].copy()

    po = t["purchase_orders"]
    po = po[po.created_at < as_of].copy()
    po["approved"] = po.approved_at.notna() & (po.approved_at < as_of)
    lines = t["purchase_order_lines"].merge(po, on="po_id", how="inner")

    rc = t["receipts"].merge(lines[["po_line_id", "po_id", "so_id", "rm_code", "vendor_id"]], on="po_line_id")
    rc = rc[rc.grn_date < as_of].copy()
    qc = t["quality_checks"]
    qc = qc[qc.checked_at < as_of]
    rc = rc.merge(qc, on="receipt_id", how="left")
    rc["checked"] = rc.checked_at.notna()

    got = rc.groupby("po_line_id").qty.sum()
    lines["qty_received"] = lines.po_line_id.map(got).fillna(0.0)   # rebuilt, not today's value
    lines = lines.drop(columns=["status"])
    if "vendors" in t:
        lines = lines.merge(t["vendors"][["vendor_id", "lane"]], on="vendor_id", how="left")
    else:
        lines["lane"] = "Unknown"
    so = t.get("sales_orders")
    return State(as_of, plan, builds, t["bom"], lines, rc, t["sales_order_lines"],
                 consumable_parts(t["bom"], t["purchase_order_lines"]),
                 so[so.created_at < as_of] if so is not None else None)
