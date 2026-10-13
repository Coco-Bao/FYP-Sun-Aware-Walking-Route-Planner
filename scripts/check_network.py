"""Check structural graph/access diagnostics and source-bound reachability cases.

This is a regression diagnostic, not Dijkstra, navigation or field validation.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from sunroute.contracts import ContractError
from sunroute.network.graph import DirectedMultiGraph
from sunroute.network.identifiers import node_id
from sunroute.network.io import load_package


def source_endpoint(network, reference):
    rid,part,end = reference["source_route_id"],reference["part_index"],reference["end"]
    if isinstance(rid,bool) or not isinstance(rid,int) or isinstance(part,bool) or not isinstance(part,int) or end not in {"start","end"}:
        raise ContractError("case endpoint requires integer source IDs and start/end")
    candidates = []
    for segment in network.segments:
        provenance = network.provenance[segment.segment_id]
        if segment.source_route_id == rid and provenance.get("source_part_index") == part and provenance["operation"] in {"preserve_source_part","split_source_part"}:
            station = provenance.get("source_station_start_m",0) if end == "start" else provenance.get("source_station_end_m",segment.length_m)
            candidates.append((station,segment))
    if not candidates:
        raise ContractError(f"source endpoint missing from selected region: {reference}")
    segment = (min if end == "start" else max)(candidates,key=lambda pair:pair[0])[1]
    return node_id(segment.geometry_3d[0 if end == "start" else -1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network",type=Path,required=True)
    parser.add_argument("--cases",type=Path,default=ROOT/"examples/topology-regression-cases.json")
    parser.add_argument("--compare",type=Path,help="optional older package for before/after checks")
    args = parser.parse_args(argv)
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8"))
        network = load_package(args.network)
        if cases["source_sha256"] != network.source_sha256:
            raise ContractError("regression cases target a different source snapshot")
        graph = DirectedMultiGraph(network,network.related_tables)
        when = datetime.fromisoformat(cases["timestamp"])
        snapshot = graph.snapshot(when,unknown_policy="exclude")
        before = load_package(args.compare) if args.compare else None
        if before and before.source_sha256 != network.source_sha256:
            raise ContractError("before/after packages use different source snapshots")
        earlier = DirectedMultiGraph(before,before.related_tables).snapshot(when) if before else None
        outcomes = []
        names = set()
        for case in cases["cases"]:
            if case["case_id"] in names or type(case["expected_reachable"]) is not bool:
                raise ContractError("case IDs must be unique and expectations boolean")
            names.add(case["case_id"])
            actual = snapshot.reachable(source_endpoint(network,case["origin"]),source_endpoint(network,case["destination"]))
            row = {"case_id":case["case_id"],"reachable":actual,"expected":case["expected_reachable"],
                   "passed":actual == case["expected_reachable"]}
            if earlier:
                if type(case["expected_before"]) is not bool:
                    raise ContractError("before expectation must be boolean")
                old = earlier.reachable(source_endpoint(before,case["origin"]),source_endpoint(before,case["destination"]))
                row.update({"reachable_before":old,"expected_before":case["expected_before"]})
                row["passed"] &= old == case["expected_before"]
            outcomes.append(row)
        if not outcomes:
            raise ContractError("regression cases must be nonempty")
        result = {"network_version":network.version,"structural_checks_passed":True,
                  "field_validation_complete":False,"timestamp":cases["timestamp"],"unknown_policy":"exclude",
                  "availability_counts":snapshot.availability_counts(),"weak_components":len(graph.weak_components()),
                  "cases":outcomes,"passed":all(row["passed"] for row in outcomes)}
        print(json.dumps(result,ensure_ascii=False))
        return 0 if result["passed"] else 1
    except (ContractError,OSError,ValueError,KeyError,TypeError) as error:
        print(f"Network check failed: {error}",file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
