"""Back-test: score a month as of its first day, using only data known then,
and compare with what was really built. Run:  python -m app.backtest
"""
from __future__ import annotations

import sys

import pandas as pd

from .allocate import allocate
from .asof import known_at
import numpy as np

from .engine import Supply, score
from .forecast import Forecast, forecast


def actuals(t: dict, month: str, until=None) -> pd.DataFrame:
    """What really got built for each plan line of the month (oldest line first, all builds)."""
    month_start = pd.Timestamp(month + "-01")
    month_end = month_start + pd.offsets.MonthEnd(0)
    if until is not None:
        month_end = min(month_end, pd.Timestamp(until))
    plan = t["production_plan"]
    plan = plan[(plan.plan_status == "final") & plan.valid & (plan.build_date <= month_end)]
    a = allocate(plan, t["production_actuals"]).dropna(subset=["plan_line_id"])
    a = a[a.build_date <= month_end]
    out = plan[plan.build_date >= month_start][["plan_line_id", "so_id", "fg_code", "build_date", "planned_qty"]].copy()
    out["actual_built"] = out.plan_line_id.map(a.groupby("plan_line_id").qty.sum()).fillna(0.0)
    out["actual_on_day"] = out.plan_line_id.map(
        a[a.build_date <= a.plan_date].groupby("plan_line_id").qty.sum()).fillna(0.0)
    return out


def hindsight_supply(t: dict, as_of) -> list[Supply]:
    """The parts that really passed quality check on or after as_of, on the day they passed.
    Not a forecast: it checks the simulation itself. Fed perfect knowledge of parts,
    it should reproduce what was built."""
    as_of = pd.Timestamp(as_of)
    lines = t["purchase_order_lines"].merge(t["purchase_orders"][["po_id", "so_id"]], on="po_id")
    rc = t["receipts"].merge(lines[["po_line_id", "so_id", "rm_code"]], on="po_line_id")
    rc = rc.merge(t["quality_checks"], on="receipt_id")
    rc = rc[rc.checked_at >= as_of]
    return [Supply(r.so_id, r.rm_code, r.checked_at.normalize(), float(r.qty_passed), r.receipt_id)
            for r in rc.itertuples()]


def run(t: dict, month: str, as_of: str | None = None, model: str = "A", n: int = 200,
        until=None, bootstrap: bool = True, keep_forecast: bool = False) -> dict:
    as_of = as_of or month + "-01"
    state = known_at(t, as_of)
    if model == "hindsight":
        fc = forecast_from_events(state, month, hindsight_supply(t, as_of), until)
    else:
        fc = forecast(state, month, model, n=n, until=until, bootstrap=bootstrap)
    act = actuals(t, month, until)
    m = fc.lines.merge(act[["plan_line_id", "actual_built", "actual_on_day"]], on="plan_line_id")
    planned = m.planned_qty.sum()
    s = fc.summary()

    def errors(by):
        g = m.groupby(by)[["planned_qty", "forecast_built", "actual_built"]].sum()
        g["error"] = g.forecast_built - g.actual_built
        return g.reset_index()

    by_product, by_order = errors("fg_code"), errors("so_id")
    m["fc_share"] = m.forecast_built / m.planned_qty
    bins = pd.cut(m.fc_share, [-0.01, 0.0, 0.5, 0.99, 1.0], labels=["0%", "1-50%", "51-99%", "100%"])
    calib = m.groupby(bins, observed=True).apply(
        lambda g: pd.Series(dict(lines=len(g), planned=g.planned_qty.sum(),
                                 forecast=g.forecast_built.sum() / g.planned_qty.sum(),
                                 actual=g.actual_built.sum() / g.planned_qty.sum())))
    actual_score = float(m.actual_built.sum() / planned)
    return dict(
        month=month, as_of=as_of, model=model, planned_units=float(planned),
        forecast_score=s["score"], score_low=s["score_low"], score_high=s["score_high"],
        actual_score=actual_score,
        actual_in_range=bool(s["score_low"] <= actual_score <= s["score_high"]),
        forecast_on_day=s["on_day_score"], on_day_low=s["on_day_low"], on_day_high=s["on_day_high"],
        actual_on_day=float(m.actual_on_day.sum() / planned),
        # error that cannot cancel out: sum of |forecast - actual| per product (or order), over planned units
        product_error=float(by_product.error.abs().sum() / planned),
        order_error=float(by_order.error.abs().sum() / planned),
        line_error=float((m.forecast_built - m.actual_built).abs().sum() / planned),
        calibration=calib.reset_index().rename(columns={"fc_share": "forecast_bucket"}),
        by_product=by_product, by_order=by_order, blockers=fc.result.blockers,
        **({"forecast": fc, "state": state, "until": until} if keep_forecast else {}),
    )


def forecast_from_events(state, month, events, until=None) -> Forecast:
    r = score(state, month, "hindsight", events=events, until=until)
    one = np.array([r.summary["score"]]), np.array([r.summary["on_day_score"]])
    return Forecast(r, r.lines, *one)


def report(r: dict) -> str:
    rng = lambda lo, hi: f" (range {lo:.0%}-{hi:.0%})" if hi > lo else ""
    s = (f"{r['month']} as of {r['as_of']}, model {r['model']}: planned {r['planned_units']:,.0f} units\n"
         f"  built by month end  forecast {r['forecast_score']:.1%}{rng(r['score_low'], r['score_high'])}"
         f"  actual {r['actual_score']:.1%}\n"
         f"  built on the day    forecast {r['forecast_on_day']:.1%}{rng(r['on_day_low'], r['on_day_high'])}"
         f"  actual {r['actual_on_day']:.1%}\n"
         f"  error per product {r['product_error']:.1%}, per order {r['order_error']:.1%}, "
         f"per plan line {r['line_error']:.1%} (sum of |forecast-actual| / planned)\n")
    for c in r["calibration"].itertuples():
        s += f"    lines forecast {c.forecast_bucket:>6}: {c.lines:3.0f} lines, forecast {c.forecast:.0%}, actual {c.actual:.0%}\n"
    return s


if __name__ == "__main__":
    from .data import tables
    t = tables()
    for model in (sys.argv[1:] or ["A"]):
        for month in ["2026-10", "2026-11"]:
            print(report(run(t, month, model=model)))
