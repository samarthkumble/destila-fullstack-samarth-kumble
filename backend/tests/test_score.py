"""Tests on the score maths, on small hand-made data (no database needed)."""
import pandas as pd
import pytest

from app.allocate import allocate
from app.asof import known_at
from app.engine import Supply, group, score, usable_now

D = pd.Timestamp


def tables(plan, builds=(), bom=None, pos=(), receipts=(), checks=(), so_lines=None):
    """Build the cleaned-table dict the engine expects from short tuples."""
    plan = pd.DataFrame(plan, columns=["plan_line_id", "build_date", "so_id", "fg_code", "planned_qty"])
    plan["build_date"] = pd.to_datetime(plan.build_date)
    plan["plan_status"], plan["valid"] = "final", True
    builds = pd.DataFrame(list(builds), columns=["build_date", "so_id", "fg_code", "built_qty"])
    builds["build_date"] = pd.to_datetime(builds.build_date)
    bom = pd.DataFrame(bom or [("FG", "P1", 1, "approved")],
                       columns=["fg_code", "rm_code", "qty_per_fg", "bom_status"])
    po = pd.DataFrame([(p[0], p[1], p[2], p[3]) for p in pos],
                      columns=["po_id", "so_id", "created_at", "approved_at"])
    for c in ["created_at", "approved_at"]:
        po[c] = pd.to_datetime(po[c])
    po["status"], po["vendor_id"] = "approved", "V1"
    pol = pd.DataFrame([(p[0] + "-1", p[0], p[4], p[5], p[6], 0) for p in pos],
                       columns=["po_line_id", "po_id", "rm_code", "qty", "promised_date", "qty_received"])
    pol["promised_date"] = pd.to_datetime(pol.promised_date)
    rc = pd.DataFrame(list(receipts), columns=["receipt_id", "po_line_id", "grn_date", "qty"])
    rc["grn_date"] = pd.to_datetime(rc.grn_date)
    qc = pd.DataFrame(list(checks), columns=["receipt_id", "checked_at", "qty_passed", "qty_rejected"])
    qc["checked_at"] = pd.to_datetime(qc.checked_at)
    sol = pd.DataFrame(so_lines or [("SO1", "FG", 100, 100.0)], columns=["so_id", "fg_code", "qty", "unit_price"])
    return dict(production_plan=plan, production_actuals=builds, bom=bom, purchase_orders=po,
                purchase_order_lines=pol, receipts=rc, quality_checks=qc, sales_order_lines=sol)


# ------------------------------------------------------------------ allocation
def test_builds_fill_oldest_plan_line_first_across_months():
    # SO-128 case: October planned 400, November 600, 800 built in November.
    plan = pd.DataFrame({"plan_line_id": ["OCT", "NOV"], "so_id": "S", "fg_code": "F",
                         "build_date": [D("2026-10-10"), D("2026-11-10")], "planned_qty": [400, 600]})
    builds = pd.DataFrame({"so_id": ["S"], "fg_code": ["F"], "build_date": [D("2026-11-12")], "built_qty": [800]})
    a = allocate(plan, builds).groupby("plan_line_id").qty.sum()
    assert a["OCT"] == 400 and a["NOV"] == 400


def test_build_beyond_plan_is_reported_not_lost():
    plan = pd.DataFrame({"plan_line_id": ["L1"], "so_id": "S", "fg_code": "F",
                         "build_date": [D("2026-11-10")], "planned_qty": [100]})
    builds = pd.DataFrame({"so_id": ["S"], "fg_code": ["F"], "build_date": [D("2026-11-10")], "built_qty": [130]})
    a = allocate(plan, builds)
    assert a.qty.sum() == 130 and a[a.plan_line_id.isna()].qty.sum() == 30


