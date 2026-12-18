"""Checks on the saved forecast that every screen reads (skipped if it was not calculated yet:
run `python -m app.load` and `python -m app.snapshot` first)."""
import pandas as pd
import pytest

from app import drill, snapshot


@pytest.fixture(scope="module")
def snap():
    try:
        s = snapshot.saved()
    except Exception:
        s = None
    if s is None:
        pytest.skip("no saved forecast in the database")
    return s


def test_same_numbers_everywhere(snap):
    m = drill.month(snap)
    keys = ["planned", "built", "still_expected", "will_miss"]
    # month = sum of days = sum of orders = sum of products of each order
    for k in keys:
        assert m[k] == sum(d[k] for d in m["days"])
    orders = [drill.order(snap, so) for so in sorted(set(snap.lines.so_id))]
    for k in keys:
        assert m[k] == sum(o[k] for o in orders)
    for o in orders:
        for k in keys:
            assert o[k] == sum(p[k] for p in o["products"]) == sum(d[k] for d in o["days"])
    # a day screen repeats its bar exactly
    d0 = m["days"][-1]
    day = drill.day(snap, d0["build_date"])
    assert all(day[k] == d0[k] for k in keys)
    assert m["planned"] == m["built"] + m["still_expected"] + m["will_miss"]


def test_whatif_with_no_change_changes_nothing(snap):
    so = snap.lines.so_id.iloc[0]
    r = snapshot.what_if(snap, so, [])
    assert abs(r["order_expected_after"] - r["order_expected_before"]) <= 1


def test_whatif_gain_matches_chase_list(snap):
    # the chase list's "gains N units if done today" is the same calculation as the what-if button
    item = next(i for i in snap.chase if i["together"])
    r = snapshot.what_if(snap, item["so_id"], item["actions"])
    assert abs((r["order_expected_after"] - r["order_expected_before"]) - item["units_gained"]) <= 3


def test_actions_take_realistic_time(snap):
    """Approving or chasing never makes parts usable before today, never later than the
    forecast already had them, and a chased supplier is not before 7 days."""
    from app import actions
    st, T = snap.state, snap.state.as_of.normalize()
    open_ = st.po[st.po.qty > st.po.qty_received]
    so, po_id = open_[~open_.approved].iloc[0][["so_id", "po_id"]]
    for kind in ("approve", "chase"):
        new = actions.apply(st, snap.events, so, [dict(kind=kind, po_id=po_id)])
        for old_ev, new_ev in zip(snap.events, new):
            old = {e.source: e.date for e in old_ev if e.so_id == so}
            for e in new_ev:
                if e.source.startswith(po_id):
                    assert T <= e.date <= old[e.source]
                    if kind == "chase" and e.date < old[e.source]:
                        assert e.date >= T + pd.Timedelta(days=actions.CHASE_DAYS)


def test_plan_mistake_kept_out_of_chase(snap):
    mistakes = {m["so_id"] for m in snap.plan_mistakes}
    assert "SO-128" in mistakes
    assert not any("SO-128" in a["action"] and "Raise" in a["action"] for i in snap.chase for a in i["actions"])


def test_past_months_are_what_was_built_by_month_end():
    # October and November on the month picker must equal the back-test's actuals
    from app import backtest
    from app.data import tables
    for month, actual in [("2026-10", 0.487), ("2026-11", 0.528)]:
        s = snapshot.saved(month)
        if s is None:
            pytest.skip("months not saved")
        assert s.past
        tot = s.totals(s.lines)
        a = backtest.actuals(tables(), month)
        assert tot["built"] == pytest.approx(a.actual_built.sum(), abs=len(a))
        assert tot["score"] == pytest.approx(actual, abs=0.001)


def test_january_is_a_draft_with_safe_days():
    s = snapshot.saved("2027-01")
    if s is None:
        pytest.skip("months not saved")
    assert s.draft and s.start_now
    for j in s.start_now:
        assert j["last_safe_day"] <= j["need_day"]
        assert j["need_day"] >= "2027-01-01"
        assert j["late"] == (j["last_safe_day"] < s.as_of)


def test_inbox_value_counted_once_per_product():
    from app import inbox
    d = inbox.inbox()
    if not d["available"]:
        pytest.skip("no inbox")
    rows = pd.DataFrame(d["rows"])
    once = rows.drop_duplicates(["so_id", "fg_code"]).value_at_risk.sum()
    assert rows.groupby(["so_id", "fg_code"]).value_at_risk.nunique(dropna=False).max() == 1
    assert once < rows.value_at_risk.sum()        # the naive sum double counts
    assert len(rows) == 518
