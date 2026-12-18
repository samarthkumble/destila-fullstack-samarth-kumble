"""Load the CSV export into Postgres.

Two schemas:
  raw   - the CSV files exactly as delivered (all text), for audit.
  core  - typed, cleaned tables the score engine reads.

Every fix or flag is written to core.data_issues, one row per affected record,
so nothing is changed silently. Run:  python -m app.load
"""
from __future__ import annotations

import pandas as pd
from . import config
from .db import create_schemas, write_table

TABLES = [
    "customers", "vendors", "people", "products", "bom",
    "sales_orders", "sales_order_lines", "production_plan", "production_actuals",
    "purchase_orders", "purchase_order_lines", "receipts", "quality_checks",
    "inventory_snapshots",
]


def read_csvs(data_dir=None) -> dict[str, pd.DataFrame]:
    data_dir = data_dir or config.DATA_DIR
    return {
        t: pd.read_csv(data_dir / "tables" / f"{t}.csv", dtype=str, keep_default_na=False)
        for t in TABLES
    }


class Issues:
    """Collects data problems: what, where, which record, what we did."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, code, table, key, detail, action):
        self.rows.append(dict(code=code, table_name=table, record_key=str(key),
                              detail=detail, action=action))

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["code", "table_name", "record_key", "detail", "action"])


def _num(s):
    return pd.to_numeric(s, errors="coerce")


def _date(s):
    return pd.to_datetime(s.replace("", None), errors="coerce")


def clean(raw: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Type the raw tables, apply the documented fixes, and return (tables, issues)."""
    iss = Issues()
    t = {k: v.copy() for k, v in raw.items()}

    # --- master data -------------------------------------------------------
    t["bom"]["qty_per_fg"] = _num(t["bom"]["qty_per_fg"])
    t["bom"]["bom_version"] = _num(t["bom"]["bom_version"]).astype("Int64")
    for fg in t["bom"].loc[t["bom"].bom_status != "approved", "fg_code"].unique():
        iss.add("bom_not_approved", "bom", fg, "BOM is still pending approval",
                "Plan lines for this product score 0, reason 'BOM not approved'")

    # --- sales orders ------------------------------------------------------
    so = t["sales_orders"]
    so["created_at"] = _date(so.created_at)
    so["due_date"] = _date(so.due_date)
    for _, r in so[so.due_date < so.created_at.dt.normalize()].iterrows():
        iss.add("so_due_before_created", "sales_orders", r.so_id,
                f"created {r.created_at:%Y-%m-%d}, due {r.due_date:%Y-%m-%d}", "Flag only")
    sol = t["sales_order_lines"]
    sol["qty"] = _num(sol.qty)
    sol["unit_price"] = _num(sol.unit_price)

    # --- production plan ---------------------------------------------------
    pp = t["production_plan"]
    pp["build_date"] = _date(pp.build_date)
    pp["planned_qty"] = _num(pp.planned_qty)
    pp["valid"] = True
    pp["invalid_reason"] = ""
    cancelled = set(so.loc[so.status == "cancelled", "so_id"])
    m = pp.so_id.isin(cancelled)
    pp.loc[m, ["valid", "invalid_reason"]] = [False, "Sales order cancelled"]
    for _, r in pp[m].iterrows():
        iss.add("plan_on_cancelled_order", "production_plan", r.plan_line_id,
                f"{r.so_id} is cancelled but {r.planned_qty:.0f} x {r.fg_code} planned on {r.build_date:%Y-%m-%d}",
                "Left out of the score; shown as a plan error")
    on_order = set(zip(sol.so_id, sol.fg_code))
    m = [(s, f) not in on_order for s, f in zip(pp.so_id, pp.fg_code)]
    for _, r in pp[m].iterrows():
        iss.add("plan_product_not_on_order", "production_plan", r.plan_line_id,
                f"{r.so_id} never ordered {r.fg_code}; no sales price",
                "Kept in the units score; value shown as 'price unknown'")
    plan_tot = pp[pp.valid & (pp.plan_status == "final")].groupby(["so_id", "fg_code"]).planned_qty.sum()
    so_tot = sol.set_index(["so_id", "fg_code"]).qty
    both = pd.concat([plan_tot, so_tot], axis=1, keys=["plan", "so"]).dropna()
    for (s, f), r in both[both.plan > both.so].iterrows():
        iss.add("plan_above_order_qty", "production_plan", f"{s}/{f}",
                f"planned {r.plan:.0f} in final plans, order is {r.so:.0f}", "Flag only")

    # --- production actuals: same-day repeats are real batches -------------
    pa = t["production_actuals"]
    pa["build_date"] = _date(pa.build_date)
    pa["built_qty"] = _num(pa.built_qty)
    pa.insert(0, "row_no", range(1, len(pa) + 1))
    rep = pa.duplicated(["build_date", "so_id", "fg_code", "built_qty"], keep="first")
    for _, r in pa[rep].iterrows():
        iss.add("build_row_repeated", "production_actuals", f"row {r.row_no}",
                f"{r.build_date:%Y-%m-%d} {r.so_id} {r.fg_code} {r.built_qty:.0f} appears more than once",
                "Kept: separate batches on one day (stock drops match only with them kept)")

    # --- purchase orders ---------------------------------------------------
    po = t["purchase_orders"]
    po["created_at"] = _date(po.created_at)
    po["approved_at"] = _date(po.approved_at)
    pol = t["purchase_order_lines"]
    dup = pol.duplicated(keep="first")
    for _, r in pol[dup].iterrows():
        iss.add("po_line_duplicate", "purchase_order_lines", r.po_line_id,
                "Exact copy of an earlier row (same id, same values)", "Second copy dropped")
    pol = pol[~dup].copy()
    for c in ["qty", "unit_price", "qty_received"]:
        pol[c] = _num(pol[c])
    pol["promised_date"] = _date(pol.promised_date)
    for _, r in pol[pol.qty_received > pol.qty].iterrows():
        iss.add("po_over_received", "purchase_order_lines", r.po_line_id,
                f"ordered {r.qty:.0f}, received {r.qty_received:.0f}", "Kept as received")
    med = pol.groupby("rm_code").unit_price.transform("median")
    for _, r in pol[pol.unit_price < 0.2 * med].iterrows():
        iss.add("part_price_outlier", "purchase_order_lines", r.po_line_id,
                f"{r.rm_code} at Rs {r.unit_price:.2f}, under a fifth of its usual price",
                "Part prices not used; value at risk uses sales prices")
    # ordered less than the order needs (the '80% POs')
    need = sol.merge(t["bom"], on="fg_code")
    need = (need.qty * need.qty_per_fg).groupby([need.so_id, need.rm_code]).sum()
    ordered = pol.merge(po[["po_id", "so_id"]], on="po_id").groupby(["so_id", "rm_code"]).qty.sum()
    c = pd.concat([need, ordered], axis=1, keys=["need", "ordered"]).dropna()
    for (s, rm), r in c[c.ordered < c.need].iterrows():
        iss.add("ordered_less_than_needed", "purchase_order_lines", f"{s}/{rm}",
                f"order needs {r.need:.0f}, POs total {r.ordered:.0f} ({r.ordered / r.need:.0%})",
                "Only the ordered quantity counts as coming; chase list asks for the rest")

    # --- receipts and quality checks ---------------------------------------
    rc = t["receipts"]
    rc["gate_date"] = _date(rc.gate_date)
    rc["grn_date"] = _date(rc.grn_date)
    rc["qty"] = _num(rc.qty)
    for _, r in rc[rc.gate_date.isna()].iterrows():
        iss.add("receipt_no_gate_date", "receipts", r.receipt_id, "gate_date empty",
                "Booking (GRN) date used as arrival")
    for _, r in rc[rc.grn_date < rc.gate_date].iterrows():
        iss.add("receipt_booked_before_gate", "receipts", r.receipt_id,
                f"gate {r.gate_date:%Y-%m-%d}, booked {r.grn_date:%Y-%m-%d}", "Booking (GRN) date used")
    qc = t["quality_checks"]
    qc["checked_at"] = _date(qc.checked_at)
    for c_ in ["qty_passed", "qty_rejected"]:
        qc[c_] = _num(qc[c_])
    for _, r in rc[~rc.receipt_id.isin(qc.receipt_id)].iterrows():
        iss.add("receipt_no_quality_check", "receipts", r.receipt_id,
                f"booked {r.grn_date:%Y-%m-%d}, no quality check yet", "Counted as 'in quality check', not usable")
    x = rc.merge(pol[["po_line_id", "po_id"]], on="po_line_id").merge(po, on="po_id")
    for _, r in x[x.approved_at.isna()].iterrows():
        iss.add("receipt_on_unapproved_po", "receipts", r.receipt_id,
                f"{r.po_id} never approved, stock booked {r.grn_date:%Y-%m-%d}", "Stock counted; PO flagged")
    for _, r in x[x.grn_date < x.approved_at.dt.normalize()].iterrows():
        iss.add("receipt_before_approval", "receipts", r.receipt_id,
                f"booked {r.grn_date:%Y-%m-%d}, {r.po_id} approved {r.approved_at:%Y-%m-%d}", "Stock counted; flag only")

    # --- stock snapshots (cross-check only) --------------------------------
    inv = t["inventory_snapshots"]
    inv["snapshot_date"] = _date(inv.snapshot_date)
    inv["qty_usable"] = _num(inv.qty_usable)
    never = set(pol.rm_code) - set(inv.rm_code)
    for rm in sorted(never):
        iss.add("part_missing_from_stock_records", "inventory_snapshots", rm,
                "Received and passed quality check, but never in any stock snapshot",
                "Usable stock worked out from receipts, checks and builds")
    consumables = sorted(set(t["bom"].rm_code) - set(pol.rm_code) - _pending_only_parts(t["bom"]))
    for rm in consumables:
        iss.add("part_never_purchased", "bom", rm, "Never on any PO; only held as free stock",
                "Assumed always available")

    t["purchase_order_lines"] = pol
    return t, iss.frame()