# ------------------------------------------------------------------ as-of view
def test_known_at_hides_the_future_and_rebuilds_received_qty():
    t = tables(plan=[("L1", "2026-11-05", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-11-03", "P1", 100, "2026-10-20")],
               receipts=[("R1", "PO1-1", "2026-10-25", 60), ("R2", "PO1-1", "2026-11-04", 40)],
               checks=[("R1", "2026-10-26", 60, 0), ("R2", "2026-11-05", 40, 0)])
    s = known_at(t, "2026-11-01")
    assert s.po.qty_received.tolist() == [60]           # R2 not yet booked
    assert s.po.approved.tolist() == [False]            # approved on 3 Nov, after as_of
    assert set(s.receipts.receipt_id) == {"R1"}


def test_usable_now_subtracts_parts_used_by_builds():
    t = tables(plan=[("L1", "2026-11-02", "SO1", "FG", 100)],
               builds=[("2026-11-02", "SO1", "FG", 30)],
               bom=[("FG", "P1", 2, "approved")],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 200, "2026-10-20")],
               receipts=[("R1", "PO1-1", "2026-10-20", 200)], checks=[("R1", "2026-10-21", 200, 0)])
    assert usable_now(known_at(t, "2026-11-03"))[("SO1", "P1")] == 200 - 30 * 2


# ------------------------------------------------------------------ simulation
def _score(t, as_of="2026-11-01", month="2026-11"):
    return score(known_at(t, as_of), month)


def test_scarcest_part_limits_the_build():
    t = tables(plan=[("L1", "2026-11-02", "SO1", "FG", 100)],
               bom=[("FG", "P1", 1, "approved"), ("FG", "P2", 2, "approved")],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-10-20"),
                    ("PO2", "SO1", "2026-10-01", "2026-10-01", "P2", 120, "2026-10-20")],
               receipts=[("R1", "PO1-1", "2026-10-20", 100), ("R2", "PO2-1", "2026-10-20", 120)],
               checks=[("R1", "2026-10-21", 100, 0), ("R2", "2026-10-21", 120, 0)])
    r = _score(t)
    assert r.lines.forecast_built.tolist() == [60]       # 120 of P2 / 2 per product
    assert r.summary["score"] == pytest.approx(0.6)
    assert r.blockers.rm_code.tolist() == ["P2"]


