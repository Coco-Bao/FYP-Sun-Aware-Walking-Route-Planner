"""Dijkstra baseline: positive v1 costs, parallel edges and edge-level traceback."""
from dataclasses import dataclass
import heapq
import math

from ..contracts import ContractError, CostProvider, CostResult, Edge, ExposureUnavailable, RouteQuery, aware_utc
from ..network.graph import GraphSnapshot


@dataclass(frozen=True)
class SearchPath:
    edges: tuple[Edge, ...]
    costs: tuple[CostResult, ...]
    cost_m: float
    settled_nodes: int
    examined_edges: int


def checked_cost(provider: CostProvider, edge: Edge, query: RouteQuery) -> CostResult:
    result = provider.get_cost(edge, query)
    if not isinstance(result, CostResult) or result.edge_id != edge.edge_id:
        raise ContractError("CostProvider returned a wrong edge or result type")
    if isinstance(result.cost_m, bool) or not math.isfinite(result.cost_m) or result.cost_m < edge.segment.length_m:
        raise ContractError("v1 cost must be finite and at least the 3D edge length")
    if isinstance(result.effective_alpha, bool) or not math.isfinite(result.effective_alpha) or result.effective_alpha < 0:
        raise ContractError("effective alpha must be finite and nonnegative")
    if not isinstance(result.source, str) or result.source not in {"distance_only", "default_length", "weighted_exposure", "mock_exposure"}:
        raise ContractError("unknown cost source")
    if result.source in {"distance_only", "default_length"}:
        if result.source == "distance_only" and query.alpha != 0:
            raise ContractError("distance_only is reserved for alpha=0; use explicit development fallback")
        if result.cost_m != edge.segment.length_m or result.effective_alpha != 0 or result.sun_fraction is not None or result.exposure_version is not None:
            raise ContractError("length cost must retain unknown exposure and zero effective alpha")
    else:
        fraction = result.sun_fraction
        if isinstance(fraction, bool) or not isinstance(fraction, (float, int)) or not math.isfinite(fraction) or not 0 <= fraction <= 1 or not isinstance(result.exposure_version, str) or not result.exposure_version.strip():
            raise ContractError("weighted cost requires exposure fraction and version")
        expected = edge.segment.length_m * (1 + query.alpha * fraction)
        if result.effective_alpha != query.alpha or not math.isclose(result.cost_m, expected, rel_tol=1e-12, abs_tol=1e-9):
            raise ContractError("weighted cost disagrees with the v1 formula")
    if query.alpha == 0 and (result.cost_m != edge.segment.length_m or result.source != "distance_only"):
        raise ContractError("alpha=0 requires a distance-only baseline")
    return result


def dijkstra(snapshot: GraphSnapshot, origin: str, destination: str,
             provider: CostProvider, query: RouteQuery, *, evaluation: bool = False) -> SearchPath | None:
    if query.network_version != snapshot.graph.network.version or aware_utc(query.timestamp) != aware_utc(snapshot.when):
        raise ContractError("search graph and cost query must use the same version and instant")
    if origin not in snapshot.graph.nodes or destination not in snapshot.graph.nodes:
        raise ContractError("unknown search endpoint")
    distances = {origin: 0.0}
    previous: dict[str, tuple[Edge, CostResult]] = {}
    queue = [(0.0, origin)]
    settled = set()
    examined = 0
    exposure_version = None
    while queue:
        distance, node = heapq.heappop(queue)
        if node in settled or distance != distances[node]:
            continue
        settled.add(node)
        if node == destination:
            edges, costs = [], []
            cursor = destination
            while cursor != origin:
                edge, cost = previous[cursor]
                edges.append(edge)
                costs.append(cost)
                cursor = edge.from_node
            return SearchPath(tuple(reversed(edges)), tuple(reversed(costs)), distance, len(settled), examined)
        for edge in snapshot.outgoing(node):
            examined += 1
            if edge.to_node in settled:
                continue
            cost = checked_cost(provider, edge, query)
            if evaluation and query.alpha > 0 and cost.source in {"default_length", "mock_exposure"}:
                raise ExposureUnavailable("evaluation rejects default and mock costs on examined edges")
            if cost.exposure_version is not None:
                if exposure_version is not None and exposure_version != cost.exposure_version:
                    raise ContractError("search encountered mixed exposure versions")
                exposure_version = cost.exposure_version
            candidate = distance + cost.cost_m
            if not math.isfinite(candidate):
                raise ContractError("accumulated path cost overflow")
            # Strict improvement avoids cycles; stable outgoing/heap order makes
            # ties reproducible without claiming a unique optimal route.
            if candidate < distances.get(edge.to_node, math.inf):
                distances[edge.to_node] = candidate
                previous[edge.to_node] = edge, cost
                heapq.heappush(queue, (candidate, edge.to_node))
    return None
