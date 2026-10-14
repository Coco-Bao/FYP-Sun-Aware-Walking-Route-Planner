"""Fixed-node snapshots: distance selection is independent of optional exposure metrics."""
from dataclasses import dataclass, replace
from datetime import datetime
import math

from ..contracts import ContractError, CostProvider, ExposureProvider, ExposureUnavailable, RouteQuery, aware_utc
from ..costs import ExposureWeightedCost
from ..exposure_io import CachedExposure
from ..network.access import HolidayCalendar
from ..network.graph import DirectedMultiGraph
from .endpoints import EndpointUnmatched, resolve_node
from .results import RouteResult, path_fields
from .search import dijkstra
from .metrics import ComparisonMetrics, compare_metrics, exposure_fields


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
                 calendar: HolidayCalendar | None = None, exposure_provider: ExposureProvider | None = None):
        self.graph, self.provider, self.calendar, self.exposure = graph, cost_provider, calendar, exposure_provider

    def route(self, request: RoutingRequest) -> RouteResult:
        return self._route(request)

    def _route(self, request: RoutingRequest, snapshot=None, exposure=None) -> RouteResult:
        exposure = exposure if exposure is not None else self.exposure
        if exposure is not None and not isinstance(exposure, CachedExposure):
            exposure = CachedExposure(exposure)
        alpha = 0.0 if request.objective == "shortest" else request.alpha
        metadata = dict(network_version=request.network_version, timestamp=request.timestamp,
                        origin=request.origin, destination=request.destination, objective=request.objective,
                        alpha=alpha, mode=request.mode, unknown_policy=request.unknown_policy)
        try:
            if request.network_version != self.graph.network.version:
                raise ContractError("request network version does not match loaded network")
            origin = resolve_node(self.graph, request.origin)
            destination = resolve_node(self.graph, request.destination)
            snapshot = snapshot or self.graph.snapshot(request.timestamp, calendar=self.calendar, unknown_policy=request.unknown_policy)
            query = RouteQuery(request.network_version, request.timestamp, alpha)
            # Baselines use the shared distance-only adapter even if a provider
            # was injected; alpha>0 may use the partner's CostProvider.
            provider = ExposureWeightedCost(exposure, mode=request.mode) if alpha == 0 or self.provider is None else self.provider
            path = dijkstra(snapshot, origin, destination, provider, query, evaluation=request.mode == "evaluation")
            if path is None:
                return RouteResult(status="no_path", message="no path under the selected direction and access policies", **metadata)
            fields = path_fields(path, snapshot, origin)
            if request.mode == "evaluation" and alpha > 0 and (fields["fallback_edge_ids"] or fields["mock_edge_ids"]):
                raise ExposureUnavailable("evaluation rejects default and mock exposure costs")
            result = RouteResult(status="ok", **metadata, **fields)
            return replace(result, **exposure_fields(result, self.graph, exposure))
        except EndpointUnmatched as error:
            return RouteResult(status="endpoint_unmatched", message=str(error), **metadata)
        except ExposureUnavailable as error:
            return RouteResult(status="exposure_unavailable", message=str(error), **metadata)
        except ContractError as error:
            return RouteResult(status="invalid_input", message=str(error), **metadata)

    def compare(self, request: RoutingRequest):
        snapshot = self.graph.snapshot(request.timestamp, calendar=self.calendar, unknown_policy=request.unknown_policy)
        exposure = CachedExposure(self.exposure) if self.exposure is not None else None
        baseline = self._route(replace(request, objective="shortest"), snapshot, exposure)
        if baseline.status != "ok":
            return ComparisonResult(baseline.status, request.alpha, request.mode, baseline, None, None, baseline.message)
        candidate = self._route(replace(request, objective="sun_aware"), snapshot, exposure)
        if candidate.status != "ok":
            return ComparisonResult(candidate.status, request.alpha, request.mode, baseline, candidate, None, candidate.message)
        try:
            metrics = compare_metrics(baseline, candidate, request.alpha)
            if request.mode == "evaluation" and metrics.evidence == "incomplete":
                raise ExposureUnavailable("evaluation comparison requires complete exposure on both routes")
            return ComparisonResult("ok", request.alpha, request.mode, baseline, candidate, metrics)
        except ExposureUnavailable as error:
            return ComparisonResult("exposure_unavailable", request.alpha, request.mode, baseline, candidate, None, str(error))
        except ContractError as error:
            return ComparisonResult("invalid_input", request.alpha, request.mode, baseline, candidate, None, str(error))


@dataclass(frozen=True)
class ComparisonResult:
    status: str
    alpha: float
    mode: str
    baseline: RouteResult
    candidate: RouteResult | None
    metrics: ComparisonMetrics | None
    message: str | None = None

    def to_dict(self):
        return dict(status=self.status, alpha=self.alpha, mode=self.mode, baseline=self.baseline.to_dict(),
                    candidate=self.candidate.to_dict() if self.candidate else None,
                    metrics=self.metrics.to_dict() if self.metrics else None, message=self.message)
