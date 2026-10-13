"""Endpoint-to-polyline 3D junctions; gaps are explicit edges, never free jumps.

Only source endpoints can create new automatic junctions. Arbitrary projected
line crossings do not. Larger gaps require source-bound, reviewed instructions.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date
import json
import math
from pathlib import Path

from ..contracts import ContractError, Edge, Segment
from . import identifiers
from .normalize import PreparedNetwork

STAGE = "endpoint_junctions_structurally_checked"


def _projection(point, a, b):
    vector = tuple(y-x for x,y in zip(a,b))
    denominator = sum(v*v for v in vector)
    if denominator == 0:
        return a,0.0
    t = max(0.0,min(1.0,sum((p-x)*v for p,x,v in zip(point,a,vector))/denominator))
    q = a if t == 0 else b if t == 1 else tuple(x+t*v for x,v in zip(a,vector))
    if q == a:
        return a,0.0
    if q == b:
        return b,1.0
    return q,t


def _buckets(bounds, cell_size=10.0):
    xmin,ymin,xmax,ymax = bounds
    for x in range(math.floor(xmin/cell_size),math.floor(xmax/cell_size)+1):
        for y in range(math.floor(ymin/cell_size),math.floor(ymax/cell_size)+1):
            yield x,y


def _compatible(a, b, network):
    left,right = network.source_attributes[str(a.source_route_id)],network.source_attributes[str(b.source_route_id)]
    lf,rf = left.get("FloorID"),right.get("FloorID")
    vertical_types = {8,9,10,11,12,13}
    return lf is None or rf is None or lf == rf or left.get("FeatureType") in vertical_types or right.get("FeatureType") in vertical_types


def load_reviewed_connections(path: Path, source_sha256: str) -> list[dict]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError,OSError) as error:
        raise ContractError(f"cannot read connection review file: {error}") from error
    if not isinstance(payload,dict) or set(payload) != {"source_sha256","connections"} or payload["source_sha256"] != source_sha256 or not isinstance(payload["connections"],list):
        raise ContractError("review file must contain source_sha256 matching this source and a connections array")
    return payload["connections"]


def refine_topology(network: PreparedNetwork, *, tolerance_m: float = 0.001,
                    reviewed_connections: list[dict] | None = None) -> PreparedNetwork:
    if network.pipeline_version != identifiers.PIPELINE_VERSION:
        raise ContractError("refine a freshly normalized source network, not an already refined one")
    if isinstance(tolerance_m,bool) or not isinstance(tolerance_m,(int,float)) or not math.isfinite(tolerance_m) or not 0 <= tolerance_m <= 0.001:
        raise ContractError("automatic tolerance must be 0..0.001 m")
    segments = sorted(network.segments,key=lambda s:s.segment_id)
    points = defaultdict(list)
    index = defaultdict(set)
    cumulative = {}
    for segment in segments:
        stations = [0.0]
        for a,b in zip(segment.geometry_3d,segment.geometry_3d[1:]):
            stations.append(stations[-1]+math.dist(a,b))
        cumulative[segment.segment_id] = stations
        for point in {segment.geometry_3d[0],segment.geometry_3d[-1]}:
            points[point].append(segment)
            index[(math.floor(point[0]/10),math.floor(point[1]/10))].add(point)
    cuts = {s.segment_id:{0.0:s.geometry_3d[0],s.length_m:s.geometry_3d[-1]} for s in segments}
    connectors = {}
    compatibility_rejections = set()
    for target in segments:
        for j,(a,b) in enumerate(zip(target.geometry_3d,target.geometry_3d[1:])):
            span_length = math.dist(a,b)
            if span_length == 0:
                continue
            bounds = (min(a[0],b[0])-tolerance_m,min(a[1],b[1])-tolerance_m,
                      max(a[0],b[0])+tolerance_m,max(a[1],b[1])+tolerance_m)
            candidates = set()
            for bucket in _buckets(bounds):
                candidates.update(index.get(bucket,()))
            for point in sorted(candidates):
                if not min(a[2],b[2])-tolerance_m <= point[2] <= max(a[2],b[2])+tolerance_m:
                    continue
                origins = [s for s in points[point] if s.segment_id != target.segment_id]
                if not origins:
                    continue
                q,t = _projection(point,a,b)
                distance = math.dist(point,q)
                if distance > tolerance_m:
                    continue
                compatible = [s for s in origins if _compatible(s,target,network)]
                if not compatible:
                    compatibility_rejections.add((point,target.segment_id))
                    continue
                station = cumulative[target.segment_id][j]+t*span_length
                if t == 1:
                    station = cumulative[target.segment_id][j+1]
                if t == 0:
                    station = cumulative[target.segment_id][j]
                # A cut at a source endpoint is already represented. Source
                # coordinates are not moved, even for a millimetre-scale gap.
                cuts[target.segment_id][station] = q
                if point != q:
                    for origin in compatible:
                        key = identifiers.digest({"a":point,"b":q,"parents":sorted([origin.segment_id,target.segment_id])})
                        connectors.setdefault(key,{"a":point,"b":q,"anchor":target.source_route_id,
                            "access_route_ids":sorted({origin.source_route_id,target.source_route_id}),
                            "parents":sorted([origin.segment_id,target.segment_id]),"direction":0,
                            "operation":"numerical_endpoint_link","evidence":"3D endpoint-to-line distance within automatic tolerance",
                            "max_distance_m":tolerance_m})
    reviews = reviewed_connections or []
    review_ids = set()
    lookup = {(s.source_route_id,network.provenance[s.segment_id]["source_part_index"]):s for s in segments}
    validated_reviews = []
    for row in reviews:
        try:
            cid = row["connection_id"]
            if not isinstance(cid,str) or not cid or cid in review_ids:
                raise ContractError("reviewed connection IDs must be unique nonempty strings")
            review_ids.add(cid)
            for name in ["reviewed_by","evidence","review_date"]:
                if not isinstance(row[name],str) or not row[name].strip():
                    raise ContractError("reviewed links require reviewer, date and evidence")
            date.fromisoformat(row["review_date"])
            direction = row["direction"]
            if isinstance(direction,bool) or not isinstance(direction,int) or direction not in {-1,0,1}:
                raise ContractError("invalid reviewed link direction")
            bound = row["max_distance_m"]
            if isinstance(bound,bool) or not isinstance(bound,(int,float)) or not math.isfinite(bound) or bound <= 0:
                raise ContractError("reviewed link requires a positive finite distance budget")
            ends = []
            for endpoint in [row["from"],row["to"]]:
                rid,part = endpoint["source_route_id"],endpoint["part_index"]
                if isinstance(rid,bool) or not isinstance(rid,int) or isinstance(part,bool) or not isinstance(part,int):
                    raise ContractError("review endpoint requires integer source IDs")
                segment = lookup[(rid,part)]
                if endpoint["end"] not in {"start","end"}:
                    raise ContractError("review must name a source start or end")
                point = segment.geometry_3d[0 if endpoint["end"] == "start" else -1]
                expected = tuple(endpoint["expected_xyz"])
                if len(expected) != 3 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in expected) or math.dist(point,expected) > 1e-9:
                    raise ContractError("review coordinates no longer match the source")
                ends.append((segment,point))
            (origin,a),(target,b) = ends
            distance = math.dist(a,b)
            if distance == 0 or distance > bound:
                raise ContractError("reviewed connection is zero length or exceeds its distance budget")
            key = "reviewed-"+identifiers.digest(cid)
            connectors[key] = {"a":a,"b":b,"anchor":target.source_route_id,
                "access_route_ids":sorted({origin.source_route_id,target.source_route_id}),
                "parents":sorted([origin.segment_id,target.segment_id]),"direction":direction,
                "operation":"reviewed_endpoint_link","evidence":row["evidence"],
                "reviewed_by":row["reviewed_by"],"review_date":row["review_date"],"connection_id":cid,
                "max_distance_m":bound}
            validated_reviews.append(row)
        except (KeyError,TypeError,ValueError) as error:
            if isinstance(error,ContractError):
                raise
            raise ContractError(f"invalid reviewed connection: {error}") from error
    settings = {**network.settings,"topology_mode":"endpoint_junctions","junction_tolerance_m":float(tolerance_m)}
    version = "net-"+identifiers.digest({"pipeline":identifiers.TOPOLOGY_PIPELINE_VERSION,
        "parent_network_version":network.version,"settings":settings,
        "reviewed_connections":sorted(validated_reviews,key=lambda r:r["connection_id"])})
    result = PreparedNetwork(version,[],[],{},dict(network.source_attributes),{},list(network.issues),
                             settings,network.source_sha256,pipeline_version=identifiers.TOPOLOGY_PIPELINE_VERSION,
                             preparation_stage=STAGE,related_tables=network.related_tables)
    def append(segment,provenance,direction):
        result.segments.append(segment)
        result.provenance[segment.segment_id] = provenance
        u,v = identifiers.node_id(segment.geometry_3d[0]),identifiers.node_id(segment.geometry_3d[-1])
        result.nodes[u],result.nodes[v] = segment.geometry_3d[0],segment.geometry_3d[-1]
        if direction in {0,1}:
            result.edges.append(Edge(identifiers.edge_id(segment.segment_id,False),u,v,segment))
        if direction in {0,-1}:
            result.edges.append(Edge(identifiers.edge_id(segment.segment_id,True),v,u,segment,True))
    split_parents,conservation = 0,[]
    for parent in segments:
        original = network.provenance[parent.segment_id]
        stations = sorted(cuts[parent.segment_id])
        # Float interpolation can represent two very close stations with the
        # same XYZ. Coalesce only adjacent zero-distance numeric boundaries.
        stations = [s for i,s in enumerate(stations) if i == 0 or
                    cuts[parent.segment_id][s] != cuts[parent.segment_id][stations[i-1]] or
                    s-stations[i-1] > 1e-7]
        child_sum = 0.0
        if len(stations) == 2:
            append(replace(parent,network_version=version),dict(original),network.source_attributes[str(parent.source_route_id)]["Direction"])
            child_sum = parent.length_m
        else:
            split_parents += 1
            for start,end in zip(stations,stations[1:]):
                coordinates = [cuts[parent.segment_id][start]]
                coordinates.extend(point for point,station in zip(parent.geometry_3d,cumulative[parent.segment_id]) if start < station < end)
                coordinates.append(cuts[parent.segment_id][end])
                clean = tuple(p for i,p in enumerate(coordinates) if i == 0 or p != coordinates[i-1])
                length = sum(math.dist(a,b) for a,b in zip(clean,clean[1:]))
                sid = "split-"+identifiers.digest({"parent":parent.segment_id,"start_m":start,"end_m":end,"points":clean})
                segment = Segment(version,sid,parent.source_route_id,clean,length,parent.shelter_class)
                provenance = {"operation":"split_source_part","parent_segment_id":parent.segment_id,
                    "source_route_id":parent.source_route_id,"source_fid":original.get("source_fid"),
                    "source_part_index":original["source_part_index"],"source_station_start_m":start,
                    "source_station_end_m":end,"parent_length_m":parent.length_m,"length_3d_m":length}
                append(segment,provenance,network.source_attributes[str(parent.source_route_id)]["Direction"])
                child_sum += length
        if not math.isclose(child_sum,parent.length_m,rel_tol=1e-9,abs_tol=1e-7):
            raise ContractError("internal splitting changed source arc length")
        conservation.append({"parent_segment_id":parent.segment_id,"parent_length_m":parent.length_m,"children_length_m":child_sum})
    for key,link in sorted(connectors.items()):
        sid = "connector-"+key
        length = math.dist(link["a"],link["b"])
        segment = Segment(version,sid,link["anchor"],(link["a"],link["b"]),length,"unknown")
        provenance = {k:v for k,v in link.items() if k not in {"a","b","anchor","direction"}}
        provenance.update({"source_route_id":link["anchor"],"anchor_source_route_id":link["anchor"],
                           "direction_override":link["direction"],"length_3d_m":length,
                           "note":"derived connector; not geometry from the anchor source route"})
        append(segment,provenance,link["direction"])
    # Record nearby endpoint gaps without filling them. This is diagnostic only.
    pending = []
    endpoint_list = sorted(points)
    linked_pairs = {tuple(sorted((v["a"],v["b"]))) for v in connectors.values()}
    for p in endpoint_list:
        for bucket in _buckets((p[0]-.2,p[1]-.2,p[0]+.2,p[1]+.2)):
            for q in sorted(index.get(bucket,())):
                if p >= q:
                    continue
                if (p,q) in linked_pairs or {s.segment_id for s in points[p]} & {s.segment_id for s in points[q]}:
                    continue
                distance = math.dist(p,q)
                if tolerance_m < distance <= .2:
                    pending.append({"from_xyz":p,"to_xyz":q,"distance_3d_m":distance,
                                    "from_source_route_ids":sorted({s.source_route_id for s in points[p]}),
                                    "to_source_route_ids":sorted({s.source_route_id for s in points[q]})})
    result.topology_report = {"parent_network_version":network.version,"automatic_tolerance_m":tolerance_m,
        "structural_checks_passed":True,"field_validation_complete":False,"split_parent_count":split_parents,
        "numerical_connector_count":sum(v["operation"] == "numerical_endpoint_link" for v in connectors.values()),
        "reviewed_connector_count":len(validated_reviews),"connector_length_m":sum(math.dist(v["a"],v["b"]) for v in connectors.values()),
        "compatibility_rejection_count":len(compatibility_rejections),"length_conservation":conservation,
        "pending_endpoint_gaps":pending,"pending_gap_count":len(pending),
        "limitations":["no arbitrary interior-interior crossing connections", "near gaps are not field evidence",
                       "source endpoints sharing exact XYZ retain the source model's connectivity assumption"]}
    return result
