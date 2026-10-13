"""Validated configuration; data and output locations are supplied by the caller."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path

from .contracts import ContractError


@dataclass(frozen=True)
class PrepareConfig:
    bbox_wgs84: tuple[float, float, float, float]
    routing_buffer_m: float = 250.0
    pedestrian_gdb: str = "3D_Pedestrian_Network_FGDB/3DPN_P2.gdb"
    route_layer: str = "PedestrianRoute"
    topology_mode: str = "source_parts"
    junction_tolerance_m: float = 0.001

    def __post_init__(self):
        if len(self.bbox_wgs84) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in self.bbox_wgs84):
            raise ContractError("bbox_wgs84 requires four finite numbers: west, south, east, north")
        west, south, east, north = self.bbox_wgs84
        if not (-180 <= west < east <= 180 and -90 < south < north < 90):
            raise ContractError("invalid WGS84 rectangle")
        if isinstance(self.routing_buffer_m, bool) or not isinstance(self.routing_buffer_m, (int, float)) or not math.isfinite(self.routing_buffer_m) or self.routing_buffer_m < 0:
            raise ContractError("routing_buffer_m must be finite and nonnegative")
        if not isinstance(self.pedestrian_gdb, str):
            raise ContractError("pedestrian_gdb must be a relative path string")
        relative = Path(self.pedestrian_gdb)
        if not self.pedestrian_gdb or relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ContractError("pedestrian_gdb must be a relative path within the data root")
        if not isinstance(self.route_layer, str) or not self.route_layer:
            raise ContractError("route_layer must be nonempty")
        if self.topology_mode not in {"source_parts", "endpoint_junctions"}:
            raise ContractError("topology_mode must be source_parts or endpoint_junctions")
        if isinstance(self.junction_tolerance_m, bool) or not isinstance(self.junction_tolerance_m,(int,float)) or not math.isfinite(self.junction_tolerance_m) or not 0 <= self.junction_tolerance_m <= 0.001:
            raise ContractError("automatic junction tolerance must be between 0 and 0.001 m; larger gaps need reviewed connections")

    @classmethod
    def load(cls, path: Path) -> PrepareConfig:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ContractError(f"cannot load configuration: {error}") from error
        if not isinstance(data, dict) or set(data) - {"bbox_wgs84", "routing_buffer_m", "pedestrian_gdb", "route_layer", "topology_mode", "junction_tolerance_m"}:
            raise ContractError("configuration must be an object containing only known fields")
        if not isinstance(data.get("bbox_wgs84"), list):
            raise ContractError("configuration requires bbox_wgs84 as an array")
        return cls(**{**data, "bbox_wgs84": tuple(data["bbox_wgs84"])})

    def settings(self) -> dict:
        return {"bbox_wgs84": list(self.bbox_wgs84), "routing_buffer_m": float(self.routing_buffer_m),
                "pedestrian_gdb": self.pedestrian_gdb.replace("\\", "/"), "route_layer": self.route_layer,
                "topology_mode":self.topology_mode, "junction_tolerance_m":float(self.junction_tolerance_m)}

    def source_path(self, data_root: Path) -> Path:
        root = data_root.resolve()
        source = (root / self.pedestrian_gdb).resolve()
        if not source.is_relative_to(root):
            raise ContractError("source database must stay inside the data root")
        return source
