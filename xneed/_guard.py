"""Compare two complete policies on the same set of uncertain outcomes."""
from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from ._core import HOLD_REASON, Record, _Planner, _size

Bounds = Sequence[Sequence[int]]


def _intervals(bounds: Bounds, n: int) -> tuple[tuple[int, int], ...]:
    if len(bounds) != n:
        raise ValueError("One interval per test is required")
    result = []
    for pair in bounds:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("Each interval requires two endpoints")
        lo, hi = pair
        if type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi <= 100:
            raise ValueError("Intervals must be ordered integer percentages")
        result.append((lo, hi))
    return tuple(result)


def envelope(deltas: Sequence[int], bounds: Bounds) -> tuple[Fraction, Fraction]:
    """Exact extrema of expected cost differences over conditional intervals.

    For every prefix of bits 0..i-1, P(bit i = 1 | prefix) may vary separately
    within bounds[i]. These are stronger assumptions than marginal bounds.
    """
    n = len(bounds)
    _size(n)
    intervals = _intervals(bounds, n)
    if len(deltas) != 1 << n or any(type(x) is not int for x in deltas):
        raise ValueError("Supply one integer difference per world")

    def fold(i: int, w: int) -> tuple[int, int]:
        if i == n:
            return deltas[w], deltas[w]
        left = fold(i + 1, w)
        right = fold(i + 1, w | (1 << i))
        return (
            min((100 - q) * left[0] + q * right[0] for q in intervals[i]),
            max((100 - q) * left[1] + q * right[1] for q in intervals[i]),
        )

    lo, hi = fold(0, 0)
    return Fraction(lo, 100**n), Fraction(hi, 100**n)


def _compile(solver: _Planner, order: tuple[int, ...] | None) -> tuple[Record, list[int]]:
    """Compile either the solved policy or an early-stopping priority order."""
    costs = [0] * solver.size

    def branch(worlds: int, pending: int, spent: int) -> Record:
        decision = solver.decision(worlds)
        if decision:
            while worlds:
                bit = worlds & -worlds
                costs[bit.bit_length() - 1] = spent
                worlds ^= bit
            return {"decision": decision}
        if order is None:
            row = solver.memo[worlds]
            if row is None:
                raise RuntimeError("Unreachable branch in a solved tree")
            i = row.test
        else:
            i = next(j for j in order if pending & (1 << j) and worlds & solver.pivot[j])
        low = worlds & solver.zero[i]
        rest = pending ^ (1 << i)
        new_cost = spent + solver.c[i]
        return dict(test=i, price=solver.c[i], pair=solver.witness(worlds, i),
                    minus=branch(low, rest, new_cost),
                    plus=branch(worlds ^ low, rest, new_cost))

    return branch(solver.worlds, solver.pending, 0), costs


def guard(table: Sequence[int], prices: Sequence[int], positive_pct: Sequence[int],
          budget: int, bounds: Bounds, order: Sequence[int] | None = None,
          version: str = "v1", *, free_reads: bool = False) -> Record:
    """Select a tree at the start. Follow that tree for the whole task.

    Compare to the caller's fixed priority list, skipping irrelevant tests.
    Switch only if the full interval favors adaptation or the fallback exceeds
    the hard budget. HOLD if no guaranteed solution exists.
    """
    solver = _Planner(table, prices, positive_pct, budget, None, version, free_reads=free_reads)
    indices = tuple(range(solver.n))
    priority = indices if order is None else tuple(order)
    if any(type(i) is not int for i in priority) or sorted(priority) != list(indices):
        raise ValueError("Fixed order must be a permutation of the test indices")
    intervals = _intervals(bounds, solver.n)
    if any(not lo <= p <= hi for p, (lo, hi) in zip(solver.p, intervals)):
        raise ValueError("Each interval must contain its nominal probability")
    base = dict(version=version, budget=budget, order=list(priority))
    if solver.solve() is None:
        return dict(base, choice="HOLD", reason=HOLD_REASON)
    adaptive, ac = _compile(solver, None)
    fixed, fc = _compile(solver, priority)
    if max(fc) > budget:
        return dict(base, choice="ADAPTIVE_ONLY", tree=adaptive, worst=max(ac))
    lo, hi = envelope([a - b for a, b in zip(fc, ac)], intervals)
    switch = lo > 0
    return dict(base, choice="ADAPTIVE" if switch else "FIXED",
                candidate_savings=[str(lo), str(hi)], worst=max(ac if switch else fc),
                tree=adaptive if switch else fixed)
