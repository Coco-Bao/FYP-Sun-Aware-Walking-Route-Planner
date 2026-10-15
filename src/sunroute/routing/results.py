"""Serializable route results in native EPSG:2326 XY / EPSG:5738 Z."""
from dataclasses import asdict, dataclass, field
from datetime import datetime
import math

from ..contracts import ContractError, Point3D
from ..network.graph import GraphSnapshot
from .search import SearchPath


@dataclass(frozen=True)
class RouteResult:
    status: str
    network_version: str
    timestamp: datetime
    origin: str
    destination: str
    objective: str
    alpha: float
    mode: str
    unknown_policy: str
    message: str | None = None
    node_ids: tuple[str, ...] = ()
    edge_ids: tuple[str, ...] = ()
    geometry_3d: tuple[Point3D, ...] = ()
    distance_m: float | None = None
    cost_m: float | None = None
    sunlit_distance_m: float | None = None
    known_sunlit_distance_m: float | None = None
    exposure_known_distance_m: float | None = None
    exposure_status: str = "unavailable"
    exposure_missing_edge_ids: tuple[str, ...] = ()
    exposure_mock_edge_ids: tuple[str, ...] = ()
    exposure_version: str | None = None
    cost_sources: tuple[str, ...] = ()
    edge_costs_m: tuple[float, ...] = ()
    cost_reasons: tuple[tuple[str, str | None], ...] = ()
    fallback_edge_ids: tuple[str, ...] = ()
    mock_edge_ids: tuple[str, ...] = ()
    unknown_access_edge_ids: tuple[str, ...] = ()
    access_reasons: tuple[tuple[str, tuple[str, ...]], ...] = ()
    warnings: tuple[str, ...] = ()
    settled_nodes: int = 0
    examined_edges: int = 0
    timings_ms: dict[str, float] = field(default_factory=dict)
    provider_reads: int = 0

    def to_dict(self) -> dict:
        result = asdict(self)
        result["timestamp"] = self.timestamp.isoformat()
        result.update(horizontal_crs="EPSG:2326", vertical_crs="EPSG:5738", length_metric="3d_arc_length_m")
        return result


def path_fields(path: SearchPath, snapshot: GraphSnapshot, origin: str) -> dict:
    nodes = [origin]
    points = [snapshot.graph.nodes[origin]]
    access = []
    unknown = []
    for edge in path.edges:
        geometry = tuple(reversed(edge.segment.geometry_3d)) if edge.reversed else edge.segment.geometry_3d
        if nodes[-1] != edge.from_node or points[-1] != geometry[0]:
            raise ContractError("traceback contains a discontinuous route")
        nodes.append(edge.to_node)
        points.extend(geometry[1:])
        decision = snapshot.edge_access(edge)
        if not decision.allowed:
            raise ContractError("traceback includes a prohibited edge")
        access.append((edge.edge_id, decision.reasons))
        if decision.status == "unknown":
            unknown.append(edge.edge_id)
    length = math.fsum(edge.segment.length_m for edge in path.edges)
    cost = math.fsum(c.cost_m for c in path.costs)
    if not math.isclose(cost, path.cost_m, rel_tol=1e-12, abs_tol=1e-8):
        raise ContractError("traceback cost disagrees with search distance")
    fallback = tuple(c.edge_id for c in path.costs if c.source == "default_length")
    mock = tuple(c.edge_id for c in path.costs if c.source == "mock_exposure")
    versions = {c.exposure_version for c in path.costs if c.exposure_version is not None}
    if len(versions) > 1:
        raise ContractError("route contains mixed exposure versions")
    warnings = ["snapshot_only", "field_validation_pending", "exposure_metrics_pending"]
    if fallback:
        warnings.append("development_length_fallback")
    if mock:
        warnings.append("mock_exposure_for_testing")
    if unknown:
        warnings.append("unknown_access_allowed")
    return dict(node_ids=tuple(nodes), edge_ids=tuple(e.edge_id for e in path.edges),
                geometry_3d=tuple(points), distance_m=length, cost_m=cost,
                exposure_version=next(iter(versions), None), cost_sources=tuple(c.source for c in path.costs),
                edge_costs_m=tuple(c.cost_m for c in path.costs),
                cost_reasons=tuple((c.edge_id, c.reason) for c in path.costs),
                fallback_edge_ids=fallback, mock_edge_ids=mock, unknown_access_edge_ids=tuple(unknown),
                access_reasons=tuple(access), warnings=tuple(warnings),
                settled_nodes=path.settled_nodes, examined_edges=path.examined_edges)
