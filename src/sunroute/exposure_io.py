"""Strict, immutable v1 exposure snapshots; no time interpolation or ID migration."""
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from types import MappingProxyType
from time import perf_counter
from typing import Mapping

from .contracts import ContractError, ExposureRecord, ExposureUnavailable, INTERFACE_VERSION, aware_utc


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _constant(value):
    raise ContractError(f"nonfinite JSON constant: {value}")


@dataclass(frozen=True)
class ExposureSnapshot:
    network_version: str
    exposure_version: str
    timestamp: datetime
    records: Mapping[str, ExposureRecord]
    known_segment_ids: frozenset[str]

    def __post_init__(self):
        aware_utc(self.timestamp)
        if any(not isinstance(v, str) or not v.strip() for v in (self.network_version, self.exposure_version)):
            raise ContractError("snapshot versions must be nonempty strings")
        known = frozenset(self.known_segment_ids)
        if any(not isinstance(sid, str) or not sid.strip() for sid in known):
            raise ContractError("known segment IDs must be nonempty strings")
        records = dict(self.records)
        for sid, record in records.items():
            if sid not in known or not isinstance(record, ExposureRecord) or record.segment_id != sid or record.network_version != self.network_version or record.exposure_version != self.exposure_version or aware_utc(record.timestamp) != aware_utc(self.timestamp):
                raise ContractError("snapshot record identity mismatch")
        object.__setattr__(self, "records", MappingProxyType(records))
        object.__setattr__(self, "known_segment_ids", known)

    def get_exposure(self, *, network_version: str, segment_id: str, timestamp: datetime) -> ExposureRecord | None:
        if network_version != self.network_version or aware_utc(timestamp) != aware_utc(self.timestamp):
            raise ContractError("snapshot network version or instant mismatch")
        if segment_id not in self.known_segment_ids:
            raise ContractError("segment is not part of the snapshot network")
        return self.records.get(segment_id)

    def require_evaluation_ready(self):
        if any(record.status == "mock" for record in self.records.values()):
            raise ContractError("mock exposure is forbidden in evaluation snapshots")
        if set(self.records) != set(self.known_segment_ids) or any(record.status in {"missing", "failed"} for record in self.records.values()):
            raise ExposureUnavailable("evaluation snapshot requires usable records for every network segment")

    def coverage(self) -> dict:
        counts = {status: 0 for status in ("computed", "confirmed_covered", "mock", "missing", "failed")}
        for record in self.records.values():
            counts[record.status] += 1
        return dict(network_segments=len(self.known_segment_ids), records=len(self.records),
                    omitted_segments=len(self.known_segment_ids - self.records.keys()), statuses=counts)


class CachedExposure:
    """Per-request reads, shared by both searches and metrics; never a global cache."""
    def __init__(self, provider):
        self.provider = provider
        self.records = {}
        self.provider_seconds = 0.0
        self.provider_reads = 0

    def get_exposure(self, *, network_version, segment_id, timestamp):
        key = (network_version, segment_id, aware_utc(timestamp))
        if key not in self.records:
            started = perf_counter()
            self.provider_reads += 1
            try:
                self.records[key] = self.provider.get_exposure(network_version=network_version, segment_id=segment_id, timestamp=timestamp)
            except (NotImplementedError, ExposureUnavailable):
                self.records[key] = None
            finally:
                self.provider_seconds += perf_counter() - started
            record = self.records[key]
            if record is not None and not isinstance(record, ExposureRecord):
                raise ContractError("ExposureProvider must return ExposureRecord or None")
        return self.records[key]


def load_snapshot(path: Path, *, network_version: str, segment_ids, timestamp: datetime,
                  mode: str = "development") -> ExposureSnapshot:
    if mode not in {"development", "evaluation"}:
        raise ContractError("snapshot mode must be development or evaluation")
    try:
        root = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_object, parse_constant=_constant)
        if not isinstance(root, dict):
            raise ContractError("exposure package must be an object")
        data = root.get("exposure", root)
        required = {"interface_version", "network_version", "exposure_version", "timestamp", "records"}
        if not isinstance(data, dict) or set(data) != required:
            raise ContractError("exposure envelope requires exactly the v1 fields")
        if data["interface_version"] != INTERFACE_VERSION or data["network_version"] != network_version:
            raise ContractError("exposure interface or network version mismatch")
        instant = datetime.fromisoformat(data["timestamp"])
        if aware_utc(instant) != aware_utc(timestamp):
            raise ContractError("exposure does not match the requested instant")
        if not isinstance(data["records"], list):
            raise ContractError("exposure records must be an array")
        records = {}
        for row in data["records"]:
            if not isinstance(row, dict) or set(row) != {"segment_id", "status", "sun_fraction"}:
                raise ContractError("record requires exactly segment_id, status and sun_fraction")
            sid, status, fraction = row["segment_id"], row["status"], row["sun_fraction"]
            if not isinstance(sid, str) or not sid.strip() or sid in records or not isinstance(status, str):
                raise ContractError("invalid or duplicate exposure segment ID/status")
            if fraction is not None and (isinstance(fraction, bool) or not isinstance(fraction, (float, int))):
                raise ContractError("sun_fraction must be numeric or null, never boolean")
            records[sid] = ExposureRecord(network_version, data["exposure_version"], sid, instant, status, fraction)
        snapshot = ExposureSnapshot(network_version, data["exposure_version"], instant, records, frozenset(segment_ids))
        if mode == "evaluation":
            snapshot.require_evaluation_ready()
        return snapshot
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        if isinstance(error, ContractError):
            raise
        raise ContractError(f"invalid exposure snapshot: {error}") from error
