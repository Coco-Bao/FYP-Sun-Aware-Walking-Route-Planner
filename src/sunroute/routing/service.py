"""Fixed-node snapshot service; shortest routing does not call B."""
from dataclasses import dataclass
from datetime import datetime
import math

from ..contracts import ContractError, CostProvider, ExposureUnavailable, RouteQuery, aware_utc
from ..costs import ExposureWeightedCost
from ..network.access import HolidayCalendar
from ..network.graph import DirectedMultiGraph
from .endpoints import EndpointUnmatched, resolve_node
from .results import RouteResult, path_fields
from .search import dijkstra


@dataclass(frozen=True)
class RoutingRequest:
    network_version: str
    origin: str
    destination: str
    timestamp: datetime
    objective: str = "shortest"
    alpha: float = 1.0
    mode: str = "development"
    unknown_policy: str = "exclude"

    def __post_init__(self):
        aware_utc(self.timestamp)
        if any(not isinstance(v, str) or not v.strip() for v in (self.network_version, self.origin, self.destination)):
            raise ContractError("version and endpoints must be nonempty strings")
        if any(not isinstance(v, str) for v in (self.objective, self.mode, self.unknown_policy)) or self.objective not in {"shortest", "sun_aware"} or self.mode not in {"development", "evaluation"} or self.unknown_policy not in {"exclude", "error", "allow"}:
            raise ContractError("unknown routing objective, mode or access policy")
        if isinstance(self.alpha, bool) or not isinstance(self.alpha, (int, float)) or not math.isfinite(self.alpha) or self.alpha < 0:
            raise ContractError("alpha must be finite and nonnegative")


class RoutingService:
    def __init__(self, graph: DirectedMultiGraph, *, cost_provider: CostProvider | None = None,
                 calendar: HolidayCalendar | None = None):
        self.graph, self.provider, self.calendar = graph, cost_provider, calendar

    def route(self, request: RoutingRequest) -> RouteResult:
        alpha = 0.0 if request.objective == "shortest" else request.alpha
        metadata = dict(network_version=request.network_version, timestamp=request.timestamp,
                        origin=request.origin, destination=request.destination, objective=request.objective,
                        alpha=alpha, mode=request.mode, unknown_policy=request.unknown_policy)
        try:
            if request.network_version != self.graph.network.version:
                raise ContractError("request network version does not match loaded network")
            origin = resolve_node(self.graph, request.origin)
            destination = resolve_node(self.graph, request.destination)
            snapshot = self.graph.snapshot(request.timestamp, calendar=self.calendar, unknown_policy=request.unknown_policy)
            query = RouteQuery(request.network_version, request.timestamp, alpha)
            # Baselines use the shared distance-only adapter even if a provider
            # was injected; alpha>0 may use the partner's CostProvider.
            provider = ExposureWeightedCost(mode=request.mode) if alpha == 0 or self.provider is None else self.provider
            path = dijkstra(snapshot, origin, destination, provider, query, evaluation=request.mode == "evaluation")
            if path is None:
                return RouteResult(status="no_path", message="no path under the selected direction and access policies", **metadata)
            fields = path_fields(path, snapshot, origin)
            if request.mode == "evaluation" and alpha > 0 and (fields["fallback_edge_ids"] or fields["mock_edge_ids"]):
                raise ExposureUnavailable("evaluation rejects default and mock exposure costs")
            return RouteResult(status="ok", **metadata, **fields)
        except EndpointUnmatched as error:
            return RouteResult(status="endpoint_unmatched", message=str(error), **metadata)
        except ExposureUnavailable as error:
            return RouteResult(status="exposure_unavailable", message=str(error), **metadata)
        except ContractError as error:
            return RouteResult(status="invalid_input", message=str(error), **metadata)
