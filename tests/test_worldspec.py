import json
import unittest
from pathlib import Path
from blendr_core.worldspec import plan
ROOT=Path(__file__).resolve().parents[1]
class WorldSpecTests(unittest.TestCase):
    def setUp(self):
        e=json.loads((ROOT/"examples/first-light.json").read_text())
        self.w,self.r,self.p=e["world"],e["registry"],e["policy"]
    def run_plan(self): return plan(self.w,self.r,self.p)
    def test_three_apps_deterministic(self):
        a=self.run_plan();self.assertEqual(a,self.run_plan());self.assertEqual(len(a["operations"]),3)
        self.assertEqual(a["resources"],{"cpuMillis":1750,"memoryMiB":1664})
        self.assertEqual(a["status"],"planned-not-executed")
    def test_dependency_order(self):
        self.w["components"][0]["dependsOn"]=["terminal"];self.assertEqual(self.run_plan()["operations"][-1]["id"],"browser")
    def test_cycle(self):
        self.w["components"][0]["dependsOn"]=["terminal"];self.w["components"][1]["dependsOn"]=["browser"]
        with self.assertRaisesRegex(ValueError,"cycle"):self.run_plan()
    def test_missing_dependency(self):
        self.w["components"][0]["dependsOn"]=["missing"]
        with self.assertRaisesRegex(ValueError,"missing dependency"):self.run_plan()
    def test_duplicate(self):
        self.w["components"][0]["id"]="terminal"
        with self.assertRaisesRegex(ValueError,"Duplicate"):self.run_plan()
    def test_unknown_capability(self):
        self.w["components"][0]["capability"]="unknown"
        with self.assertRaisesRegex(ValueError,"unknown capability"):self.run_plan()
    def test_permission_denied(self):
        self.w["components"][0]["permissions"]=["network.egress"]
        with self.assertRaisesRegex(ValueError,"permission denied"):self.run_plan()
    def test_permission_both(self):
        self.w["components"][0]["permissions"]=["network.egress"];self.p["allowedPermissions"]=["network.egress"]
        self.assertEqual(self.run_plan()["operations"][0]["permissions"],["network.egress"])
        self.r["web-browser"]["permissions"]=[]
        with self.assertRaisesRegex(ValueError,"permission denied"):self.run_plan()
    def test_budget(self):
        self.p["memoryMiB"]=100
        with self.assertRaisesRegex(ValueError,"budget"):self.run_plan()
    def test_no_raw_command(self):
        self.w["components"][0]["command"]="anything"
        with self.assertRaises(ValueError):self.run_plan()
    def test_incompatible_interface(self):
        self.w["components"][0]["interface"]="terminal"
        with self.assertRaisesRegex(ValueError,"incompatible interface"):self.run_plan()
    def test_persistence(self):
        self.r["web-browser"]["persistent"]=False
        with self.assertRaisesRegex(ValueError,"persistence unsupported"):self.run_plan()
    def test_identity(self):
        before=self.run_plan()["operations"][0]["volumeKey"];self.w["metadata"]["revision"]+=1
        self.assertEqual(before,self.run_plan()["operations"][0]["volumeKey"])
    def test_bool_not_integer(self):
        self.w["metadata"]["revision"]=True
        with self.assertRaises(ValueError):self.run_plan()
