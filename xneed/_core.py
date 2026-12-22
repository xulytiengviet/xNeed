"""Exact planning for small Boolean decisions, using bitsets of possible worlds."""
from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from typing import Any, NamedTuple

MAX_TESTS = 9
HOLD_REASON = "no_guaranteed_path_within_budget"
Record = dict[str, Any]


def _size(n: int) -> None:
    if type(n) is not int or not 1 <= n <= MAX_TESTS:
        raise ValueError(f"Use between 1 and {MAX_TESTS} tests")


def threshold(n: int, k: int) -> tuple[int, ...]:
    """Return a truth table that accepts at least k of n positive observations."""
    _size(n)
    if type(k) is not int or not 0 <= k <= n:
        raise ValueError("k must be an integer from 0 to n")
    return tuple(int(w.bit_count() >= k) for w in range(1 << n))


def _validate(values: Sequence[int], length: int, lo: int, hi: int, name: str) -> None:
    if len(values) != length or any(type(x) is not int or not lo <= x <= hi for x in values):
        raise ValueError(f"{name} needs {length} integers in [{lo}, {hi}]")


class _Score(NamedTuple):
    # Tuple comparison breaks ties by worst cost, then by test index.
    numerator: int
    worst: int
    test: int


class _Planner:
    """A single invocation owns its memo. A cached world set fixes spent cost."""

    def __init__(self, table: Sequence[int], prices: Sequence[int],
                 positive_pct: Sequence[int], budget: int, facts: Sequence[int] | None,
                 version: str, *, free_reads: bool = False) -> None:
        self.n = len(prices)
        _size(self.n)
        if type(budget) is not int or budget < 0:
            raise ValueError("Budget must be a nonnegative integer")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("Provide a nonempty policy version")
        if type(free_reads) is not bool:
            raise ValueError("free_reads must be boolean")
        minimum = 0 if free_reads else 1
        if any(type(c) is not int or c < minimum for c in prices):
            raise ValueError(f"Prices must be integers >= {minimum}")
        self.facts = (0,) * self.n if facts is None else tuple(facts)
        self.size = 1 << self.n
        _validate(self.facts, self.n, -1, 1, "facts")
        _validate(positive_pct, self.n, 1, 99, "positive_pct")
        _validate(table, self.size, 0, 1, "table")
        self.table, self.c, self.p = tuple(table), tuple(prices), tuple(positive_pct)
        self.version, self.budget = version, budget
        self.scale = [100**i for i in range(self.n + 1)]
        self.memo: dict[int, _Score | None] = {}
        self.options: list[_Score] = []

        # Bit w of a world set represents the complete assignment w.
        # Bit i of w represents the observed result of test i.
        full = (1 << self.size) - 1
        self.ones = sum(value << w for w, value in enumerate(self.table))
        self.worlds, self.pending = full, (1 << self.n) - 1
        self.zero: list[int] = []
        self.pivot: list[int] = []
        for i, value in enumerate(self.facts):
            stride = 1 << i
            low = full // ((1 << stride) + 1)
            self.zero.append(low)
            self.pivot.append(low & (self.ones ^ (self.ones >> stride)))
            if value:
                self.pending ^= stride
                self.worlds &= low if value < 0 else full ^ low

    def witness(self, worlds: int, i: int) -> list[int]:
        flips = worlds & self.pivot[i]
        if not flips:
            raise ValueError("This test cannot change the decision")
        w = (flips & -flips).bit_length() - 1
        return [w, w | (1 << i)]

    def decision(self, worlds: int) -> int:
        yes = worlds & self.ones
        return -1 if yes == 0 else 1 if yes == worlds else 0

    def solve(self) -> _Score | None:
        return self._visit(self.worlds, self.pending, self.budget)

    def _visit(self, worlds: int, pending: int, budget: int) -> _Score | None:
        if worlds in self.memo:
            return self.memo[worlds]
        if self.decision(worlds):
            return _Score(0, 0, -1)
        k = pending.bit_count()
        relevant = []
        mandatory = 0
        for i in range(self.n):
            if not pending & (1 << i):
                continue
            flips = worlds & self.pivot[i]
            if flips:
                relevant.append(i)
                if flips.bit_count() == 1 << (k - 1):
                    mandatory += self.c[i]
        if mandatory > budget:
            self.memo[worlds] = None
            return None

        best = None
        for i in relevant:
            left = budget - self.c[i]
            if left < 0:
                continue
            low = worlds & self.zero[i]
            rest = pending ^ (1 << i)
            neg = self._visit(low, rest, left)
            if neg is None:
                continue
            pos = self._visit(worlds ^ low, rest, left)
            if pos is None:
                continue
            # Scale by 100**k to compare exact expectations with integers.
            score = (self.c[i] * self.scale[k] + (100 - self.p[i]) * neg.numerator
                     + self.p[i] * pos.numerator)
            row = _Score(score, self.c[i] + max(neg.worst, pos.worst), i)
            if worlds == self.worlds:
                self.options.append(row)
            if best is None or row < best:
                best = row
        self.memo[worlds] = best
        return best

    def packet(self) -> Record:
        base = dict(version=self.version, facts=list(self.facts), remaining=self.budget)
        decision = self.decision(self.worlds)
        if decision:
            return dict(base, status="DONE", decision=decision, expected="0", worst=0)
        best = self.solve()
        if best is None:
            return dict(base, status="HOLD", reason=HOLD_REASON)
        k = self.pending.bit_count()

        def describe(row: _Score) -> Record:
            return dict(test=row.test, worst=row.worst,
                        expected=str(Fraction(row.numerator, self.scale[k])))

        pair = self.witness(self.worlds, best.test)
        flips = self.worlds & self.pivot[best.test]
        return dict(base, **describe(best), status="ASK", price=self.c[best.test],
                    pair=pair, outcomes=[self.table[w] for w in pair],
                    relevance="always" if flips.bit_count() == 1 << (k - 1) else "sometimes",
                    alternatives=[describe(row) for row in sorted(self.options)[1:]])


def plan(table: Sequence[int], prices: Sequence[int], positive_pct: Sequence[int],
         remaining: int, facts: Sequence[int] | None = None, version: str = "v1") -> Record:
    """Recommend one read, report a decision or hold before spending.

    The budget is what remains after known facts. Each read must return a
    stable binary result. A recommendation does not grant execution rights.
    """
    return _Planner(table, prices, positive_pct, remaining, facts, version).packet()
