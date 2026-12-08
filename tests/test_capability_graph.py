#!/usr/bin/env python3
"""Check semantic invariants of the public CapabilityGraph; standard library only."""
import copy
import json
from pathlib import Path
import unittest

GRAPH = Path(__file__).resolve().parents[1] / "docs" / "capability-graph.json"

def validate(graph):
    nodes = graph["nodes"]
    by_id = {node["id"]: node for node in nodes}
    if not nodes or len(by_id) != len(nodes):
        raise ValueError("empty graph or duplicate node ID")
    active, done = set(), set()
    def visit(node_id):
        if node_id in active:
            raise ValueError("dependency cycle: " + node_id)
        if node_id in done:
            return
        if node_id not in by_id:
            raise ValueError("unknown dependency: " + node_id)
        node = by_id[node_id]
        if node["status"] == "validated" and not node["evidence"]:
            raise ValueError("validated node lacks evidence: " + node_id)
        if len(set(node["requires"])) != len(node["requires"]):
            raise ValueError("duplicate prerequisite: " + node_id)
        active.add(node_id)
        for dependency in node["requires"]:
            visit(dependency)
        active.remove(node_id)
        done.add(node_id)
    for node_id in by_id:
        visit(node_id)

class GraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    def test_snapshot(self):
        validate(self.graph)
    def test_duplicate(self):
        self.graph["nodes"].append(copy.deepcopy(self.graph["nodes"][0]))
        with self.assertRaises(ValueError):
            validate(self.graph)
    def test_unknown_dependency(self):
        self.graph["nodes"][0]["requires"].append("missing-node")
        with self.assertRaises(ValueError):
            validate(self.graph)
    def test_cycle(self):
        first = self.graph["nodes"][0]
        first["requires"].append(first["id"])
        with self.assertRaises(ValueError):
            validate(self.graph)
    def test_evidence(self):
        node = next(n for n in self.graph["nodes"] if n["status"] == "validated")
        node["evidence"] = []
        with self.assertRaises(ValueError):
            validate(self.graph)
    def test_duplicate_prerequisite(self):
        node = next(n for n in self.graph["nodes"] if n["requires"])
        node["requires"].append(node["requires"][0])
        with self.assertRaises(ValueError):
            validate(self.graph)

if __name__ == "__main__":
    unittest.main()
