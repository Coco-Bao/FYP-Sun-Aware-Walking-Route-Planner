"""Distance-weighted cost with explicit development fallback and strict evaluation."""
from __future__ import annotations

from typing import Literal

from .contracts import (ContractError, CostResult, Edge, ExposureProvider,
                        ExposureUnavailable, RouteQuery, aware_utc)


class ExposureWeightedCost:
    def __init__(self, exposure_provider: ExposureProvider | None = None, *,
                 mode: Literal["development", "evaluation"] = "development"):
        if mode not in {"development", "evaluation"}:
            raise ContractError("mode must be development or evaluation")
        self.provider = exposure_provider
        self.mode = mode

    def _unavailable(self, edge: Edge, reason: str) -> CostResult:
        if self.mode == "evaluation":
            raise ExposureUnavailable(f"{edge.segment.segment_id}: {reason}")
        return CostResult(edge.edge_id, edge.segment.length_m, "default_length", 0.0,
                          None, None, reason)

    def get_cost(self, edge: Edge, query: RouteQuery) -> CostResult:
        segment = edge.segment
        if segment.network_version != query.network_version:
            raise ContractError("edge and query use different network versions")
        if query.alpha == 0:
            # Baseline routing must not depend on B's readiness. Exposure metrics
            # for the chosen baseline route can be calculated separately later.
            return CostResult(edge.edge_id, segment.length_m, "distance_only", 0.0, None, None)
        if self.provider is None:
            return self._unavailable(edge, "provider_not_connected")
        try:
            record = self.provider.get_exposure(network_version=query.network_version,
                                               segment_id=segment.segment_id,
                                               timestamp=query.timestamp)
        except (NotImplementedError, ExposureUnavailable) as error:
            return self._unavailable(edge, f"provider_not_ready:{type(error).__name__}")
        if record is None:
            return self._unavailable(edge, "record_missing")
        # Validate identity before availability. An incompatible table is a bug,
        # not an acceptable reason to silently use a different network's data.
        if record.network_version != query.network_version or record.segment_id != segment.segment_id:
            raise ContractError("exposure identity does not match the requested segment")
        if aware_utc(record.timestamp) != aware_utc(query.timestamp):
            raise ContractError("exposure timestamp does not match the requested snapshot")
        if record.status in {"missing", "failed"}:
            return self._unavailable(edge, f"exposure_{record.status}")
        if record.status == "mock" and self.mode == "evaluation":
            raise ContractError("mock exposure is forbidden in evaluation mode")
        fraction = record.sun_fraction
        if fraction is None:
            raise ContractError("available exposure must contain sun_fraction")
        cost = segment.length_m * (1 + query.alpha * fraction)
        source = "mock_exposure" if record.status == "mock" else "weighted_exposure"
        return CostResult(edge.edge_id, cost, source, query.alpha, fraction, record.exposure_version)
