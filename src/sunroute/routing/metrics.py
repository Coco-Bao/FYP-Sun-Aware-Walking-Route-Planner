"""3D-length exposure accounting and comparisons with explicit incomplete data."""
from dataclasses import asdict, dataclass
import math

from ..contracts import ContractError, ExposureProvider, ExposureRecord, ExposureUnavailable, aware_utc
from .results import RouteResult


def exposure_fields(result: RouteResult, graph, provider: ExposureProvider | None) -> dict:
    known = []
    sunlit = []
    missing = []
    mock = []
    versions = set()
    cache = {}
    for position, eid in enumerate(result.edge_ids):
        edge = graph.edges[eid]
        sid = edge.segment.segment_id
        if sid not in cache:
            try:
                record = provider.get_exposure(network_version=result.network_version, segment_id=sid, timestamp=result.timestamp) if provider else None
            except (NotImplementedError, ExposureUnavailable):
                record = None
            if record is not None:
                if not isinstance(record, ExposureRecord) or record.network_version != result.network_version or record.segment_id != sid or aware_utc(record.timestamp) != aware_utc(result.timestamp):
                    raise ContractError("metric exposure identity does not match route")
                versions.add(record.exposure_version)
                if record.status == "mock" and result.mode == "evaluation":
                    raise ContractError("evaluation metrics reject mock exposure")
            cache[sid] = record
        record = cache[sid]
        if record is None or record.status in {"missing", "failed"}:
            missing.append(eid)
            continue
        if record.status == "mock":
            mock.append(eid)
        if isinstance(record.sun_fraction, bool):
            raise ContractError("metric sun_fraction cannot be boolean")
        if result.cost_sources[position] in {"weighted_exposure", "mock_exposure"}:
            expected = edge.segment.length_m * (1 + result.alpha * record.sun_fraction)
            if not math.isclose(result.edge_costs_m[position], expected, rel_tol=1e-12, abs_tol=1e-9):
                raise ContractError("cost provider and metric snapshot fractions disagree")
        known.append(edge.segment.length_m)
        sunlit.append(edge.segment.length_m * record.sun_fraction)
    if len(versions) > 1 or (result.exposure_version is not None and versions and versions != {result.exposure_version}):
        raise ContractError("route costs and metrics must use one exposure version")
    status = "empty" if not result.edge_ids else "unavailable" if not known else "partial" if missing else "mock" if mock else "complete"
    total = None if missing else math.fsum(sunlit)
    if total is not None and result.cost_sources and all(source in {"weighted_exposure", "mock_exposure"} for source in result.cost_sources):
        if not math.isclose(result.cost_m, result.distance_m + result.alpha * total, rel_tol=1e-12, abs_tol=1e-8):
            raise ContractError("cost provider and metric snapshot fractions disagree")
    warnings = [w for w in result.warnings if w != "exposure_metrics_pending"]
    if missing:
        warnings.append("exposure_incomplete")
    if mock:
        warnings.append("mock_metrics_for_testing")
    return dict(sunlit_distance_m=total, known_sunlit_distance_m=math.fsum(sunlit),
                exposure_known_distance_m=math.fsum(known), exposure_status=status,
                exposure_missing_edge_ids=tuple(missing), exposure_mock_edge_ids=tuple(mock),
                exposure_version=next(iter(versions), result.exposure_version), warnings=tuple(warnings))


@dataclass(frozen=True)
class ComparisonMetrics:
    detour_distance_m: float
    detour_ratio: float | None
    sunlit_reduction_m: float | None
    sunlit_reduction_ratio: float | None
    weighted_cost_change_m: float | None
    evidence: str
    evaluation_eligible: bool

    def to_dict(self):
        return asdict(self)


def compare_metrics(baseline: RouteResult, candidate: RouteResult, alpha: float) -> ComparisonMetrics:
    if isinstance(alpha, bool) or not isinstance(alpha, (float, int)) or not math.isfinite(alpha) or alpha < 0:
        raise ContractError("comparison alpha must be finite and nonnegative")
    if baseline.status != "ok" or candidate.status != "ok":
        raise ContractError("comparison requires successful routes")
    if (baseline.network_version, baseline.origin, baseline.destination, aware_utc(baseline.timestamp), baseline.unknown_policy) != (candidate.network_version, candidate.origin, candidate.destination, aware_utc(candidate.timestamp), candidate.unknown_policy):
        raise ContractError("comparison requires identical OD, version, instant and access policy")
    if baseline.exposure_version is not None and candidate.exposure_version is not None and baseline.exposure_version != candidate.exposure_version:
        raise ContractError("comparison requires one exposure snapshot")
    complete = baseline.sunlit_distance_m is not None and candidate.sunlit_distance_m is not None
    mock = bool(baseline.exposure_mock_edge_ids or candidate.exposure_mock_edge_ids)
    evidence = "incomplete" if not complete else "mock" if mock else "empty" if not baseline.edge_ids and not candidate.edge_ids else "computed"
    reduction = baseline.sunlit_distance_m - candidate.sunlit_distance_m if complete else None
    cost_change = (candidate.distance_m + alpha * candidate.sunlit_distance_m) - (baseline.distance_m + alpha * baseline.sunlit_distance_m) if complete else None
    eligible = evidence == "computed" and not (baseline.fallback_edge_ids or candidate.fallback_edge_ids or baseline.mock_edge_ids or candidate.mock_edge_ids or baseline.unknown_access_edge_ids or candidate.unknown_access_edge_ids)
    detour = candidate.distance_m - baseline.distance_m
    detour_ratio = candidate.distance_m / baseline.distance_m - 1 if baseline.distance_m > 0 else None
    reduction_ratio = reduction / baseline.sunlit_distance_m if complete and baseline.sunlit_distance_m > 0 else None
    if any(value is not None and not math.isfinite(value) for value in (detour, detour_ratio, reduction, reduction_ratio, cost_change)):
        raise ContractError("comparison metric overflow")
    return ComparisonMetrics(detour, detour_ratio, reduction, reduction_ratio, cost_change, evidence, eligible)
