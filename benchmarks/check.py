"""Offline checks and reproducible experiment. Run without -O."""
import gc
import itertools as it
import json
import platform
import random
import statistics
import time
import tracemalloc
from fractions import Fraction as Q
from functools import lru_cache
from math import prod
from xneed import plan, verify, threshold

C, P = (1, 2, 3), (50, 90, 10)
F = (0, 0, 0, 1, 0, 1, 1, 1)
SEED = 402
if not __debug__:
    raise RuntimeError("Run Python without -O")


def worlds(state):
    return [w for w in range(2 ** len(state)) if all(
        v == 0 or bool(w & 2**i) == (v == 1) for i, v in enumerate(state))]


def bit(w, i):
    return 1 if w & 2**i else -1


def weight(w, p):
    return prod(q if bit(w, i) == 1 else 100-q for i, q in enumerate(p))


def brute(f, c, p, s):
    """Independent enumeration of all reduced decision trees, no pivot test or DP.
    Each tree returns (weighted cost summed over its worlds, max cost, root)."""
    def trees(ws, left):
        if len({f[w] for w in ws}) == 1:
            return [(0, 0, -1)]
        out = []
        for i in left:
            two = [trees([w for w in ws if bit(w, i) == v], left - {i}) for v in (-1, 1)]
            base = c[i] * sum(weight(w, p) for w in ws)
            for a, b in it.product(*two):
                out.append((base + a[0] + b[0], c[i] + max(a[1], b[1]), i))
        return out
    ws = worlds(s)
    return trees(ws, {i for i, v in enumerate(s) if v == 0}), sum(weight(w, p) for w in ws)


def check_one(f, c, p, s, budgets):
    trees, den = brute(f, c, p, s)
    for budget in budgets:
        optimum = min((r for r in trees if r[1] <= budget), default=None)
        got = plan(f, c, p, budget, s)
        context = f, c, p, budget, s, optimum, got
        if optimum is None:
            assert got["status"] == "HOLD", context
            continue
        score, worst, i = optimum
        assert Q(got["expected"]) == Q(score, den) and got["worst"] == worst, context
        if i == -1:
            assert got["status"] == "DONE", context
            assert all(got["decision"] == 2*f[w]-1 for w in worlds(s)), context
            continue
        assert got["status"] == "ASK" and got["test"] == i and got["price"] == c[i], context
        a, b = got["pair"]
        ws = worlds(s)
        assert a in ws and b in ws and a ^ b == 2**i and f[a] != f[b], context
        assert got["outcomes"] == [f[a], f[b]], context
        assert (got["relevance"] == "always") == all(f[w] != f[w ^ 2**i] for w in ws)
        for option in got["alternatives"]:
            best = min(r for r in trees if r[2] == option["test"] and r[1] <= budget)
            assert (Q(option["expected"]), option["worst"]) == (Q(best[0], den), best[1])
    return len(budgets)


def experiment(actual, order=None):
    expected = calls = 0
    traces = []
    for w in range(8):
        s = [0]*3
        spent, path = 0, ""
        while True:
            if order is None:
                rec = plan(F, C, P, 6-spent, s)
                if rec["status"] == "DONE":
                    assert rec["decision"] == 2*F[w]-1
                    break
                i = rec["test"]
            else:
                if max(s.count(-1), s.count(1)) >= 2:
                    break
                i = order[len(path)]
            assert s[i] == 0
            s[i] = bit(w, i)
            path += "ABC"[i]
            spent += C[i]
        assert spent <= 6 and int(s.count(1) >= 2) == F[w]
        prob = Q(weight(w, actual), 100**3)
        expected += spent * prob
        calls += len(path) * prob
        traces.append(dict(ABC=[bit(w, i) for i in range(3)], p=str(prob),
                           order=path, cost=spent, decision=2*F[w]-1))
    return dict(cost=str(expected), calls=str(calls), traces=traces)


