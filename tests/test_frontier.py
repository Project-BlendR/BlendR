import copy
import json
from pathlib import Path
import unittest
from blendr_core.frontier import plan

ROOT = Path(__file__).resolve().parents[1]

class FrontierTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads((ROOT / "docs/capability-graph.json").read_text())
        self.tasks = json.loads((ROOT / "registry/tasks.json").read_text())
        # Historical baseline fixture; current production snapshot may advance.
        baseline = {"ci":"unverified","spec":"unverified","signal":"implemented","xr":"unverified","leases":"planned","capsule":"planned","continuity":"planned","mvr":"planned","immersive":"planned","interface-test":"unverified"}
        for n in self.graph["nodes"]:
            if n["id"] in baseline:
                n["status"] = baseline[n["id"]]
    def test_baseline(self):
        result = plan(self.graph, self.tasks)
        self.assertEqual(result["frontier"][0]["target"], "ci")
        self.assertEqual(len(result["frontier"]), 5)
        self.assertEqual(len(result["blocked"]), 5)
        self.assertEqual(result["unmapped_unresolved"], [])
    def test_no_dispatch(self):
        result = plan(self.graph, self.tasks)
        for group in ("frontier", "blocked", "completed"):
            self.assertTrue(all(not r["dispatch_authorized"] for r in result[group]))
    def test_determinism(self):
        expected = plan(self.graph, self.tasks)
        self.graph["nodes"].reverse()
        self.tasks["tasks"].reverse()
        self.assertEqual(plan(self.graph, self.tasks), expected)
    def test_reject_spending(self):
        self.tasks["tasks"][0]["limits"]["max_expenditure_eur"] = 1
        with self.assertRaises(ValueError):
            plan(self.graph, self.tasks)
    def test_reject_escalation(self):
        self.tasks["tasks"][0]["limits"]["privilege_escalation"] = True
        with self.assertRaises(ValueError):
            plan(self.graph, self.tasks)
    def test_duplicate_target(self):
        task = copy.deepcopy(self.tasks["tasks"][0])
        task["id"] = "another-task"
        self.tasks["tasks"].append(task)
        with self.assertRaises(ValueError):
            plan(self.graph, self.tasks)
    def test_unknown_target(self):
        self.tasks["tasks"][0]["resolves"] = "not-a-node"
        with self.assertRaises(ValueError):
            plan(self.graph, self.tasks)
    def test_counterfactual_unlock(self):
        for node in self.graph["nodes"]:
            if node["id"] in {"ci", "spec"}:
                node["status"] = "validated"
                node["evidence"] = ["synthetic-test-fixture"]
        result = plan(self.graph, self.tasks)
        self.assertIn("capsule", [r["target"] for r in result["frontier"]])
        self.assertNotIn("capsule", [r["target"] for r in result["blocked"]])
    def test_no_mutation(self):
        before = copy.deepcopy((self.graph, self.tasks))
        plan(self.graph, self.tasks)
        self.assertEqual((self.graph, self.tasks), before)

if __name__ == "__main__":
    unittest.main()
