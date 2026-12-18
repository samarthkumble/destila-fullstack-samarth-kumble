"""Run the month many times with different random supply draws, to get an
expected number per plan line and a range for the month."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .asof import State
from .engine import Result, prepare, score
from .supply import DRAWS, learn

N_DRAWS = 200


@dataclass
class Forecast:
    result: Result               # explained run (A: the only run; L/G: the median draw)
    lines: pd.DataFrame          # per plan line, expected units built (mean over draws)
    month_draws: np.ndarray      # month score in each draw
    on_day_draws: np.ndarray
    parts: pd.DataFrame = None   # per (order, part): expected units it holds back
    events: list = None          # the supply draws, kept so a what-if can re-run one order
    line_draws: np.ndarray = None  # units built per plan line (rows) in each draw (columns)

    def summary(self) -> dict:
        s = dict(self.result.summary)
        p = lambda a, q: float(np.percentile(a, q))
        s.update(score=float(self.month_draws.mean()), score_low=p(self.month_draws, 10),
                 score_high=p(self.month_draws, 90), on_day_score=float(self.on_day_draws.mean()),
                 on_day_low=p(self.on_day_draws, 10), on_day_high=p(self.on_day_draws, 90),
                 forecast_units=float(self.lines.forecast_built.sum()))
        return s


def forecast(state: State, month: str, model: str = "A", n: int = N_DRAWS, seed: int = 0,
             until=None, bootstrap: bool = True, progress=None) -> Forecast:
    if model not in DRAWS:   # deterministic model: one run
        r = score(state, month, model, until=until)
        one = np.array([r.summary["score"]]), np.array([r.summary["on_day_score"]])
        return Forecast(r, r.lines, *one, _holdback([r]))
    rng = np.random.default_rng(seed)
    if bootstrap:   # each simulated month uses its own resampled history (see supply.learn)
        draws = []
        for i in range(n):
            draws.append(DRAWS[model](state, learn(state, rng), rng))
            if progress and i % 10 == 9:
                progress("Simulating 200 possible months", i + 1, n)
    else:
        hist = learn(state)
        draws = [DRAWS[model](state, hist, rng) for _ in range(n)]
    prep = prepare(state, month, until)
    runs = [score(state, month, model, events=ev, explain=False, until=until, prep=prep) for ev in draws]
    month_draws = np.array([r.summary["score"] for r in runs])
    on_day = np.array([r.summary["on_day_score"] for r in runs])
    lines = runs[0].lines.copy()
    for c in ["forecast_built", "forecast_on_day", "units_short", "value_at_risk"]:
        lines[c] = np.mean([r.lines[c].to_numpy(dtype=float) for r in runs], axis=0)
    parts = _holdback(runs)
    # explain with the median draw, so the blockers shown match a typical month
    mid = int(np.argsort(month_draws)[len(runs) // 2])
    explained = score(state, month, model, events=draws[mid], explain=True, until=until, prep=prep)
    line_draws = np.column_stack([r.lines.forecast_built.to_numpy(dtype=float) for r in runs])
    return Forecast(explained, lines, month_draws, on_day, parts, draws, line_draws)


def _holdback(runs) -> pd.DataFrame:
    """Expected planned units each (order, part) holds back, averaged over all draws.
    A line short of two parts counts against both: freeing one alone may not be enough."""
    acc = {}
    for r in runs:
        short = dict(zip(r.lines.plan_line_id, r.lines.units_short))
        so_of = dict(zip(r.lines.plan_line_id, r.lines.so_id))
        for pl, parts in r.limiting.items():
            u = short.get(pl, 0)
            if u <= 0:
                continue
            for rm, _ in parts:
                k = (so_of[pl], rm)
                acc[k] = acc.get(k, 0.0) + u / len(runs)
    df = pd.DataFrame([(so, rm, u) for (so, rm), u in acc.items()], columns=["so_id", "rm_code", "units_held"])
    return df.sort_values("units_held", ascending=False).reset_index(drop=True)