def sbb(c, p, k):
    """Salloum-Breuer-Ben-Dov two-list rule, independent k-of-n comparator.
    Specialized solver, all tests affordable. Include list preparation."""
    n = len(c)
    y = sorted(range(n), key=lambda i: Q(c[i], p[i]))
    z = sorted(range(n), key=lambda i: Q(c[i], 100-p[i]))

    @lru_cache(None)
    def solve(left, need):
        m = left.bit_count()
        if need == 0 or m < need:
            return 0
        first = [i for i in y if left & 2**i][:need]
        second = [i for i in z if left & 2**i][:m-need+1]
        i = next(x for x in first if x in second)
        rem = left ^ (2**i)
        return (c[i]*100**m + p[i]*solve(rem, need-1) + (100-p[i])*solve(rem, need))
    val = solve((1 << n)-1, k)
    solve.cache_clear()
    del solve
    return str(Q(val, 100**n))


def stats(fn, expected):
    assert fn() == expected
    samples = []
    for _ in range(7):
        gc.collect()
        start = time.perf_counter_ns()
        value = fn()
        samples.append(time.perf_counter_ns()-start)
        assert value == expected
    gc.collect()
    tracemalloc.start()
    result = fn()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert result == expected
    return dict(median_ms=round(statistics.median(samples)/1e6, 5), peak_bytes=peak,
                runs_ns=samples)


def main():
    cases = 0
    for f in it.product([0, 1], repeat=8):
        for s in it.product([-1, 0, 1], repeat=3):
            cases += check_one(f, C, P, s, range(7))
    rng = random.Random(SEED)
    random_cases = 0
    for n in (1, 2, 3, 4):
        for _ in range(100):
            c = [rng.randint(1, 6) for i in range(n)]
            p = [rng.randint(1, 99) for i in range(n)]
            f = [rng.randint(0, 1) for i in range(2**n)]
            s = [rng.choice([0, 0, -1, 1]) for i in range(n)]
            random_cases += check_one(f, c, p, s, [rng.randint(0, sum(c)), sum(c)])
    args = F, C, P, 6
    good = plan(*args)
    assert verify(good, *args)
    for key, val in (("test", 1), ("version", "old"), ("pair", [1, 2]), ("price", 0),
                     ("expected", "0"), ("facts", [1, 0, 0]), ("remaining", 99)):
        assert not verify(dict(good, **{key: val}), *args)
    assert not verify(good, F, C, P, 5)
    # A selects B or C. Even with only 4 points this is feasible.
    route = [int(bit(w, 1 if bit(w, 0) == 1 else 2) == 1) for w in range(8)]
    assert plan(route, C, P, 4)["worst"] == 4
    assert plan(route, C, P, 3)["status"] == "HOLD"
    fixed = {"".join("ABC"[i] for i in r): experiment(P, r)["cost"]
             for r in it.permutations(range(3))}
    demo = experiment(P)
    wrong = experiment((50, 10, 90))
    assert Q(demo["cost"]) == Q(15, 4) and min(map(Q, fixed.values())) == Q(9, 2)
    assert Q(wrong["cost"]) == Q(23, 4)
    report = dict(python=platform.python_version(), machine=platform.machine(),
                  system=platform.system(), seed=SEED, exhaustive_cases=cases,
                  extra_cases=random_cases, fixed_costs=fixed, xneed=demo,
                  best_fixed=experiment(P, (0, 1, 2)), shifted_priors=wrong,
                  fixed_under_shift=experiment((50, 10, 90), (0, 1, 2)), bench=[])
    for n in (3, 5, 7, 9):
        c, p = (C*3)[:n], (P*3)[:n]
        k = n//2+1
        target = sbb(c, p, k)
        report["bench"].append(dict(
            n=n, expected=target, sbb=stats(lambda: sbb(c, p, k), target),
            xneed=stats(lambda: plan(threshold(n, k), c, p, sum(c))["expected"], target)))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
