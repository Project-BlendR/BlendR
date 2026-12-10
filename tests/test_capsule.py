import json
from pathlib import Path
import unittest
from blendr_core.capsule import compile_demo, flags
ROOT=Path(__file__).resolve().parents[1]
class CapsuleTests(unittest.TestCase):
    def setUp(self): self.world=json.loads((ROOT/"examples/headless-demo.json").read_text())
    def test_roles(self):
        p=compile_demo(self.world)
        self.assertEqual([o["id"] for o in p["operations"]],["terminal","python","web"])
    def test_denies_network(self):
        self.world["components"][0]["permissions"]=["network.egress"]
        with self.assertRaises(ValueError): compile_demo(self.world)
    def test_denies_extra_role(self):
        self.world["components"][0]["id"]="other"
        with self.assertRaises(ValueError): compile_demo(self.world)
    def test_fixed_mount_and_limits(self):
        o=compile_demo(self.world)["operations"][0]
        args=flags(o,"blendr-123-terminal")
        self.assertIn("type=volume,source=blendr-123-terminal,target=/tmp",args)
        self.assertIn("none",args); self.assertIn("--read-only",args)
        self.assertNotIn("--privileged",args)
        with self.assertRaises(ValueError): flags(o,"../../host")
