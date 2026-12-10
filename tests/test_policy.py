import json
from pathlib import Path
from datetime import datetime, timezone, timedelta
import unittest
from blendr_core.policy import authorize, fingerprint, lease, release, eligible_evidence

ROOT = Path(__file__).resolve().parents[1]
class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.task = json.loads((ROOT/"registry/tasks.json").read_text())["tasks"][0]
        self.providers = json.loads((ROOT/"registry/providers.json").read_text())["providers"]
        self.provider = self.providers[0]
        self.pre = {"ci-python":"validated"}
    def decision(self, **kw):
        return authorize(self.task, kw.get("provider",self.provider), kw.get("method","docker-preflight"),
                         "rev1", kw.get("pre",self.pre), kw.get("blocked",()))
    def test_allow_reviewed_preflight(self):
        self.assertTrue(self.decision()["allowed"])
    def test_deny_candidate(self):
        self.assertFalse(self.decision(provider=self.providers[1])["allowed"])
    def test_deny_unknown_method(self):
        self.assertFalse(self.decision(method="arbitrary-shell")["allowed"])
    def test_isolation_requires_preflight(self):
        self.assertFalse(self.decision(method="docker-isolation")["allowed"])
        self.assertTrue(self.decision(method="docker-isolation",pre={**self.pre,"docker-access":"observed"})["allowed"])
    def test_no_retry_unchanged(self):
        d=self.decision()
        self.assertFalse(self.decision(blocked=[d["fingerprint"]])["allowed"])
        self.assertFalse(self.decision(pre={**self.pre,"observed_revision":"new"},blocked=[d["fingerprint"]])["allowed"])
        self.assertTrue(self.decision(pre={**self.pre,"docker-access":"observed"},blocked=[d["fingerprint"]])["allowed"])
    def test_zero_cost(self):
        self.provider["incremental_cost_eur"]=1
        self.assertFalse(self.decision()["allowed"])
    def test_consent(self):
        self.provider["consent"]=False
        self.assertFalse(self.decision()["allowed"])
    def test_privilege(self):
        self.task["limits"]["privilege_escalation"]=True
        self.assertFalse(self.decision()["allowed"])
    def test_lease_conflict_and_expiry(self):
        now=datetime.now(timezone.utc)
        rec=lease(self.decision(),now)
        with self.assertRaises(ValueError):
            lease(self.decision(),now,[rec])
        with self.assertRaises(ValueError):
            release(rec,now,"expired")
        self.assertEqual(release(rec,now+timedelta(seconds=301),"expired")["next"],"reassess")
    def test_evidence_requires_independent_review(self):
        receipt={"executor":"runner","task":self.task["id"],"revision":"rev1","source":"run",
                 "checks":{k:True for k in self.task["acceptance"]}}
        self.assertFalse(eligible_evidence(self.task,receipt,"runner"))
        self.assertTrue(eligible_evidence(self.task,receipt,"reviewer"))
        receipt["checks"].pop(self.task["acceptance"][0])
        self.assertFalse(eligible_evidence(self.task,receipt,"reviewer"))
