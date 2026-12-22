import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from xneed.ledger import Conflict, Ledger
from xneed.protocol import observation, profile


class LedgerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "reads.sqlite"
        self.req = profile("paid-api", scope="s", request_id="r", input_ref="i")
        self.miss = lambda read: read.result(-1, "miss")
        self.hit = lambda read: read.result(1, "evidence-1")

    def ledger(self, limit=8):
        return Ledger(self.path, scope="s", unit="credit", limit=limit)

    def test_release_and_early_stop(self):
        with self.ledger() as ledger:
            receipt = ledger.run(self.req, {"fresh_cache": self.hit})
            self.assertEqual(receipt["status"], "DONE")
            self.assertEqual(receipt["packet"]["spent"], 0)
            self.assertEqual(ledger.balance()["available"], 8)
            self.assertTrue(ledger.run(self.req, {})["replay"])
            other = dict(self.req, request_id="new")
            receipt = ledger.run(other, {"fresh_cache": self.miss, "paid_lookup": self.hit})
            self.assertEqual(receipt["packet"]["spent"], 8)
            self.assertEqual(ledger.balance()["available"], 0)

    def test_ambiguous_call_never_auto_retries(self):
        def timeout(read):
            raise TimeoutError("private-provider-data")

        with self.ledger() as ledger:
            receipt = ledger.run(self.req, {"fresh_cache": self.miss, "paid_lookup": timeout})
            self.assertEqual(receipt["reason"], "awaiting_reconciliation")
            self.assertNotIn("private-provider-data", json.dumps(receipt))
            self.assertEqual(ledger.balance()["reserved"], 8)
        with self.ledger() as reopened:
            self.assertEqual(reopened.run(self.req, {})["reason"], "awaiting_reconciliation")
            with self.assertRaises(Conflict):
                reopened.reconcile(self.req, observation("fresh_cache", 1, "late"))
            packet = reopened.reconcile(self.req, observation("paid_lookup", -1, "late"))
            self.assertEqual(packet["decision"], -1)
            with self.assertRaises(Conflict):
                reopened.reconcile(self.req, observation("paid_lookup", 1, "twice"))
            self.assertTrue(reopened.run(self.req, {})["replay"])
            self.assertEqual(reopened.balance()["spent"], 8)
            self.assertEqual(reopened.balance()["reserved"], 0)

    def test_two_workers_one_reservation(self):
        sending, release = Event(), Event()
        calls = []

        def slow(read):
            calls.append(read.tool)
            sending.set()
            if not release.wait(10):
                raise TimeoutError()
            return self.hit(read)

        def worker():
            with self.ledger() as db:
                return db.run(self.req, {"fresh_cache": self.miss, "paid_lookup": slow})

        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(worker)
            try:
                self.assertTrue(sending.wait(10))
                with self.ledger() as second:
                    self.assertEqual(second.balance()["reserved"], 8)
                    duplicate = second.run(self.req, {"paid_lookup": slow})
                    self.assertEqual(duplicate["reason"], "awaiting_reconciliation")
                    other = dict(self.req, request_id="r2")
                    self.assertEqual(second.run(other, {"fresh_cache": self.hit})["reason"],
                                     "scope_budget")
            finally:
                release.set()
            self.assertEqual(result.result()["status"], "DONE")
        self.assertEqual(calls, ["paid_lookup"])
        with self.ledger() as ledger:
            self.assertTrue(ledger.run(self.req, {})["replay"])
            self.assertEqual(ledger.balance()["spent"], 8)

    def test_fail_closed_and_resume(self):
        with self.ledger() as ledger:
            self.assertEqual(ledger.run(self.req, {})["reason"], "unregistered_tool")
            self.assertEqual(ledger.balance()["reserved"], 0)
            outcome = ledger.run(self.req, {"fresh_cache": lambda r: {"value": 0}})
            self.assertEqual(outcome["reason"], "awaiting_reconciliation")
            ledger.reconcile(self.req, observation("fresh_cache", -1, "verified-miss"))
            self.assertEqual(ledger.run(self.req, {})["reason"], "unregistered_tool")
            completed = ledger.run(self.req, {"paid_lookup": self.hit})
            self.assertEqual(completed["status"], "DONE")
            self.assertEqual(len(completed["history"]), 2)

    def test_wrong_policy_and_identity(self):
        with self.ledger() as ledger:
            held = ledger.run(dict(self.req, budget=7), {"fresh_cache": self.hit})
            self.assertEqual(held["status"], "HOLD")
            self.assertEqual(ledger.balance()["reserved"], 0)
            ledger.run(self.req, {"fresh_cache": self.hit})
            for changed in (dict(input_ref="other"), dict(revision="new"),
                            dict(scope="other"), dict(unit="other"), dict(budget=10)):
                with self.assertRaises(Conflict):
                    ledger.run(dict(self.req, **changed), {})
        with self.assertRaises(Conflict):
            self.ledger(500)

    def test_zero_price_read_with_no_available_credit(self):
        with self.ledger(limit=0) as ledger:
            for tool in self.req["tools"]:
                tool["price"] = 0
            self.req.update(budget=0)
            receipt = ledger.run(self.req, {"fresh_cache": self.miss, "paid_lookup": self.hit})
            self.assertEqual(receipt["status"], "DONE")
            self.assertEqual(ledger.balance()["spent"], 0)
