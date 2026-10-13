"""A/B contract v1: physical segments carry exposure; directed edges carry routing."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Literal, Protocol

INTERFACE_VERSION = "1.0"
Point3D = tuple[float, float, float]
ExposureStatus = Literal["computed", "confirmed_covered", "mock", "missing", "failed"]


class ContractError(ValueError):
    """Invalid input or incompatible data. Must not be silently replaced by a stub."""


class ExposureUnavailable(RuntimeError):
    """Exposure is not ready for this segment and snapshot."""


def aware_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ContractError("timestamp must include a timezone")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Segment:
    """Physical subsegment in canonical source geometry order, EPSG:2326 XY / HKPD Z.

    Building attribute height datum must be verified before actual shadow evaluation.
    length_m is the 3D arc length. This object does not assert real-world connectivity.
    """
    network_version: str
    segment_id: str
    source_route_id: int
    geometry_3d: tuple[Point3D, ...]
    length_m: float
    shelter_class: Literal["candidate_covered", "uncovered", "unknown", "confirmed_covered"] = "unknown"

    def __post_init__(self):
        if not self.network_version or not self.segment_id:
            raise ContractError("network_version and segment_id must be nonempty")
        if len(self.geometry_3d) < 2 or any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in self.geometry_3d):
            raise ContractError("geometry_3d must contain at least two finite XYZ points")
        if not math.isfinite(self.length_m) or self.length_m <= 0:
            raise ContractError("length_m must be finite and positive")
        actual = sum(math.dist(a, b) for a, b in zip(self.geometry_3d, self.geometry_3d[1:]))
        if not math.isclose(actual, self.length_m, rel_tol=1e-6, abs_tol=1e-4):
            raise ContractError("length_m must match 3D arc length")
        if self.shelter_class not in {"candidate_covered", "uncovered", "unknown", "confirmed_covered"}:
            raise ContractError("unknown shelter_class")


@dataclass(frozen=True)
class Edge:
    edge_id: str
    from_node: str
    to_node: str
    segment: Segment
    reversed: bool = False

    def __post_init__(self):
        if not self.edge_id or not self.from_node or not self.to_node:
            raise ContractError("directed edge identifiers must be nonempty")


@dataclass(frozen=True)
class RouteQuery:
    network_version: str
    timestamp: datetime
    alpha: float = 1.0

    def __post_init__(self):
        aware_utc(self.timestamp)
        if not self.network_version:
            raise ContractError("network_version must be nonempty")
        if not math.isfinite(self.alpha) or self.alpha < 0:
            raise ContractError("alpha must be finite and nonnegative")


@dataclass(frozen=True)
class ExposureRecord:
    network_version: str
    exposure_version: str
    segment_id: str
    timestamp: datetime
    status: ExposureStatus
    sun_fraction: float | None

    def __post_init__(self):
        aware_utc(self.timestamp)
        if not all([self.network_version, self.exposure_version, self.segment_id]):
            raise ContractError("exposure identifiers and versions must be nonempty")
        if self.status not in {"computed", "confirmed_covered", "mock", "missing", "failed"}:
            raise ContractError("unknown exposure status")
        available = self.status in {"computed", "confirmed_covered", "mock"}
        if available:
            if self.sun_fraction is None or not math.isfinite(self.sun_fraction) or not 0 <= self.sun_fraction <= 1:
                raise ContractError("available exposure requires sun_fraction in [0, 1]")
        elif self.sun_fraction is not None:
            raise ContractError("missing/failed exposure must use sun_fraction=None")
        if self.status == "confirmed_covered" and self.sun_fraction != 0:
            raise ContractError("confirmed_covered must have sun_fraction=0")


@dataclass(frozen=True)
class CostResult:
    edge_id: str
    cost_m: float
    source: Literal["distance_only", "default_length", "weighted_exposure", "mock_exposure"]
    effective_alpha: float
    sun_fraction: float | None
    exposure_version: str | None
    reason: str | None = None

    def __post_init__(self):
        if not self.edge_id or not math.isfinite(self.cost_m) or self.cost_m < 0:
            raise ContractError("cost must have an edge_id and a finite nonnegative value")
        if not math.isfinite(self.effective_alpha) or self.effective_alpha < 0:
            raise ContractError("effective_alpha must be finite and nonnegative")


class ExposureProvider(Protocol):
    def get_exposure(self, *, network_version: str, segment_id: str,
                     timestamp: datetime) -> ExposureRecord | None:
        """Return exactly the requested snapshot, or None if it is not available."""
        ...


class CostProvider(Protocol):
    def get_cost(self, edge: Edge, query: RouteQuery) -> CostResult:
        ...
