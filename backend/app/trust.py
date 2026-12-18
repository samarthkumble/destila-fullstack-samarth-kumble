"""'Can we trust this?' — the back-test behind the score, saved as a small results file.

    python -m app.trust        (about 8 minutes; writes app/results/trust.json)

For five dates we forecast the month using ONLY data known on that date, with the
frozen settings (model F, 200 simulated months, seed 0), and compare with what was
really built. Model A (trust the promised dates) is shown beside it for comparison.
For 1 Nov we also list the orders where we were most wrong, and the PO that
surprised us most on each: one we gave a low chance that came, or a high chance
that did not.

The results file holds only summary numbers (no raw data), so it ships with the code
and the screen opens instantly. Re-run this after changing the model.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as bt
from .data import tables

OUT = Path(__file__).resolve().parent / "results" / "trust.json"
DATES = [("2026-10", "2026-10-01", None), ("2026-10", "2026-10-15", None), ("2026-11", "2026-11-01", None),
         ("2026-11", "2026-11-15", None), ("2026-12", "2026-12-01", "2026-12-14")]
MAIN = ("2026-11", "2026-11-01")


def _first_usable(t) -> pd.Series:
    """Day each PO line's parts first passed quality check (the full data, i.e. what really happened)."""
    rc = t["receipts"].merge(t["quality_checks"], on="receipt_id")
    rc = rc[rc.qty_passed > 0]
    return rc.groupby("po_line_id").checked_at.min().dt.normalize()


def surprises(t, r: dict, so: str, month_end) -> list[dict]:
    """Open PO lines of the order on the as-of date: our chance of usable parts by month end vs what happened."""
    st, fc = r["state"], r["forecast"]
    usable = _first_usable(t)
    prod = t["products"].set_index("product_code").name
    vend = t["vendors"].set_index("vendor_id").name
    n = len(fc.events)
    by_line = {}
    for ev in fc.events:
        for e in ev:
            if e.so_id == so and e.date <= month_end:
                by_line[e.source] = by_line.get(e.source, 0) + 1 / n
    lines = st.po[(st.po.so_id == so) & (st.po.qty > st.po.qty_received)]
    out = []
    for l in lines.itertuples():
        came = usable.get(l.po_line_id)
        happened = came is not None and pd.Timestamp(r["as_of"]) <= came <= month_end
        chance = min(1.0, by_line.get(l.po_line_id, 0.0))
        out.append(dict(po_id=l.po_id, po_line_id=l.po_line_id, part=prod.get(l.rm_code, l.rm_code),
                        supplier=vend.get(l.vendor_id), approved_then=bool(l.approved),
                        chance=round(chance, 2), arrived=came.strftime("%Y-%m-%d") if happened else None,
                        surprise=round((1.0 if happened else 0.0) - chance, 2)))
    return out


def main():
    t = tables()
    rows, main = [], None
    only_main = "--main-only" in sys.argv and OUT.exists()   # reuse the five-date table, redo the details
    if only_main:
        rows = json.loads(OUT.read_text())["dates"]
        main = bt.run(t, MAIN[0], MAIN[1], "F", keep_forecast=True)
    for month, as_of, until in ([] if only_main else DATES):
        f = bt.run(t, month, as_of, "F", until=until, keep_forecast=(month, as_of) == MAIN)
        a = bt.run(t, month, as_of, "A", until=until)
        rows.append(dict(month=month, as_of=as_of, until=until, planned=f["planned_units"],
                         forecast=f["forecast_score"], low=f["score_low"], high=f["score_high"],
                         actual=f["actual_score"], in_range=f["actual_in_range"],
                         error_pts=100 * (f["forecast_score"] - f["actual_score"]),
                         promised_dates=a["forecast_score"],
                         product_error=f["product_error"], order_error=f["order_error"]))
        print(f"{as_of}: F {f['forecast_score']:.1%} ({f['score_low']:.0%}-{f['score_high']:.0%}) "
              f"actual {f['actual_score']:.1%}  A {a['forecast_score']:.1%}", flush=True)
        if (month, as_of) == MAIN:
            main = f
    month_end = pd.Timestamp(MAIN[0] + "-01") + pd.offsets.MonthEnd(0)
    bo = main["by_order"].assign(abs_err=lambda d: d.error.abs()).sort_values("abs_err", ascending=False)
    wrong = []
    for o in bo.head(6).itertuples():
        s = surprises(t, main, o.so_id, month_end)
        # the PO that moved most in the direction of our miss
        s.sort(key=lambda x: x["surprise"] if o.error < 0 else -x["surprise"], reverse=True)
        wrong.append(dict(so_id=o.so_id, planned=int(o.planned_qty), forecast=round(float(o.forecast_built)),
                          actual=int(o.actual_built), error=round(float(o.error)), surprises=s))
    prod = t["products"].set_index("product_code").name
    by_product = [dict(fg_code=p.fg_code, product=prod.get(p.fg_code, p.fg_code), planned=int(p.planned_qty),
                       forecast=round(float(p.forecast_built)), actual=int(p.actual_built))
                  for p in main["by_product"].sort_values("planned_qty", ascending=False).itertuples()]
    calib = [dict(bucket=str(c.forecast_bucket), lines=int(c.lines), planned=int(c.planned),
                  forecast=float(c.forecast), actual=float(c.actual)) for c in main["calibration"].itertuples()]
    errs = np.array([r["error_pts"] for r in rows])
    res = dict(model="F", draws=200, seed=0, dates=rows, main=dict(month=MAIN[0], as_of=MAIN[1]),
               mean_error_pts=float(errs.mean()), times_low=int((errs < 0).sum()), times_in_range=int(sum(r["in_range"] for r in rows)),
               by_product=by_product, calibration=calib, wrong_orders=wrong)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
    print(f"Saved {OUT}: mean error {errs.mean():+.1f} pts, in range {res['times_in_range']}/5")


if __name__ == "__main__":
    main()
