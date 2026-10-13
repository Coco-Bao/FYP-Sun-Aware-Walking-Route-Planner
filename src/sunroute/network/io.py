"""Portable draft network export, with immutable source data and explicit stage."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

from ..contracts import ContractError, Edge, INTERFACE_VERSION, Segment
from .identifiers import PIPELINE_VERSION, TOPOLOGY_PIPELINE_VERSION, node_id
from .normalize import PreparedNetwork
from .readers import SourceData
from .topology import STAGE as TOPOLOGY_STAGE

STAGES = {PIPELINE_VERSION:"source_parts_exact_endpoints_draft", TOPOLOGY_PIPELINE_VERSION:TOPOLOGY_STAGE}


def network_payload(prepared: PreparedNetwork) -> dict:
    segments = []
    for segment in prepared.segments:
        row = asdict(segment)
        row.pop("network_version")  # inherited from the network envelope
        segments.append(row)
    return {"interface_version": INTERFACE_VERSION,
            "preparation_stage": prepared.preparation_stage, "topology_validated": False,
            "network": {"network_version": prepared.version, "horizontal_crs": "EPSG:2326",
                        "vertical_crs": "EPSG:5738", "length_metric": "3d_arc_length_m",
                        "segments": segments,
                        "nodes": [{"node_id": nid, "point_3d": point} for nid, point in sorted(prepared.nodes.items())],
                        "edges": [{"edge_id": e.edge_id, "from_node": e.from_node, "to_node": e.to_node,
                                   "segment_id": e.segment.segment_id, "reversed": e.reversed} for e in prepared.edges]}}


def write_package(prepared: PreparedNetwork, source: SourceData, destination: Path) -> dict:
    destination = destination.resolve()
    if any(parent.name.lower().endswith(".gdb") for parent in [destination, *destination.parents]):
        raise ContractError("output must never be written inside a FileGDB")
    if source.source_sha256 != prepared.source_sha256:
        raise ContractError("source and prepared network fingerprint mismatch")
    # Existing output is intentionally not overwritten; each run is reviewable.
    if destination.exists():
        raise ContractError(f"output already exists; choose a new destination: {destination}")
    destination.mkdir(parents=True, exist_ok=False)
    issues = [*prepared.issues, *source.issues]
    files = {
        "network.json": network_payload(prepared),
        "source_attributes.json": {"network_version": prepared.version, "routes": prepared.source_attributes},
        "provenance.json": {"network_version": prepared.version, "segments": prepared.provenance},
        "related_tables.json": {"network_version": prepared.version, "tables": source.related_tables},
    }
    if prepared.pipeline_version not in STAGES or prepared.preparation_stage != STAGES[prepared.pipeline_version]:
        raise ContractError("unsupported preparation pipeline/stage")
    if prepared.pipeline_version == TOPOLOGY_PIPELINE_VERSION:
        if prepared.topology_report is None:
            raise ContractError("refined network requires a topology report")
        files["topology.json"] = {"network_version":prepared.version,"report":prepared.topology_report}
    hashes = {}
    for name, content in files.items():
        data = (json.dumps(content, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        # Exclusive writes preserve existing files even if another process races.
        with (destination / name).open("xb") as stream:
            stream.write(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest = {"interface_version": INTERFACE_VERSION, "network_version": prepared.version,
                "pipeline_version": prepared.pipeline_version, "preparation_stage": prepared.preparation_stage,
                "topology_validated": False, "source_sha256": source.source_sha256,
                "settings": prepared.settings, "metadata": source.metadata,
                "counts": {"source_routes": len(prepared.source_attributes), "segments": len(prepared.segments),
                           "directed_edges": len(prepared.edges), "nodes": len(prepared.nodes)},
                "issue_counts": dict(Counter(issue["code"] for issue in issues)), "issues": issues,
                "file_sha256": hashes,
                "limitations": (["exact source endpoints only; no interior junction splitting or tolerance repair"]
                                if prepared.pipeline_version == PIPELINE_VERSION else prepared.topology_report["limitations"])
                                + ["field validation is incomplete", "access schedules are evaluated by graph snapshots, not permanently removed",
                                   "topology changes will create a new network version"]}
    # A package is complete only when its manifest exists. On an interrupted run,
    # choose a fresh destination; do not read an unfinished directory as valid.
    with (destination / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    return manifest


def load_package(directory: Path) -> PreparedNetwork:
    """Validate hashes, identities, length and edge orientation before graph use.

    Accepts batch 1 drafts and batch 2 structurally checked packages. Field
    connectivity remains a separate check; access applies at query snapshot time.
    """
    def read_json(path):
        def bad_constant(value):
            raise ContractError(f"nonfinite JSON number: {value}")
        return json.loads(path.read_text(encoding="utf-8"), parse_constant=bad_constant)

    try:
        manifest = read_json(directory / "manifest.json")
        pipeline = manifest["pipeline_version"]
        if manifest["interface_version"] != INTERFACE_VERSION or pipeline not in STAGES:
            raise ContractError("unsupported interface or preparation pipeline version")
        if manifest["topology_validated"] is not False or manifest["preparation_stage"] != STAGES[pipeline]:
            raise ContractError("unsupported preparation stage")
        filenames = {"network.json", "source_attributes.json", "provenance.json", "related_tables.json"}
        if pipeline == TOPOLOGY_PIPELINE_VERSION:
            filenames.add("topology.json")
        if set(manifest["file_sha256"]) != filenames:
            raise ContractError("incomplete package file list")
        payloads = {}
        for name in sorted(filenames):
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != manifest["file_sha256"][name]:
                raise ContractError(f"package checksum mismatch: {name}")
            payloads[name] = read_json(directory / name)
        envelope = payloads["network.json"]
        if envelope["interface_version"] != INTERFACE_VERSION or envelope["topology_validated"] is not False or envelope["preparation_stage"] != manifest["preparation_stage"]:
            raise ContractError("network and manifest preparation metadata disagree")
        network = envelope["network"]
        if network["horizontal_crs"] != "EPSG:2326" or network["vertical_crs"] != "EPSG:5738" or network["length_metric"] != "3d_arc_length_m":
            raise ContractError("unsupported network coordinate or length metric")
        version = manifest["network_version"]
        if network["network_version"] != version or any(payloads[name]["network_version"] != version for name in filenames-{"network.json"}):
            raise ContractError("mixed network versions in package")
        segments = {}
        for row in network["segments"]:
            segment = Segment(network_version=version, **{**row, "geometry_3d":tuple(tuple(p) for p in row["geometry_3d"])})
            if segment.segment_id in segments:
                raise ContractError("duplicate segment ID")
            segments[segment.segment_id] = segment
        nodes = {}
        for row in network["nodes"]:
            point = tuple(row["point_3d"])
            if len(point) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in point):
                raise ContractError("node requires finite XYZ coordinates")
            if row["node_id"] != node_id(point) or row["node_id"] in nodes:
                raise ContractError("invalid or duplicate node ID")
            nodes[row["node_id"]] = point
        edges, edge_ids = [], set()
        for row in network["edges"]:
            edge = Edge(segment=segments[row["segment_id"]], **{k:v for k,v in row.items() if k != "segment_id"})
            if not isinstance(edge.reversed, bool) or edge.edge_id in edge_ids:
                raise ContractError("invalid or duplicate directed edge")
            edge_ids.add(edge.edge_id)
            first,last = edge.segment.geometry_3d[0],edge.segment.geometry_3d[-1]
            expected = (last, first) if edge.reversed else (first, last)
            if (nodes[edge.from_node], nodes[edge.to_node]) != expected:
                raise ContractError("edge endpoints disagree with oriented segment geometry")
            edges.append(edge)
        attributes = payloads["source_attributes.json"]["routes"]
        provenance = payloads["provenance.json"]["segments"]
        if set(provenance) != set(segments):
            raise ContractError("segment provenance is incomplete")
        for segment in segments.values():
            if attributes[str(segment.source_route_id)]["PedestrianRouteID"] != segment.source_route_id or provenance[segment.segment_id]["source_route_id"] != segment.source_route_id:
                raise ContractError("source attribute or provenance identity mismatch")
        counts = {"source_routes":len(attributes), "segments":len(segments), "directed_edges":len(edges), "nodes":len(nodes)}
        if counts != manifest["counts"] or not segments:
            raise ContractError("package counts disagree or network is empty")
        report = payloads.get("topology.json",{}).get("report")
        if pipeline == TOPOLOGY_PIPELINE_VERSION and (not isinstance(report,dict) or report.get("structural_checks_passed") is not True):
            raise ContractError("structural topology report is missing")
        prepared = PreparedNetwork(version, list(segments.values()), edges, nodes, attributes, provenance,
                               manifest["issues"], manifest["settings"], manifest["source_sha256"],
                               pipeline_version=pipeline,preparation_stage=manifest["preparation_stage"],
                               topology_report=report,related_tables=payloads["related_tables.json"]["tables"])
        from .graph import DirectedMultiGraph
        DirectedMultiGraph(prepared,prepared.related_tables)
        return prepared
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        if isinstance(error, ContractError):
            raise
        raise ContractError(f"invalid or incomplete network package: {error}") from error
