"""Read-only, deterministic organizational frontier planner; no dispatch or I/O beyond local input."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATES = {"planned", "unverified", "implemented", "validated", "degraded"}
ESTIMATES = {"feasibility", "information", "compute", "human", "time"}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def graph_index(graph):
    require(graph["version"] == "0.1.0", "unsupported graph version")
    nodes = graph["nodes"]
    by_id = {n["id"]: n for n in nodes}
    require(bool(nodes) and len(by_id) == len(nodes), "empty graph or duplicate ID")
    downstream = {key: set() for key in by_id}
    for key, n in by_id.items():
        require(n["status"] in STATES, "invalid state: " + key)
        require(n["status"] != "validated" or bool(n["evidence"]), "missing evidence: " + key)
        require(len(set(n["requires"])) == len(n["requires"]), "duplicate edge: " + key)
        for parent in n["requires"]:
            require(parent in by_id, "missing dependency: " + parent)
            downstream[parent].add(key)
    active, done = set(), set()
    def visit(key):
        require(key not in active, "dependency cycle: " + key)
        if key in done:
            return
        active.add(key)
        for parent in by_id[key]["requires"]:
            visit(parent)
        active.remove(key)
        done.add(key)
    for key in by_id:
        visit(key)
    return by_id, downstream

def check_task(t):
    require(isinstance(t["id"], str) and bool(t["id"]), "invalid task ID")
    for field in ("requires", "acceptance", "fallback"):
        values = t[field]
        require(isinstance(values, list) and bool(values)
                and all(isinstance(v, str) and v for v in values)
                and len(values) == len(set(values)), "invalid " + field)
    limits = t["limits"]
    require(type(limits["max_expenditure_eur"]) is int and limits["max_expenditure_eur"] == 0,
            "nonzero expenditure")
    require(limits["privilege_escalation"] is False, "privilege expansion")
    for key, upper in (("max_attempts", 3), ("parallelism", 2), ("timeout_seconds", 1800)):
        require(type(limits[key]) is int and 1 <= limits[key] <= upper, "invalid limit: " + key)
    e = t["estimates"]
    require(set(e) == ESTIMATES and all(type(v) is int and 1 <= v <= 5 for v in e.values()),
            "invalid heuristic estimates")

def plan(graph, registry):
    by_id, downstream = graph_index(graph)
    require(registry["version"] == "0.1.0", "unsupported task registry version")
    tasks = registry["tasks"]
    require(len({t["id"] for t in tasks}) == len(tasks), "duplicate task ID")
    covered = set()
    ready, blocked, completed = [], [], []
    def reach(key):
        visited, pending = set(), list(downstream[key])
        while pending:
            child = pending.pop()
            if child not in visited:
                visited.add(child)
                pending.extend(downstream[child])
        return visited
    for t in tasks:
        check_task(t)
        target = t["resolves"]
        require(target in by_id, "unknown target: " + target)
        require(target not in covered, "multiple tasks for target: " + target)
        covered.add(target)
        node = by_id[target]
        unmet = sorted(p for p in node["requires"] if by_id[p]["status"] != "validated")
        affected = sorted(x for x in reach(target) if by_id[x]["status"] != "validated")
        e = t["estimates"]
        score = Fraction((1 + len(affected)) * e["feasibility"] * e["information"],
                         1 + e["compute"] + 2 * e["human"] + e["time"])
        row = {"id": t["id"], "target": target, "objective": t["objective"],
               "unmet": unmet, "downstream_unresolved": affected,
               "priority": str(score), "dispatch_authorized": False}
        if node["status"] == "validated":
            completed.append(row)
        elif unmet:
            blocked.append(row)
        else:
            ready.append(row)
    ready.sort(key=lambda r: (-Fraction(r["priority"]), r["id"]))
    return {"version": "0.1.0", "mode": "planning_only",
            "frontier": ready, "blocked": sorted(blocked, key=lambda r: r["id"]),
            "completed": sorted(completed, key=lambda r: r["id"]),
            "unmapped_unresolved": sorted(n for n in by_id if n not in covered
                                           and by_id[n]["status"] != "validated")}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, default=ROOT / "docs/capability-graph.json")
    parser.add_argument("--tasks", type=Path, default=ROOT / "registry/tasks.json")
    args = parser.parse_args()
    print(json.dumps(plan(json.loads(args.graph.read_text(encoding="utf-8")),
                          json.loads(args.tasks.read_text(encoding="utf-8"))), indent=2))

if __name__ == "__main__":
    main()