def _pending_only_parts(bom: pd.DataFrame) -> set[str]:
    """Parts used only by products whose BOM is not approved."""
    ok = set(bom.loc[bom.bom_status == "approved", "rm_code"])
    return set(bom.rm_code) - ok


def consumable_parts(bom: pd.DataFrame, po_lines: pd.DataFrame) -> set[str]:
    """Small parts never bought on a PO (screws, labels...): assumed available."""
    return set(bom.rm_code) - set(po_lines.rm_code) - _pending_only_parts(bom)


def load(data_dir=None) -> pd.DataFrame:
    raw = read_csvs(data_dir)
    tables, issues = clean(raw)
    create_schemas()
    for name, df in raw.items():
        write_table(df, name, "raw")
    for name, df in tables.items():
        write_table(df, name, "core")
    write_table(issues, "data_issues", "core")
    from . import snapshot
    snapshot.clear()   # results of the old data are no longer valid
    inbox = data_dir_path(data_dir) / "bonus" / "value_chain_inbox.csv"
    if inbox.exists():   # bonus: the Value Chain Inbox export, kept as delivered (numbers typed)
        df = pd.read_csv(inbox)
        write_table(df.astype(str), "value_chain_inbox", "raw")
        write_table(df, "value_chain_inbox", "core")
    return issues


def data_dir_path(data_dir=None):
    return data_dir or config.DATA_DIR


if __name__ == "__main__":
    issues = load()
    print(issues.groupby("code").size().sort_values(ascending=False).to_string())
