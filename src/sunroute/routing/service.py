"""Fixed-node snapshots: distance selection is independent of optional exposure metrics."""
from dataclasses import dataclass, field, replace
from datetime import datetime
import math
from time import perf_counter

from ..contracts import ContractError, CostProvider, ExposureProvider, ExposureUnavailable, RouteQuery, aware_utc
from ..costs import ExposureWeightedCost
from ..exposure_io import CachedExposure
from ..network.access import HolidayCalendar
from ..network.graph import DirectedMultiGraph
from .endpoints import EndpointUnmatched, resolve_node
from .results import RouteResult, path_fields
from .search import dijkstra
from .metrics import ComparisonMetrics, compare_metrics, exposure_fields


def _timed(timings, name, action):
    started = perf_counter()
    try:
        return action()
    finally:
        timings[name] += (perf_counter() - started) * 1000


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

    def routing_snapshot(self, timestamp, unknown_policy, exposure):
        def eligible(segment_id):
            if exposure is None:
                return False
            record = exposure.get_exposure(network_version=self.graph.network.version,
                                           segment_id=segment_id, timestamp=timestamp)
            if record is None:
                return False
            if (record.segment_id != segment_id or record.network_version != self.graph.network.version
                    or aware_utc(record.timestamp) != aware_utc(timestamp)):
                raise ContractError("exposure identity does not match routing snapshot")
            return record.sun_fraction is not None and record.status not in {"missing", "failed"}

        return self.graph.snapshot(timestamp, calendar=self.calendar, unknown_policy=unknown_policy,
                                   segment_allowed=eligible)

    def route(self, request: RoutingRequest) -> RouteResult:
        return self._route(request)

    def _route(self, request: RoutingRequest, snapshot=None, exposure=None) -> RouteResult:
        started = perf_counter()
        timings = {key: 0.0 for key in ("endpoint_resolution", "snapshot_setup", "search_inclusive", "traceback", "exposure_metrics")}
        exposure = exposure if exposure is not None else self.exposure
        if exposure is not None and not isinstance(exposure, CachedExposure):
            exposure = CachedExposure(exposure)
        initial_seconds = exposure.provider_seconds if exposure else 0.0
        initial_reads = exposure.provider_reads if exposure else 0

        def finish(result):
            return replace(result, timings_ms={**timings, "provider_calls_inclusive": ((exposure.provider_seconds if exposure else 0) - initial_seconds) * 1000,
                                               "total": (perf_counter() - started) * 1000},
                           provider_reads=(exposure.provider_reads if exposure else 0) - initial_reads)
        alpha = 0.0 if request.objective == "shortest" else request.alpha
        metadata = dict(network_version=request.network_version, timestamp=request.timestamp,
                        origin=request.origin, destination=request.destination, objective=request.objective,
                        alpha=alpha, mode=request.mode, unknown_policy=request.unknown_policy)
        try:
            if request.network_version != self.graph.network.version:
                raise ContractError("request network version does not match loaded network")
            origin, destination = _timed(timings, "endpoint_resolution", lambda: (resolve_node(self.graph, request.origin), resolve_node(self.graph, request.destination)))
            if snapshot is None:
                snapshot = _timed(timings, "snapshot_setup", lambda: self.routing_snapshot(request.timestamp, request.unknown_policy, exposure))
            query = RouteQuery(request.network_version, request.timestamp, alpha)
            # Baselines use the shared distance-only adapter even if a provider
            # was injected; alpha>0 may use the partner's CostProvider.
            provider = ExposureWeightedCost(exposure, mode=request.mode) if alpha == 0 or self.provider is None else self.provider
            path = _timed(timings, "search_inclusive", lambda: dijkstra(snapshot, origin, destination, provider, query, evaluation=request.mode == "evaluation"))
            if path is None:
                return finish(RouteResult(status="no_path", message="no path under the selected direction and access policies", **metadata))
            fields = _timed(timings, "traceback", lambda: path_fields(path, snapshot, origin))
            if request.mode == "evaluation" and alpha > 0 and (fields["fallback_edge_ids"] or fields["mock_edge_ids"]):
                raise ExposureUnavailable("evaluation rejects default and mock exposure costs")
            result = RouteResult(status="ok", **metadata, **fields)
            metrics = _timed(timings, "exposure_metrics", lambda: exposure_fields(result, self.graph, exposure))
            return finish(replace(result, **metrics))
        except EndpointUnmatched as error:
            return finish(RouteResult(status="endpoint_unmatched", message=str(error), **metadata))
        except ExposureUnavailable as error:
            return finish(RouteResult(status="exposure_unavailable", message=str(error), **metadata))
        except ContractError as error:
            return finish(RouteResult(status="invalid_input", message=str(error), **metadata))

    def compare(self, request: RoutingRequest):
        started = perf_counter()
        timings = {"snapshot_setup": 0.0, "comparison_metrics": 0.0}

        def finish(*args):
            return ComparisonResult(*args, timings_ms={**timings, "total": (perf_counter() - started) * 1000})

        exposure = CachedExposure(self.exposure) if self.exposure is not None else None
        snapshot = _timed(timings, "snapshot_setup", lambda: self.routing_snapshot(request.timestamp, request.unknown_policy, exposure))
        baseline = self._route(replace(request, objective="shortest"), snapshot, exposure)
        if baseline.status != "ok":
            return finish(baseline.status, request.alpha, request.mode, baseline, None, None, baseline.message)
        candidate = self._route(replace(request, objective="sun_aware"), snapshot, exposure)
        if candidate.status != "ok":
            return finish(candidate.status, request.alpha, request.mode, baseline, candidate, None, candidate.message)
        try:
            metrics = _timed(timings, "comparison_metrics", lambda: compare_metrics(baseline, candidate, request.alpha))
            if request.mode == "evaluation" and metrics.evidence == "incomplete":
                raise ExposureUnavailable("evaluation comparison requires complete exposure on both routes")
            return finish("ok", request.alpha, request.mode, baseline, candidate, metrics)
        except ExposureUnavailable as error:
            return finish("exposure_unavailable", request.alpha, request.mode, baseline, candidate, None, str(error))
        except ContractError as error:
            return finish("invalid_input", request.alpha, request.mode, baseline, candidate, None, str(error))


@dataclass(frozen=True)
class ComparisonResult:
    status: str
    alpha: float
    mode: str
    baseline: RouteResult
    candidate: RouteResult | None
    metrics: ComparisonMetrics | None
    message: str | None = None
    timings_ms: dict[str, float] = field(default_factory=dict)

    def to_dict(self):
        return dict(status=self.status, alpha=self.alpha, mode=self.mode, baseline=self.baseline.to_dict(),
                    candidate=self.candidate.to_dict() if self.candidate else None,
                    metrics=self.metrics.to_dict() if self.metrics else None, message=self.message, timings_ms=self.timings_ms)
