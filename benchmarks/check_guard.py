"""Compare interval recursion against exhaustive conditional endpoint enumeration."""
from fractions import Fraction as Q
from itertools import product
import json
import random
from xneed import envelope, guard
from .check import F, C, P, SEED, bit, stats
from xneed import threshold


def corners(delta, bounds):
    n = len(bounds)
    values = []
    intervals = [bounds[i] for i in range(n) for _ in range(2**i)]
    for corner in product(*intervals):
        v = 0
        for w, d in enumerate(delta):
            wt = 1
            for i in range(n):
                idx = (1 << i) - 1 + w % (1 << i)
                q = corner[idx]
                wt *= q if bit(w, i) == 1 else 100-q
            v += d*wt
        values.append(Q(v, 100**n))
    return min(values), max(values)


def audit(result, f, c, budget):
    if result["choice"] == "HOLD":
        return
    costs = []
    for w in range(len(f)):
        node, seen, cost = result["tree"], set(), 0
        while "test" in node:
            i = node["test"]
            a, b = node["pair"]
            assert i not in seen and (a ^ b) == 1 << i and f[a] != f[b]
            assert all(bit(w, j) == bit(a, j) == bit(b, j) for j in seen)
            seen.add(i)
            assert node["price"] == c[i]
            cost += c[i]
            node = node["plus" if bit(w, i) == 1 else "minus"]
        assert node["decision"] == 2*f[w]-1 and cost <= budget
        costs.append(cost)
    assert max(costs) == result["worst"]


def main():
    narrow = [(40, 60), (80, 95), (5, 20)]
    wide = [(40, 60), (10, 90), (10, 90)]
    guarded = guard(F, C, P, 6, narrow)
    cautious = guard(F, C, P, 6, wide)
    assert guarded["choice"] == "ADAPTIVE" and guarded["candidate_savings"] == ["2/5", "21/20"]
    assert cautious["choice"] == "FIXED" and cautious["candidate_savings"] == ["-3/2", "9/10"]
    assert guard(F, C, P, 5, narrow)["choice"] == "HOLD"
    route = [int(bit(w, 1 if bit(w, 0) == 1 else 2) == 1) for w in range(8)]
    only = guard(route, C, P, 4, narrow, [1, 2, 0])
    assert only["choice"] == "ADAPTIVE_ONLY"
    audit(only, route, C, 4)
    audit(guarded, F, C, 6)
    audit(cautious, F, C, 6)
    rng = random.Random(SEED)
    for _ in range(500):
        d = [rng.randint(-10, 10) for _ in range(8)]
        bounds = [sorted((rng.randint(0, q), rng.randint(q, 100))) for q in P]
        assert envelope(d, bounds) == corners(d, bounds)
        f = [rng.randrange(2) for _ in range(8)]
        res = guard(f, C, P, 6, bounds)
        audit(res, f, C, 6)
    bench = []
    for n in (3, 5, 7, 9):
        c, p, bounds = (C*3)[:n], (P*3)[:n], (narrow*3)[:n]
        def run():
            return guard(threshold(n, n//2+1), c, p, sum(c), bounds)
        out = run()
        audit(out, threshold(n, n//2+1), c, sum(c))
        bench.append(dict(n=n, choice=out["choice"], guard=stats(run, out)))
    print(json.dumps(dict(narrow=guarded, wide=cautious, budget_path=only,
                          interval_cases=500, trees=500, bench=bench), indent=2))


if __name__ == "__main__":
    main()
