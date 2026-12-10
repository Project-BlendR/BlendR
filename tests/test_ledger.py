import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from blendr_core.ledger import Ledger
ROOT=Path(__file__).resolve().parents[1]
class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"lease.sqlite"
        self.a=Ledger(self.path);self.b=Ledger(self.path)
        self.task=json.loads((ROOT/"registry/tasks.json").read_text())["tasks"][0]
        self.provider=json.loads((ROOT/"registry/providers.json").read_text())["providers"][0]
        self.now=datetime(2026,12,10,tzinfo=timezone.utc)
        self.pre={"ci-python":"validated"}
    def tearDown(self):
        self.a.close();self.b.close();self.tmp.cleanup()
    def claim(self,ledger=None,pre=None,now=None):
        return (ledger or self.a).claim(self.task,self.provider,"docker-preflight","rev1",pre or self.pre,now or self.now)
    def test_exclusive_cross_connection(self):
        self.claim()
        with self.assertRaisesRegex(ValueError,"active lease"):self.claim(self.b)
    def test_block_survives_restart(self):
        r=self.claim();self.a.release(r["id"],"blocked",self.now)
        with self.assertRaisesRegex(ValueError,"unchanged blocked"):self.claim(self.b)
    def test_material_change(self):
        r=self.claim();self.a.release(r["id"],"withdrawn",self.now)
        n=self.claim(self.b,{**self.pre,"docker-access":"observed"})
        self.assertNotEqual(n["fingerprint"],r["fingerprint"])
    def test_expiry_not_automatic_retry(self):
        r=self.claim()
        with self.assertRaises(ValueError):self.a.release(r["id"],"expired",self.now)
        later=self.now+timedelta(seconds=301)
        self.a.release(r["id"],"expired",later)
        with self.assertRaisesRegex(ValueError,"unchanged blocked"):self.claim(now=later)
    def test_no_late_completion(self):
        r=self.claim()
        with self.assertRaisesRegex(ValueError,"after expiry"):self.a.release(r["id"],"completed",self.now+timedelta(seconds=301))
    def test_review(self):
        r=self.claim();self.a.release(r["id"],"completed",self.now)
        receipt={"task":self.task["id"],"revision":"rev1","executor":self.provider["id"],"source":"fixture",
                 "checks":{k:True for k in self.task["acceptance"]}}
        with self.assertRaises(ValueError):self.b.review(r["id"],self.task,receipt,self.provider["id"],self.now)
        self.assertIn("awaiting-authenticated",self.b.review(r["id"],self.task,receipt,"reviewer",self.now)["status"])
        with self.assertRaises(ValueError):self.b.review(r["id"],self.task,receipt,"reviewer",self.now)
    def test_no_unchanged_completed_retry(self):
        r=self.claim();self.a.release(r["id"],"completed",self.now)
        with self.assertRaisesRegex(ValueError,"unchanged completed"):self.claim(self.b)
