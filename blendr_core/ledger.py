"""Local transactional lease and evidence ledger.

Trusted operator inputs only. No network, credentials, automated contributor
enrollment, or execution. A DB file persists on the operator's chosen storage.
"""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from blendr_core.policy import authorize, lease, eligible_evidence

class Ledger:
    def __init__(self, path):
        self.db=sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS leases (
          id TEXT PRIMARY KEY, task TEXT NOT NULL, revision TEXT NOT NULL,
          provider TEXT NOT NULL, method TEXT NOT NULL, fingerprint TEXT NOT NULL,
          issued REAL NOT NULL, expires REAL NOT NULL, state TEXT NOT NULL,
          released REAL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active_task ON leases(task) WHERE state='active';
        CREATE TABLE IF NOT EXISTS blockers (
          fingerprint TEXT PRIMARY KEY, task TEXT NOT NULL, reason TEXT NOT NULL,
          observed REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reviews (
          lease_id TEXT PRIMARY KEY REFERENCES leases(id), reviewer TEXT NOT NULL,
          receipt TEXT NOT NULL, reviewed REAL NOT NULL
        );
        """)
        self.db.execute("PRAGMA foreign_keys=ON")
    def close(self):
        self.db.close()
    def transaction(self, fn):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            result=fn()
            self.db.commit()
            return result
        except BaseException:
            self.db.rollback()
            raise
    def get(self, lease_id):
        row=self.db.execute("SELECT * FROM leases WHERE id=?",(lease_id,)).fetchone()
        if row is None: raise ValueError("unknown lease")
        return dict(row)
    @staticmethod
    def stamp(now):
        if now.tzinfo is None: raise ValueError("timezone required")
        return now.timestamp()
    def claim(self, task, provider, method, revision, prerequisites, now, seconds=300):
        stamp=self.stamp(now)
        def work():
            blocked=[r[0] for r in self.db.execute("SELECT fingerprint FROM blockers")]
            decision=authorize(task,provider,method,revision,prerequisites,blocked)
            if not decision["allowed"]: raise ValueError("; ".join(decision["reasons"]))
            if self.db.execute("SELECT 1 FROM leases WHERE task=? AND state='active'",(task["id"],)).fetchone():
                raise ValueError("active lease requires explicit release or expiry")
            if self.db.execute("SELECT 1 FROM leases WHERE fingerprint=? AND state='completed'",(decision["fingerprint"],)).fetchone():
                raise ValueError("unchanged completed state")
            count=self.db.execute("SELECT count(*) FROM leases WHERE task=? AND revision=?",(task["id"],revision)).fetchone()[0]
            if count>=task["limits"]["max_attempts"]: raise ValueError("attempt budget exhausted")
            proposal=lease(decision,now,seconds=seconds)
            ident=str(uuid.uuid4())
            self.db.execute("INSERT INTO leases VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                            (ident,task["id"],revision,provider["id"],method,decision["fingerprint"],
                             stamp,self.stamp(proposal["expires"]),"active"))
            return self.get(ident)
        return self.transaction(work)
    def release(self, lease_id, state, now):
        stamp=self.stamp(now)
        if state not in {"completed","blocked","withdrawn","expired"}: raise ValueError("invalid release state")
        def work():
            record=self.get(lease_id)
            if record["state"]!="active": raise ValueError("lease is no longer active")
            if stamp<record["issued"]: raise ValueError("release predates lease")
            if state=="expired" and stamp<record["expires"]: raise ValueError("lease has not expired")
            if state=="completed" and stamp>=record["expires"]: raise ValueError("completion after expiry")
            self.db.execute("UPDATE leases SET state=?,released=? WHERE id=?",(state,stamp,lease_id))
            if state!="completed":
                self.db.execute("INSERT OR IGNORE INTO blockers VALUES (?,?,?,?)",
                                (record["fingerprint"],record["task"],state,stamp))
            return self.get(lease_id)
        return self.transaction(work)
    def review(self, lease_id, task, receipt, reviewer, now):
        """Store structural review, not proof of authenticated reviewer identity.
        No graph mutation. A trusted maintainer must verify the actual provenance.
        """
        stamp=self.stamp(now)
        def work():
            record=self.get(lease_id)
            if record["state"]!="completed" or stamp<record["released"]:
                raise ValueError("review requires completed lease")
            if task["id"]!=record["task"] or receipt.get("revision")!=record["revision"] or receipt.get("executor")!=record["provider"]:
                raise ValueError("receipt does not match lease")
            if not eligible_evidence(task,receipt,reviewer): raise ValueError("incomplete or non-independent review")
            if self.db.execute("SELECT 1 FROM reviews WHERE lease_id=?",(lease_id,)).fetchone():
                raise ValueError("review already recorded")
            self.db.execute("INSERT INTO reviews VALUES (?,?,?,?)",
                            (lease_id,reviewer,json.dumps(receipt,sort_keys=True,allow_nan=False),stamp))
            return {"lease_id":lease_id,"reviewer":reviewer,"status":"recorded-awaiting-authenticated-verification"}
        return self.transaction(work)
