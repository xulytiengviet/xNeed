import json
import unittest
from pathlib import Path

from xneed.protocol import (PROFILES, decide, handle, observation, profile,
                            read_json, verify_decision)


def job(name="paid-api", **kwargs):
    return profile(name, scope="demo", request_id="job-1", input_ref="item-1", **kwargs)


class ProtocolTests(unittest.TestCase):
    def test_every_profile_world(self):
        for name in PROFILES:
            msg = json.loads(Path(f"examples/protocol/{name}.json").read_text())
            req = job(name)
            self.assertEqual(msg, {"request": req, "history": []})
            ids = [t["id"] for t in req["tools"]]
            for world, bit in enumerate(req["table"]):
                history = []
                prior = req["budget"]
                while True:
                    packet = decide(req, history)
                    self.assertTrue(verify_decision(packet, req, history))
                    self.assertLessEqual(packet["worst"], prior)
                    if packet["status"] == "DONE":
                        self.assertEqual(packet["decision"], 2 * bit - 1)
                        self.assertLessEqual(packet["spent"], req["budget"])
                        break
                    self.assertEqual(packet["status"], "ASK")
                    tool = packet["tool"]
                    index = ids.index(tool)
                    a, b = packet["pair"]
                    self.assertEqual(a ^ b, 1 << index)
                    self.assertNotEqual(req["table"][a], req["table"][b])
                    for old in history:
                        k = ids.index(old["tool"])
                        self.assertEqual(bool(a & (1 << k)), old["value"] == 1)
                    prior = packet["worst"] - packet["price"]
                    history.append(observation(tool, 1 if (world >> index) & 1 else -1, "ref"))

    def test_free_reads_and_custom_table(self):
        req = job()
        self.assertEqual(decide(req)["price"], 0)
        self.assertEqual(decide(job(budget=7))["status"], "HOLD")
        for tool in req["tools"]:
            tool["price"] = 0
        req.update(profile="custom", table=[1, 0, 0, 1], budget=0)
        self.assertEqual(decide(req)["worst"], 0)
        self.assertEqual(decide(dict(req, table=[1]*4))["decision"], 1)

    def test_selected_tree_is_stable(self):
        req = job("search")
        self.assertEqual(decide(req)["strategy"], "ADAPTIVE")
        history = [observation("local_index", -1, "miss")]
        packet = decide(req, history)
        self.assertEqual(packet["tool"], "specialist_search")
        packet["pair"].clear()
        self.assertFalse(verify_decision(packet, req, history))
        self.assertFalse(verify_decision(dict(decide(req), price=False), req, []))

    def test_fail_on_untrusted_input(self):
        for source in (b'{"x":1,"x":2}', b'{"nested":{"v":0,"v":1}}',
                       b'{"v":NaN}', b'[]', b' '*65537):
            with self.assertRaises(ValueError):
                read_json(source)
        for change in (dict(profile="other"), dict(budget=True), dict(unit="wrong unit"),
                       dict(protocol="xneed/1"), dict(data="raw"), dict(table=[0, 0, 0, 0])):
            with self.assertRaises(ValueError):
                decide(dict(job(), **change))
        for change in (dict(id="paid_lookup"), dict(price=-1), dict(pass_pct=False),
                       dict(bounds=[80, 90]), dict(secret="key")):
            req = job()
            req["tools"][0].update(change)
            with self.assertRaises(ValueError):
                decide(req)
        hit = observation("fresh_cache", 1, "ref")
        for bad in (None, [hit, hit], [dict(hit, value=0)], [dict(hit, value=True)],
                    [dict(hit, tool="paid_lookup")], [dict(hit, text="content")]):
            with self.assertRaises(ValueError):
                handle(dict(request=job(), history=bad))
