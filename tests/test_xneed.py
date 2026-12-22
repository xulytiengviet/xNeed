"""End-to-end tests of the public API and CLI. No network or external packages."""
import copy
import json
import subprocess
import sys
import unittest
from fractions import Fraction
from itertools import product
from pathlib import Path

from xneed import envelope, guard, plan, threshold, verify, verify_guard

ROOT = Path(__file__).resolve().parents[1]
F = threshold(3, 2)
C, P = (1, 2, 3), (50, 90, 10)
NARROW = ((40, 60), (80, 95), (5, 20))
WIDE = ((40, 60), (10, 90), (10, 90))


class PlanningTests(unittest.TestCase):
    def test_first_choice_and_branches(self):
        row = plan(F, C, P, 6)
        self.assertEqual((row["test"], row["expected"], row["worst"]), (0, "15/4", 6))
        self.assertEqual(plan(F, C, P, 5, [1, 0, 0])["test"], 1)
        after_fail = plan(F, C, P, 5, [-1, 0, 0])
        self.assertEqual(after_fail["test"], 2)
        self.assertEqual(after_fail["pair"], [2, 6])
        self.assertEqual(after_fail["expected"], "16/5")
        self.assertEqual(after_fail["alternatives"][0]["expected"], "47/10")

    def test_stop_and_hold(self):
        self.assertEqual(plan(F, C, P, 5)["status"], "HOLD")
        self.assertEqual(plan(F, C, P, 0, [1, 1, 0])["decision"], 1)
        self.assertEqual(plan(F, C, P, 0, [-1, -1, 0])["decision"], -1)
        self.assertEqual(plan(F, C, P, 3, [1, -1, 0])["relevance"], "always")
        self.assertEqual(plan([0, 0], [1], [50], 0)["status"], "DONE")

    def test_nonmonotone_rule_and_irrelevant_source(self):
        parity = [0, 1, 1, 0] * 2
        row = plan(parity, [2, 1, 7], [20, 80, 50], 3)
        self.assertEqual(row["relevance"], "always")
        self.assertEqual(row["expected"], "3")
        self.assertEqual(row["test"], 0)
        self.assertEqual([r["test"] for r in row["alternatives"]], [1])
        self.assertEqual(plan(parity, [2, 1, 7], [20, 80, 50], 2)["status"], "HOLD")

    def test_boundaries(self):
        self.assertEqual(threshold(1, 0), (1, 1))
        self.assertEqual(plan([1, 0], [2], [15], 2)["outcomes"], [1, 0])
        self.assertEqual(plan(threshold(9, 5), [1]*9, [50]*9, 9)["worst"], 9)
        for n, k in ((0, 0), (10, 1), (1, 2), (True, 1), (3, -1)):
            with self.assertRaises(ValueError):
                threshold(n, k)

    def test_no_cross_invocation_state(self):
        request = json.loads((ROOT / "examples/plan.json").read_text())
        previous = copy.deepcopy(request)
        value = plan(**request)
        self.assertTrue(verify(value, **request))
        value["facts"][0] = 1
        self.assertFalse(verify(value, **request))
        self.assertEqual(request, previous)
        self.assertEqual(plan(**request)["facts"], [-1, 0, 0])

    def test_invalid_inputs(self):
        for key, value in (("table", [0, 1]), ("prices", [1, 0, 3]),
                           ("positive_pct", [50, 100, 10]), ("remaining", True),
                           ("facts", [-1, None, 0]), ("facts", [1.0, 0, 0]), ("version", " ")):
            request = dict(table=F, prices=C, positive_pct=P, remaining=6)
            request[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(**request)


class GuardTests(unittest.TestCase):
    def test_bounds(self):
        a = guard(F, C, P, 6, NARROW)
        b = guard(F, C, P, 6, WIDE)
        self.assertEqual((a["choice"], a["candidate_savings"]), ("ADAPTIVE", ["2/5", "21/20"]))
        self.assertEqual((b["choice"], b["candidate_savings"]), ("FIXED", ["-3/2", "9/10"]))
        self.assertEqual(guard(F, C, P, 5, NARROW)["choice"], "HOLD")
        self.assertEqual(envelope([0, 3], [(0, 50)]), (0, Fraction(3, 2)))

    def test_hard_cap_only_adaptive(self):
        # If A passes use B, otherwise use C.
        route = [int(bool(w & (2 if w & 1 else 4))) for w in range(8)]
        policy = guard(route, C, P, 4, NARROW, [1, 2, 0])
        self.assertEqual((policy["choice"], policy["worst"]), ("ADAPTIVE_ONLY", 4))
        self.assertNotIn("candidate_savings", policy)

    def test_every_path(self):
        for bounds, w in product((NARROW, WIDE), range(8)):
            node = guard(F, C, P, 6, bounds)["tree"]
            seen = set()
            total = 0
            while "test" in node:
                i = node["test"]
                self.assertNotIn(i, seen)
                a, b = node["pair"]
                self.assertNotEqual(F[a], F[b])
                self.assertEqual(a ^ b, 1 << i)
                self.assertTrue(all((a ^ w) & (1 << j) == 0 for j in seen))
                seen.add(i)
                total += node["price"]
                node = node["plus" if w & (1 << i) else "minus"]
            self.assertLessEqual(total, 6)
            self.assertEqual(node["decision"], 2 * F[w] - 1)

    def test_full_policy_verification(self):
        args = F, C, P, 6, NARROW
        packet = guard(*args)
        self.assertTrue(verify_guard(json.loads(json.dumps(packet)), *args))
        packet["tree"]["minus"]["price"] = 0
        self.assertFalse(verify_guard(packet, *args))
        self.assertFalse(verify_guard({"price": float("nan")}, *args))

    def test_invalid_fallback_or_bounds(self):
        for order in ((0, 1, 1), (0, 2), (False, 1, 2)):
            with self.assertRaises(ValueError):
                guard(F, C, P, 6, NARROW, order)
        for bounds in ([(0, 100)], [(10, 1)]*3, [(0, 49)]*3, [(1, 101)]*3, [(1,)]*3):
            with self.assertRaises(ValueError):
                guard(F, C, P, 6, bounds)


class CommandTests(unittest.TestCase):
    def run_cli(self, *args, data=None):
        return subprocess.run([sys.executable, "-m", "xneed", *args], input=data,
                              capture_output=True, cwd=ROOT, timeout=10)

    def test_examples(self):
        for args, key, value in [(("demo",), "expected", "15/4"),
                                 (("plan", "examples/plan.json"), "test", 2),
                                 (("guard", "examples/guard.json"), "choice", "ADAPTIVE")]:
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[key], value)

    def test_stdin_and_failure(self):
        example = (ROOT / "examples/plan.json").read_bytes()
        self.assertEqual(self.run_cli("plan", data=example).returncode, 0)
        for data in (b"{}", b"null", b'{"budget":2,"budget":3}', b"x"*65537, b"\xff"):
            result = self.run_cli("plan", data=data)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"Traceback", result.stderr)
