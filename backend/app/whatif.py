"""Re-run one order with changed supply, keeping every other order as saved.

Orders never share parts in the simulation (stock is held per order), so the month
is exactly the sum of its orders. A change to one order only needs that order
re-simulated: about 2 seconds instead of a minute.
"""
from __future__ import annotations

import dataclasses

import numpy as np

from .asof import State
from .engine import Supply, month_built, prepare, simulate


def order_state(state: State, so: str) -> State:
    return dataclasses.replace(
        state, plan=state.plan[state.plan.so_id == so], builds=state.builds[state.builds.so_id == so],
        po=state.po[state.po.so_id == so], receipts=state.receipts[state.receipts.so_id == so],
        so_lines=state.so_lines[state.so_lines.so_id == so])


_preps: dict = {}


def run_order(state: State, month: str, so: str, events_per_draw: list[list[Supply]]) -> np.ndarray:
    """Units built per plan line of this order (rows, in plan order) for each draw (columns)."""
    key = (id(state), month, so)
    if key not in _preps:
        _preps[key] = prepare(order_state(state, so), month)
    prep = _preps[key]
    cols = [month_built(prep, simulate(prep, [e for e in ev if e.so_id == so])[0]) for ev in events_per_draw]
    return np.column_stack(cols) if cols and len(cols[0]) else np.zeros((0, len(cols)))
