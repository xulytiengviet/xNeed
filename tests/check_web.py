"""Run with python -m tests.check_web. Requires Node.js and the Python package."""
from fractions import Fraction
from itertools import permutations
import json
from pathlib import Path
from random import Random
import subprocess

from xneed import guard, plan

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    rng = Random(402)
    cases = [([1, 2, 3], [50, 90, 10], budget, wide)
             for budget in (5, 6) for wide in (False, True)]
    for _ in range(500):
        prices = [rng.randint(1, 8) for i in range(3)]
        pct = [rng.randrange(10, 91, 5) for i in range(3)]
        budget = rng.choice([sum(prices), rng.randint(0, 24)])
        cases.append((prices, pct, budget, rng.choice([False, True])))
    output = subprocess.check_output(["node", "tests/browser_cases.cjs"], cwd=ROOT,
                                     input=json.dumps(cases).encode(), timeout=30)
    results = json.loads(output)
    assert len(results) == len(cases)
    for (c, p, b, wide), row in zip(cases, results):
        req = row["request"]
        assert req["prices"] == c and req["positive_pct"] == p and req["budget"] == b
        assert req["table"] == [0, 0, 0, 1, 0, 1, 1, 1]
        assert req["bounds"] == [[10, 90] if wide and i else [max(5, q-10), min(95, q+10)]
                                  for i, q in enumerate(p)]
        policy = guard(**req)
        assert row["choice"] == policy["choice"]
        nominal = plan(req["table"], c, p, sum(c))
        assert row["score"] == 10000 * Fraction(nominal["expected"])
        assert row["best"] == min(10000 * (c[i] + c[j]) +
                                  c[k] * (p[i]*(100-p[j]) + (100-p[i])*p[j])
                                  for i, j, k in permutations(range(3)))
        if policy["choice"] != "HOLD":
            assert [Fraction(str(row[k])) for k in ("low", "high")] == [
                Fraction(x) for x in policy["candidate_savings"]]
        assert len(row["paths"]) == 8
        for w, (path, verdict) in enumerate(row["paths"]):
            if policy["choice"] == "HOLD":
                assert not path and verdict is None
                continue
            node = policy["tree"]
            for i in path:
                assert i == node["test"]
                node = node["plus" if w & (1 << i) else "minus"]
            assert verdict == node["decision"]
    print(f"PASS: {len(cases)} configurations, {len(cases) * 8} full outcomes")


if __name__ == "__main__":
    main()
