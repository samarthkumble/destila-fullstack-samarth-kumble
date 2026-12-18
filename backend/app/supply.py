"""Supply models learned from history: when will open POs really deliver?

Everything here is learned from `state`, which only holds rows dated before
state.as_of, so a back-test never sees the future.

Each model returns one random draw of future deliveries (a list of Supply).
Running the month many times with different draws gives a range, and because
each draw decides all parts together, a product is only built in a draw when
every one of its parts has arrived in that draw (no "weakest part" shortcut).

  L  (idea 1) lead time = days from PO creation to parts usable, per supplier.
  G  (idea 2) as L, but approval is a gate: parts are usable at the later of
              (PO created + supplier lead time) and (approval + a short gap).
  H  (idea 3) as G, but every wait is learned as a daily chance by age from ALL
              POs, still-open ones included, so an old stuck PO no longer looks
              about to arrive.
  F  (idea 4) as H, plus POs not raised yet: for a part an order needs but has no
              PO for, a daily chance that the buyer raises it (learned from how long
              after the sales order POs were raised, unraised parts counted), then
              the same approval and delivery waits as any PO.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .asof import State
from .engine import Supply

MIN_SAMPLES = 8          # below this, fall back from supplier to lane to everyone
NOT_THIS_MONTH = pd.Timestamp("2099-01-01")


def _groups(keys: pd.Series):
    """Row positions of each key, in row order (what DataFrame.groupby gives), without pandas groupby."""
    codes, uniques = pd.factorize(keys)          # missing keys get -1 and are left out, as groupby does
    order = np.argsort(codes, kind="stable")
    bounds = np.searchsorted(codes[order], np.arange(len(uniques) + 1))
    return {u: order[bounds[i]:bounds[i + 1]] for i, u in enumerate(uniques)}


class Pool:
    """Empirical samples (in days) at three levels: supplier, lane, all."""

    def __init__(self, df: pd.DataFrame, col: str):
        df = df.dropna(subset=[col])
        arr = df[col].to_numpy()
        self.by_vendor = {k: arr[ix] for k, ix in _groups(df["vendor_id"]).items()}
        self.by_lane = {k: arr[ix] for k, ix in _groups(df["lane"]).items()}
        self.all = arr

    def draw(self, rng, vendor, lane, at_least: float = 0) -> float | None:
        """One sample >= at_least (the PO is already that old and has not delivered).
        Falls back to a wider pool when the narrow one has too few such samples."""
        for arr in (self.by_vendor.get(vendor), self.by_lane.get(lane), self.all):
            if arr is None:
                continue
            ok = arr[arr >= at_least]
            if len(ok) >= MIN_SAMPLES or (arr is self.all and len(ok)):
                return float(rng.choice(ok))
        return None   # never seen a wait this long: assume not this month


class Survival:
    """Daily arrival chance by age, learned from ALL POs known at as_of.

    A PO that has delivered counts as an arrival at its age; a PO still open counts
    as "survived" up to today's age (it is not thrown away). For each age a:
        chance it arrives on day a = arrivals at age a / POs still waiting at age a
    So a very old PO gets the chance seen among very old POs, which is low when
    old POs mostly keep waiting. Where fewer than MIN_AT_RISK POs ever got that old,
    a single long-run chance is used, pooled over all ages from there on.
    Levels: supplier, else lane (Domestic/Import), else all POs, chosen per age.
    """

    MIN_AT_RISK = 20
    MAX_AGE = 400

    def __init__(self, df: pd.DataFrame, dur: str, event: str):
        df = df.dropna(subset=[dur])
        d = df[dur].clip(lower=0).astype(int).to_numpy()
        e = df[event].astype(bool).to_numpy()
        self.all = self._table(d, e)
        self.by_lane = {k: self._table(d[ix], e[ix]) for k, ix in _groups(df["lane"]).items()}
        self.by_vendor = {k: self._table(d[ix], e[ix]) for k, ix in _groups(df["vendor_id"]).items()}
        self._cache = {}

    def _table(self, d, e):
        ages = np.arange(self.MAX_AGE + 1)
        # POs still waiting at each age = how many lasted at least that long (reverse running count)
        at_risk = np.cumsum(np.bincount(np.minimum(d, self.MAX_AGE), minlength=self.MAX_AGE + 1)[::-1])[::-1]
        at_risk = at_risk[: len(ages)]
        events = np.bincount(d[e], minlength=self.MAX_AGE + 1)[: self.MAX_AGE + 1]
        return at_risk, events

    def hazard(self, vendor, lane) -> np.ndarray:
        key = (vendor, lane)
        if key in self._cache:
            return self._cache[key]
        h = np.full(self.MAX_AGE + 1, np.nan)
        for tab in (self.by_vendor.get(vendor), self.by_lane.get(lane), self.all):
            if tab is None:
                continue
            at_risk, events = tab
            ok = np.isnan(h) & (at_risk >= self.MIN_AT_RISK)
            h[ok] = events[ok] / at_risk[ok]
        # long-run tail chance for ages too rare to measure, from the all-PO table
        at_risk, events = self.all
        thin = np.where(at_risk < self.MIN_AT_RISK)[0]
        if len(thin):
            a0 = thin[0]
            exposure = at_risk[a0:].sum()
            tail = events[a0:].sum() / exposure if exposure else 0.0
            h[np.isnan(h)] = tail
        h = np.nan_to_num(h)
        self._cache[key] = h
        return h

    def draw(self, rng, vendor, lane, at_least: int = 0, horizon: int = 120) -> int | None:
        """Age at which it arrives, given it has not arrived before `at_least`;
        None if not within `horizon` days."""
        h = self.hazard(vendor, lane)
        start, stop = max(int(at_least), 0), int(at_least) + horizon
        n = stop - start
        if n <= 0:
            return None
        # one random number per day until it arrives, as before, but drawn in one batch;
        # the generator is then wound back to just after the day it arrived, so every
        # later draw is exactly what the day-by-day loop would have given
        u = rng.random(n)
        hit = np.flatnonzero(u < h[np.minimum(np.arange(start, stop), self.MAX_AGE)])
        if hit.size == 0:
            return None
        i = int(hit[0])
        if i + 1 < n:
            rng.bit_generator.advance(2 ** 128 - (n - i - 1))
        return start + i


@dataclass
class History:
    lead: Pool           # PO created -> first parts usable (all POs)
    lead_fast: Pool      # same, only POs approved within 2 days (pure supplier time)
    gate: Pool           # approval -> first parts usable, POs that waited > 7 days
    approval: Pool       # PO created -> approved
    qc: Pool             # booked in -> quality check done
    s_lead: "Survival | None" = None       # H: created -> usable, open POs counted
    s_lead_fast: "Survival | None" = None  # H: same, POs approved within 2 days
    s_gate: "Survival | None" = None       # H: approval -> usable, POs that waited > 7 days
    s_approval: "Survival | None" = None   # H: created -> approved, unapproved POs counted
    s_after_approval: "Survival | None" = None  # H: approval -> usable, all approved POs
    s_raise: "Survival | None" = None      # F: sales order created -> PO raised, per order-part
    unraised: "pd.DataFrame | None" = None  # F: order-part needs with no PO yet


def learn(state: State, rng=None) -> History:
    """Learn every wait from history known at as_of.
    With `rng`, learn from a bootstrap resample of the history instead (POs drawn
    with replacement): each resample is a history that could equally have happened,
    so running each simulated month on its own resample makes the range include
    our uncertainty about how fast each supplier really is. All POs of a supplier
    share the same resample in a month, so their delays move together."""
    po, heads, allrc = _base(state)
    if rng is not None:
        po, heads = _resample(po, rng), _resample(heads, rng)
    return History(
        lead=Pool(po, "lead"),
        lead_fast=Pool(po[po.wait <= 2], "lead"),
        gate=Pool(po[po.wait > 7], "gate_gap"),
        approval=Pool(heads, "wait"),
        qc=Pool(allrc, "qc_days"),
        s_lead=Survival(po, "lead_or_age", "arrived"),
        s_lead_fast=Survival(po[po.wait <= 2], "lead_or_age", "arrived"),
        s_gate=Survival(po[po.wait > 7], "gate_or_age", "arrived"),
        s_approval=Survival(heads, "wait_or_age", "is_approved"),
        s_after_approval=Survival(po[po.approved], "gate_or_age", "arrived"),
        **_raise_history(state, rng),
    )


_bases: dict = {}


def _cached(kind, state, fn):
    """Per-state cache (the history tables do not change between simulated months)."""
    k = (kind, id(state))
    hit = _bases.get(k)
    if hit is None or hit[0] is not state:
        if len(_bases) > 16:
            _bases.clear()
        hit = _bases[k] = (state, fn(state))
    return hit[1]


def _base(state: State):
    def make(state):
        po = state.po.copy()
        rc = state.receipts[state.receipts.checked & (state.receipts.qty_passed > 0)]
        first = rc.groupby("po_line_id").checked_at.min().dt.normalize()
        po["usable"] = po.po_line_id.map(first)
        day = lambda s: s.dt.normalize()
        T = state.as_of.normalize()
        po["lead"] = (po.usable - day(po.created_at)).dt.days
        appr = po.approved_at.where(po.approved)
        po["wait"] = (appr - po.created_at).dt.total_seconds() / 86400
        po["gate_gap"] = (po.usable - day(appr)).dt.days.clip(lower=0)
        # for the survival versions: open POs are counted as still waiting at today's age
        po["arrived"] = po.usable.notna()
        po["lead_or_age"] = po.lead.fillna((T - day(po.created_at)).dt.days)
        po["gate_or_age"] = po.gate_gap.fillna((T - day(appr)).dt.days)
        heads = po.drop_duplicates("po_id").copy()
        heads["is_approved"] = heads.approved
        heads["wait_or_age"] = heads.wait.fillna((state.as_of - heads.created_at).dt.total_seconds() / 86400)
        allrc = state.receipts[state.receipts.checked].copy()
        allrc["qc_days"] = (allrc.checked_at.dt.normalize() - allrc.grn_date).dt.days
        allrc = allrc.merge(state.po[["po_line_id", "lane"]], on="po_line_id", how="left")
        return po, heads, allrc
    return _cached("base", state, make)


def _resample(df: pd.DataFrame, rng) -> pd.DataFrame:
    return df.iloc[rng.integers(0, len(df), len(df))].reset_index(drop=True)


def _need(state: State) -> pd.DataFrame:
    T = state.as_of
    so = state.so_lines.merge(state.sales_orders[["so_id", "created_at"]], on="so_id")
    so = so[so.created_at < T]
    bom = state.bom[(state.bom.bom_status == "approved") & ~state.bom.rm_code.isin(state.consumables)]
    need = so.merge(bom, on="fg_code")
    need["need"] = need.qty * need.qty_per_fg
    need = need.groupby(["so_id", "rm_code"]).agg(need=("need", "sum"), so_created=("created_at", "first")).reset_index()
    raised = state.po.groupby(["so_id", "rm_code"]).created_at.min().rename("po_created")
    need = need.join(raised, on=["so_id", "rm_code"])
    usual = state.po.groupby("rm_code").vendor_id.agg(lambda v: v.value_counts().index[0])
    lane = state.po.drop_duplicates("vendor_id").set_index("vendor_id").lane
    need["vendor_id"] = need.rm_code.map(usual)
    need["lane"] = need.vendor_id.map(lane)
    need["raised"] = need.po_created.notna()
    need["raise_or_age"] = ((need.po_created.fillna(T) - need.so_created).dt.total_seconds() / 86400).clip(lower=0)
    return need


def _raise_history(state: State, rng=None) -> dict:
    """Every (sales order, part) the orders known at as_of need, and whether a PO was raised."""
    if state.sales_orders is None:
        return dict(s_raise=None, unraised=pd.DataFrame())
    need = _cached("raise", state, _need)
    hist = _resample(need, rng) if rng is not None else need
    return dict(s_raise=Survival(hist, "raise_or_age", "raised"), unraised=need[~need.raised])


def _waiting_qc(state, hist, rng) -> list[Supply]:
    out = []
    for r in state.receipts[~state.receipts.checked].itertuples():
        age = (state.as_of - r.grn_date).days
        d = hist.qc.draw(rng, r.vendor_id, None, at_least=age)
        when = r.grn_date + pd.Timedelta(days=d) if d is not None else state.as_of
        out.append(Supply(r.so_id, r.rm_code, max(when, state.as_of), float(r.qty), r.receipt_id))
    return out


def _open_lines(state):
    po = state.po
    return po[po.qty > po.qty_received]


def draw_lead_times(state: State, hist: History, rng) -> list[Supply]:
    """Idea 1: each open PO delivers after a lead time drawn from its supplier's history,
    given that it has not delivered yet."""
    out = _waiting_qc(state, hist, rng)
    T = state.as_of
    for r in _open_lines(state).itertuples():
        created = r.created_at.normalize()
        d = hist.lead.draw(rng, r.vendor_id, r.lane, at_least=(T - created).days)
        when = created + pd.Timedelta(days=d) if d is not None else NOT_THIS_MONTH
        out.append(Supply(r.so_id, r.rm_code, max(when, T), float(r.qty - r.qty_received), r.po_line_id))
    return out


def draw_with_gate(state: State, hist: History, rng, tries: int = 30) -> list[Supply]:
    """Idea 2: usable at the later of (created + supplier time) and (approval + gap).
    Approval dates for POs not yet approved are drawn from past approval waits."""
    out = _waiting_qc(state, hist, rng)
    T = state.as_of
    for r in _open_lines(state).itertuples():
        created = r.created_at.normalize()
        age = (T - created).days
        when = NOT_THIS_MONTH
        if r.approved:
            approved = r.approved_at.normalize()
        else:
            w = hist.approval.draw(rng, r.vendor_id, r.lane, at_least=age)
            approved = created + pd.Timedelta(days=int(np.ceil(w))) if w is not None else None
        if approved is not None:
            for _ in range(tries):   # keep only draws consistent with "not delivered before T"
                lead = hist.lead_fast.draw(rng, r.vendor_id, r.lane)
                gap = hist.gate.draw(rng, r.vendor_id, r.lane)
                if lead is None or gap is None:
                    break
                cand = max(created + pd.Timedelta(days=lead), approved + pd.Timedelta(days=gap))
                if cand >= T:
                    when = cand
                    break
            else:
                d = hist.lead_fast.draw(rng, r.vendor_id, r.lane, at_least=age)
                when = max(created + pd.Timedelta(days=d), T) if d is not None else NOT_THIS_MONTH
        out.append(Supply(r.so_id, r.rm_code, max(when, T), float(r.qty - r.qty_received), r.po_line_id))
    return out


def draw_survival(state: State, hist: History, rng, tries: int = 30) -> list[Supply]:
    """Idea 3: the gate model, with every wait drawn day by day from daily chances
    learned from all POs (open ones included)."""
    out = _waiting_qc(state, hist, rng)
    T = state.as_of
    for r in _open_lines(state).itertuples():
        created = r.created_at.normalize()
        age = (T - created).days
        when = NOT_THIS_MONTH
        if r.approved:
            approved = r.approved_at.normalize()
        else:
            w = hist.s_approval.draw(rng, r.vendor_id, r.lane, at_least=age)
            approved = created + pd.Timedelta(days=w) if w is not None else None
        if approved is not None:
            for _ in range(tries):   # draws consistent with "not delivered before T"
                lead = hist.s_lead_fast.draw(rng, r.vendor_id, r.lane)
                gap = hist.s_gate.draw(rng, r.vendor_id, r.lane)
                if lead is None or gap is None:
                    break   # this draw never delivers within the horizon
                cand = max(created + pd.Timedelta(days=lead), approved + pd.Timedelta(days=gap))
                if cand >= T:
                    when = cand
                    break
            else:
                # every quick draw says "should have come already": the PO is stuck.
                # Use the daily chance for a PO this long after approval.
                since = (T - approved).days
                d = hist.s_after_approval.draw(rng, r.vendor_id, r.lane, at_least=max(since, 0))
                when = approved + pd.Timedelta(days=d) if d is not None else NOT_THIS_MONTH
        out.append(Supply(r.so_id, r.rm_code, max(when, T), float(r.qty - r.qty_received), r.po_line_id))
    return out


def draw_with_new_pos(state: State, hist: History, rng) -> list[Supply]:
    """Idea 4: H, plus parts that have no PO yet may get one raised and delivered."""
    out = draw_survival(state, hist, rng)
    T = state.as_of
    for r in hist.unraised.itertuples():
        age = (T - r.so_created).days
        d = hist.s_raise.draw(rng, r.vendor_id, r.lane, at_least=age)
        if d is None:
            continue
        created = max(r.so_created.normalize() + pd.Timedelta(days=d), T)
        w = hist.s_approval.draw(rng, r.vendor_id, r.lane)
        lead = hist.s_lead_fast.draw(rng, r.vendor_id, r.lane)
        gap = hist.s_gate.draw(rng, r.vendor_id, r.lane)
        if w is None or lead is None or gap is None:
            continue
        when = max(created + pd.Timedelta(days=lead), created + pd.Timedelta(days=w + gap))
        out.append(Supply(r.so_id, r.rm_code, when, float(r.need), f"new PO {r.so_id}/{r.rm_code}"))
    return out


DRAWS = {"L": draw_lead_times, "G": draw_with_gate, "H": draw_survival, "F": draw_with_new_pos}
