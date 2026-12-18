"""What "doing an action today" means for the parts, used by the chase list AND the
what-if button, so both always give the same answer.

Nothing arrives the moment it is approved. Each action moves the parts to a realistic
date, drawn separately in each saved simulated month:

  approve  (a PO waiting for approval)  today + the usual wait from approval to usable
                                         parts, learned from approved POs (same supplier
                                         if it has enough history, else its lane, else all)
  chase    (a late or slow supplier)    parts arrive in CHASE_DAYS days, then the usual
                                         quality check time
  new_po   (no PO, too little ordered,  a new PO for the shortfall, usable after the usual
            or short / rejected)        time from raising a PO to usable parts (approval
                                         included), learned from all POs
  qc       (parts waiting in QC)        usable today
  date     (what-if screen)             the parts are usable from the date you pick

An action never makes parts later than the forecast already had them: if a simulated
month already had the PO arriving sooner, it keeps that date.
"""
from __future__ import annotations

import dataclasses
import zlib

import numpy as np
import pandas as pd

from .asof import State
from .engine import Supply, usable_now
from .supply import learn

CHASE_DAYS = 7

KIND_OF_REASON = {
    "PO waiting for approval": "approve",
    "In quality check": "qc",
    "No PO raised": "new_po",
    "Ordered too little": "new_po",
    "Short or rejected": "new_po",
}

ASSUMES = {
    "approve": "parts then take the supplier's usual time after approval",
    "chase": f"assumes the parts arrive in {CHASE_DAYS} days, then the usual quality check",
    "new_po": "a new PO takes the usual time from raising to usable parts",
    "qc": "parts usable today",
    "bom": "parts list approved today",
}


def kind(reason: str) -> str:
    return KIND_OF_REASON.get(reason, "bom" if reason == "BOM not approved" else "chase")


_cache: dict = {}


def _ctx(state: State):
    """History learned once from everything known at as_of (no resampling), and usable stock."""
    k = id(state)
    if k not in _cache:
        lanes = state.po.drop_duplicates("vendor_id").set_index("vendor_id").lane.to_dict()
        usual = state.po.groupby("rm_code").vendor_id.agg(lambda v: v.value_counts().index[0]).to_dict()
        _cache[k] = dict(hist=learn(state), pool=usable_now(state), lanes=lanes, usual=usual)
    return _cache[k]


def _rng(*key) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32("|".join(map(str, key)).encode()))


def shortfall(state: State, so: str, rm: str, need: float) -> float:
    """Parts still missing for this order after stock, open POs and parts in QC."""
    c = _ctx(state)
    po = state.po[(state.po.so_id == so) & (state.po.rm_code == rm)]
    rc = state.receipts[(state.receipts.so_id == so) & (state.receipts.rm_code == rm) & ~state.receipts.checked]
    have = c["pool"].get((so, rm), 0.0) + float((po.qty - po.qty_received).clip(lower=0).sum()) + float(rc.qty.sum())
    return max(0.0, need - have)


def dates(state: State, so: str, action: dict, n: int) -> dict:
    """For one action: {source or ("new", rm): [date or None per simulated month]} plus qty for new POs."""
    c, T, k = _ctx(state), state.as_of.normalize(), action["kind"]
    hist, out = c["hist"], {}
    if k in ("approve", "chase"):
        lines = state.po[(state.po.po_id == action["po_id"]) & (state.po.so_id == so) & (state.po.qty > state.po.qty_received)]
        for l in lines.itertuples():
            rng = _rng(so, k, l.po_line_id)
            if k == "approve":
                gaps = [hist.s_after_approval.draw(rng, l.vendor_id, l.lane) for _ in range(n)]
            else:
                gaps = [CHASE_DAYS + (hist.qc.draw(rng, l.vendor_id, None) or 0) for _ in range(n)]
            out[l.po_line_id] = [None if g is None else T + pd.Timedelta(days=int(g)) for g in gaps]
    elif k == "qc":
        rc = state.receipts[(state.receipts.so_id == so) & state.receipts.rm_code.isin(action["parts"]) & ~state.receipts.checked]
        for r in rc.itertuples():
            out[r.receipt_id] = [T] * n
    elif k == "new_po":
        for rm in action["parts"]:
            v = c["usual"].get(rm)
            rng = _rng(so, k, rm)
            leads = [hist.s_lead.draw(rng, v, c["lanes"].get(v)) for _ in range(n)]
            out[("new", rm)] = [None if g is None else T + pd.Timedelta(days=int(g)) for g in leads]
    return out


def apply(state: State, events_per_draw: list, so: str, actions: list[dict], need: pd.DataFrame | None = None) -> list:
    """The saved supply draws of order `so`, with the actions done today (see module doc).
    `need`: the order's remaining need per part (chase.order_need), for new-PO quantities."""
    n = len(events_per_draw)
    moves, new = {}, {}
    for a in actions:
        if a["kind"] == "date":
            continue
        for key, ds in dates(state, so, a, n).items():
            if isinstance(key, tuple):
                rm = key[1]
                q = float((need[need.rm_code == rm].remaining * need[need.rm_code == rm].qty_per_fg).sum()) if need is not None else 0.0
                new[rm] = (ds, shortfall(state, so, rm, q))
            else:
                moves[key] = ds
    exact = [a for a in actions if a["kind"] == "date"]
    out = []
    for i, ev in enumerate(events_per_draw):
        mine = []
        for e in ev:
            if e.so_id != so:
                continue
            if e.source.startswith("new PO") and e.rm_code in new:
                continue   # replaced by the PO raised today
            if e.source in moves and moves[e.source][i] is not None and moves[e.source][i] < e.date:
                e = dataclasses.replace(e, date=moves[e.source][i])
            for a in exact:
                if a.get("source") == e.source or (a.get("rm_code") == e.rm_code and not a.get("qty")):
                    e = dataclasses.replace(e, date=pd.Timestamp(a["date"]))
            mine.append(e)
        for rm, (ds, q) in new.items():
            if q > 0 and ds[i] is not None:
                mine.append(Supply(so, rm, ds[i], q, f"what-if new PO {so}/{rm}"))
        for a in exact:
            if a.get("qty"):
                mine.append(Supply(so, a["rm_code"], pd.Timestamp(a["date"]), float(a["qty"]), "what-if"))
        out.append(mine)
    return out
