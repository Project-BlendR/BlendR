"""Pure control-plane decisions, not an authenticated dispatch service.

Only the reviewed fixed probe is allowed by the initial operator policy.
Registry and policy inputs are trusted operator configuration, never model output.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

POLICY_REVISION = "convergence-0.1"
ALLOWED = {("task-ci", "github-hosted-linux", "docker-preflight"),
           ("task-ci", "github-hosted-linux", "docker-isolation"),
           ("task-capsule", "github-hosted-linux", "fixed-headless-demo")}
MAX_LEASE_SECONDS = 300

def fingerprint(task_id, task_revision, provider_id, method, prerequisites,
                policy_revision=POLICY_REVISION):
    """Hash material conditions only; no timestamp, attempt counter or free-form reason."""
    body = [task_id, task_revision, provider_id, method, prerequisites, policy_revision]
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()

def authorize(task, provider, method, task_revision, prerequisites, blocked=()):
    """Return decision, not credentials. The runtime must enforce the same limits."""
    task_id, provider_id = task["id"], provider["id"]
    key = fingerprint(task_id, task_revision, provider_id, method, prerequisites)
    reasons = []
    if (task_id, provider_id, method) not in ALLOWED:
        reasons.append("method outside fixed operator scope")
    if provider.get("consent") is not True or task_id not in provider.get("scope", []):
        reasons.append("provider not opted in to task")
    if provider.get("state") != "validated":
        reasons.append("provider base execution not validated")
    if type(provider.get("incremental_cost_eur")) is not int or provider["incremental_cost_eur"] != 0:
        reasons.append("cost not verified zero")
    limits = task["limits"]
    if (type(limits.get("max_expenditure_eur")) is not int
            or limits["max_expenditure_eur"] != 0 or limits.get("privilege_escalation") is not False):
        reasons.append("task exceeds authority")
    for name, bound in (("max_attempts", 3), ("parallelism", 2), ("timeout_seconds", 1800)):
        if type(limits.get(name)) is not int or not 1 <= limits[name] <= bound:
            reasons.append("invalid " + name)
    if (not isinstance(prerequisites, dict) or prerequisites.get("ci-python") != "validated"
            or set(prerequisites) - {"ci-python", "docker-access", "ci", "spec"}
            or prerequisites.get("docker-access", "observed") != "observed"):
        reasons.append("base execution not verified")
    if method == "docker-isolation" and (not isinstance(prerequisites, dict)
            or prerequisites.get("docker-access") != "observed"):
        reasons.append("preflight evidence required")
    if method == "fixed-headless-demo" and (not isinstance(prerequisites, dict)
            or any(prerequisites.get(k) != "validated" for k in ("ci", "spec"))):
        reasons.append("container and WorldSpec evidence required")
    if key in blocked:
        reasons.append("unchanged blocked state")
    return {"allowed": not reasons, "reasons": reasons, "fingerprint": key,
            "task": task_id, "provider": provider_id, "method": method}

def lease(decision, now, active=(), seconds=MAX_LEASE_SECONDS):
    """In-memory lease proposal. Callers must serialize claims in persistent storage."""
    if not decision["allowed"] or not 1 <= seconds <= MAX_LEASE_SECONDS:
        raise ValueError("lease denied")
    if now.tzinfo is None:
        raise ValueError("timezone required")
    if any(x["state"] == "active" and x["expires"] > now
           and x["task"] == decision["task"] for x in active):
        raise ValueError("task already leased")
    return {**decision, "state":"active", "issued":now,
            "expires":now + timedelta(seconds=seconds)}

def release(record, now, reason):
    """Expiry or withdrawal requires reassessment; neither authorizes retry."""
    if reason not in {"withdrawn", "expired", "completed", "blocked"}:
        raise ValueError("invalid release")
    if reason == "expired" and now < record["expires"]:
        raise ValueError("lease has not expired")
    return {**record, "state":reason, "released":now,
            "next":"reassess" if reason != "completed" else "review_evidence"}

def eligible_evidence(task, receipt, reviewer):
    """Structural acceptance check only; reviewer identity/evidence authenticity
    must be verified externally before any graph state transition."""
    if not reviewer or not receipt.get("executor") or reviewer == receipt.get("executor"):
        return False
    if receipt.get("task") != task["id"] or not receipt.get("revision") or not receipt.get("source"):
        return False
    checks = receipt.get("checks", {})
    return (isinstance(checks, dict)
            and all(checks.get(k) is True for k in task["acceptance"]))
