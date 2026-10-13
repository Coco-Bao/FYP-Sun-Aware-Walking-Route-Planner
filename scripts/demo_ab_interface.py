"""Run A's cost contract without B, and then with explicitly mocked B data.

This compares two enumerated candidate routes; it is not a path-search engine.
"""
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sunroute.contracts import Edge, ExposureRecord, RouteQuery, Segment
from sunroute.costs import ExposureWeightedCost


def load_fixture():
    data = json.loads((ROOT / "examples/ab-interface-v1.json").read_text(encoding="utf-8"))
    network = data["network"]
    segments = {s["segment_id"]: Segment(network_version=network["network_version"],
                **{**s, "geometry_3d":tuple(tuple(p) for p in s["geometry_3d"])})
                for s in network["segments"]}
    edges = {e["edge_id"]:Edge(segment=segments[e["segment_id"]],
             **{k:v for k,v in e.items() if k!="segment_id"}) for e in network["edges"]}
    return data, edges


class FixtureExposureProvider:
    def __init__(self, data):
        envelope = data["exposure"]
        self.records = {r["segment_id"]:ExposureRecord(
            network_version=envelope["network_version"], exposure_version=envelope["exposure_version"],
            timestamp=datetime.fromisoformat(envelope["timestamp"]), **r)
            for r in envelope["records"]}

    def get_exposure(self, *, network_version, segment_id, timestamp):
        return self.records.get(segment_id)


def main():
    data, edges = load_fixture()
    query = RouteQuery(data["network"]["network_version"],
                       datetime.fromisoformat(data["exposure"]["timestamp"]), alpha=2.0)
    for label, provider in [("B not connected: default length",ExposureWeightedCost()),
                            ("B mocked: weighted exposure",ExposureWeightedCost(FixtureExposureProvider(data)))]:
        candidates = []
        for ids in data["candidate_routes"]:
            costs = [provider.get_cost(edges[e],query) for e in ids]
            candidates.append({"edges":ids,"total_cost_m":sum(c.cost_m for c in costs),
                               "sources":[c.source for c in costs]})
        print(json.dumps({"scenario":label,"candidates":candidates,
                          "selected":min(candidates,key=lambda r:r["total_cost_m"])},ensure_ascii=False))


if __name__ == "__main__":
    main()