def test_promised_parts_arrive_on_promised_day_and_late_means_not_on_day():
    t = tables(plan=[("L1", "2026-11-03", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-11-10")])
    r = _score(t)
    assert r.lines.forecast_built.tolist() == [100]      # arrives 10 Nov, built 10 Nov
    assert r.lines.forecast_on_day.tolist() == [0]       # planned 3 Nov: late


def test_never_builds_before_the_planned_day():
    t = tables(plan=[("L1", "2026-11-20", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-11-02")])
    r = _score(t)
    assert r.lines.forecast_on_day.tolist() == [100]


def test_part_promised_after_month_end_counts_zero():
    t = tables(plan=[("L1", "2026-11-03", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-12-05")])
    r = _score(t)
    assert r.summary["score"] == 0
    assert r.blockers.reason.tolist() == ["Promised after month end"]


def test_older_line_gets_parts_first_and_counts_as_catch_up():
    t = tables(plan=[("OLD", "2026-10-30", "SO1", "FG", 50), ("NEW", "2026-11-03", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-11-02")])
    r = _score(t)
    assert r.lines.forecast_built.tolist() == [50]       # only 50 left for November's line
    assert r.catch_up_units == 50


def test_unapproved_bom_scores_zero():
    t = tables(plan=[("L1", "2026-11-03", "SO1", "FG", 100)],
               bom=[("FG", "P1", 1, "pending")],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2026-10-20")])
    r = _score(t)
    assert r.summary["score"] == 0
    assert r.blockers.reason.tolist() == ["BOM not approved"]


def test_no_sunday_builds():
    # 1 Nov 2026 is a Sunday: the part is there but the build waits for Monday.
    t = tables(plan=[("L1", "2026-11-01", "SO1", "FG", 10)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 10, "2026-10-01")])
    r = _score(t)
    assert r.lines.forecast_built.tolist() == [10] and r.lines.forecast_on_day.tolist() == [0]


def test_rollups_add_up_to_the_month():
    t = tables(plan=[("L1", "2026-11-02", "SO1", "FG", 100), ("L2", "2026-11-03", "SO2", "FG", 50)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 70, "2026-10-20")],
               so_lines=[("SO1", "FG", 100, 10.0), ("SO2", "FG", 50, 10.0)])
    r = _score(t)
    for by in (["so_id"], ["build_date"], ["fg_code"]):
        g = group(r.lines, by)
        assert g.planned.sum() == r.summary["planned_units"]
        assert g.forecast.sum() == r.summary["forecast_units"]
    assert r.summary["value_at_risk"] == (30 + 50) * 10.0


def test_supply_override_is_used():
    t = tables(plan=[("L1", "2026-11-03", "SO1", "FG", 100)],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 100, "2027-01-01")])
    r = score(known_at(t, "2026-11-01"), "2026-11",
              events=[Supply("SO1", "P1", D("2026-11-03"), 40, "x")])
    assert r.lines.forecast_built.tolist() == [40]


# ------------------------------------------------------------------ learned supply
import numpy as np

from app.supply import Pool


def test_pool_only_draws_waits_at_least_as_long_as_the_po_is_already_old():
    df = pd.DataFrame({"vendor_id": "V1", "lane": "Domestic", "lead": list(range(1, 21))})
    rng = np.random.default_rng(0)
    draws = [Pool(df, "lead").draw(rng, "V1", "Domestic", at_least=15) for _ in range(200)]
    assert min(draws) >= 15


def test_pool_says_not_this_month_when_no_history_is_that_long():
    df = pd.DataFrame({"vendor_id": "V1", "lane": "Domestic", "lead": [3, 5, 8]})
    assert Pool(df, "lead").draw(np.random.default_rng(0), "V1", "Domestic", at_least=30) is None


def test_product_needs_all_parts_in_the_same_draw():
    # Two parts, each arrives in time in exactly one of two draws, never both:
    # a weakest-part shortcut would say 50%; the real answer is 0 in each draw.
    t = tables(plan=[("L1", "2026-11-10", "SO1", "FG", 10)],
               bom=[("FG", "P1", 1, "approved"), ("FG", "P2", 1, "approved")],
               pos=[("PO1", "SO1", "2026-10-01", "2026-10-01", "P1", 10, "2026-11-05"),
                    ("PO2", "SO1", "2026-10-01", "2026-10-01", "P2", 10, "2026-11-05")])
    s = known_at(t, "2026-11-01")
    early, late = D("2026-11-05"), D("2026-12-05")
    draw1 = [Supply("SO1", "P1", early, 10, "a"), Supply("SO1", "P2", late, 10, "b")]
    draw2 = [Supply("SO1", "P1", late, 10, "a"), Supply("SO1", "P2", early, 10, "b")]
    assert [score(s, "2026-11", events=d).summary["score"] for d in (draw1, draw2)] == [0, 0]


from app.supply import Survival


def test_daily_chance_counts_open_pos_as_still_waiting():
    # 20 POs arrived on day 5; 20 more are still open at day 30.
    df = pd.DataFrame({"vendor_id": "V1", "lane": "Domestic",
                       "d": [5] * 20 + [30] * 20, "arrived": [True] * 20 + [False] * 20})
    h = Survival(df, "d", "arrived").hazard("V1", "Domestic")
    assert h[5] == pytest.approx(20 / 40)      # half of those still waiting on day 5 arrived
    assert h[10] == 0                          # nobody waiting at day 10 has arrived since


def test_old_stuck_po_is_not_about_to_arrive():
    # Learned only from arrivals, a 30-day-old PO would look certain to arrive.
    # Counting the open POs, nothing that old has ever arrived: no arrival drawn.
    df = pd.DataFrame({"vendor_id": "V1", "lane": "Domestic",
                       "d": [5] * 20 + [60] * 20, "arrived": [True] * 20 + [False] * 20})
    s = Survival(df, "d", "arrived")
    rng = np.random.default_rng(0)
    assert all(s.draw(rng, "V1", "Domestic", at_least=30, horizon=30) is None for _ in range(50))
