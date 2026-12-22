import unittest

from examples.workloads import run_batch


class WorkloadTests(unittest.TestCase):
    def test_four_offline_agents(self):
        result = run_batch()
        self.assertEqual(result["jobs"], 8)
        self.assertEqual(result["replays"], 8)
        self.assertEqual(result["paid_calls"], 8)
        self.assertEqual(result["replay_calls"], 0)
        self.assertEqual(result["balance"]["spent"], 29)
        self.assertEqual(result["balance"]["reserved"], 0)
        rows = {row["input_ref"]: row for row in result["results"]}
        self.assertEqual(rows["station-1"]["spent"], 0)
        self.assertEqual(rows["station-2"]["spent"], 8)
        self.assertEqual(rows["query-2"]["history"][-1]["tool"], "specialist_search")
        self.assertEqual(rows["q-1"]["history"][-1]["evidence_ref"], "handbook-8")
        self.assertEqual(rows["q-2"]["history"][-1]["evidence_ref"], "handbook-9")
        self.assertEqual(rows["row-1"]["decision"], 1)
        self.assertEqual(rows["row-2"]["decision"], -1)
        self.assertEqual(rows["row-2"]["paid_calls"], 1)
