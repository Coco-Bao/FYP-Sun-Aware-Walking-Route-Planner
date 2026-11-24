"""Named places and source-related graph access points, without 2D snapping."""
from dataclasses import dataclass
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median
import unicodedata

from .contracts import ContractError
from .routing.endpoints import EndpointUnmatched
from .name_variants import TO_SIMPLIFIED

_HAN = TO_SIMPLIFIED
# Fallback display names for the pilot area. Source-provided English takes precedence.
_ENGLISH_PLACE_NAMES = json.loads(Path(__file__).with_name("english_place_names.json").read_text(encoding="utf-8"))
_CHINESE_PLACE_NAMES = {
    name.casefold(): label for name, label in json.loads(
        Path(__file__).with_name("chinese_place_names.json").read_text(encoding="utf-8")
    ).items()
}
_HAN_TEXT = re.compile(r"[㐀-鿿]")


def english_place_name(name, source_name=""):
    name = (name or "").strip()
    return (source_name or "").strip() or _ENGLISH_PLACE_NAMES.get(name, "") or (
        "" if _HAN_TEXT.search(name) else name
    )


def chinese_place_name(name, english=""):
    name = (name or "").strip()
    if _HAN_TEXT.search(name):
        return name
    for candidate in (english, name):
        translated = _CHINESE_PLACE_NAMES.get((candidate or "").strip().casefold())
        if translated:
            return translated
    return name


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).translate(_HAN).casefold() if c.isalnum())


def _text(row, *keys):
    return next((row[k].strip() for k in keys if isinstance(row.get(k), str) and row[k].strip()), "")


@dataclass(frozen=True)
class Place:
    place_id: str
    name: str
    name_en: str
    kind: str
    aliases: tuple[str, ...]
    point_3d: tuple
    importance: int
    route_ids: frozenset
    node_ids: tuple


class PlaceCatalog:
    def __init__(self, graph, *, artificial_geometry=False):
        self.graph = graph
        network = graph.network
        self.incident = {nid: set() for nid in graph.nodes}
        self.incoming = {nid: [] for nid in graph.nodes}
        self.route_nodes = {}
        for edge in graph.edges.values():
            self.incoming[edge.to_node].append(edge)
            if network.provenance[edge.segment.segment_id].get("operation") in {"numerical_endpoint_link", "reviewed_endpoint_link"}:
                continue
            rid = edge.segment.source_route_id
            for nid in (edge.from_node, edge.to_node):
                self.incident[nid].add(rid)
                self.route_nodes.setdefault(rid, set()).add(nid)
        self.floors = {str(int(r["FloorID"])): _text(r, "ChineseName", "EnglishName") for r in network.related_tables.get("PedRouteRelFloorPoly", [])}
        self.floor_names = {str(int(r["FloorID"])): r for r in network.related_tables.get("PedRouteRelFloorPoly", [])}
        groups = []
        for table, field, kind, priority in (("PedRouteRelTerminalPoly", "TerminalID", "station", 100),
                ("PedRouteRelSitePoly", "SiteID", "site", 75), ("PedRouteRelBldgPoly", "BuildingID", "building", 50)):
            for row in network.related_tables.get(table, []):
                name, en = _text(row, "ChineseName", "EnglishName"), _text(row, "EnglishName")
                if not name: continue
                source_id = int(row[field])
                fields = ("BuildingID_1", "BuildingID_2") if field == "BuildingID" else (field,)
                routes = {rid for rid in self.route_nodes if any(network.source_attributes[str(rid)].get(key) == source_id for key in fields)}
                actual_kind = "transport" if field == "TerminalID" and row.get("TerminalType", "MST") != "MST" else kind
                actual_priority = 65 if actual_kind == "transport" else priority
                if routes: groups.append([f"{kind}:{source_id}", name, en, actual_kind, actual_priority, routes, [name, en]])
        streets = {}
        for rid in self.route_nodes:
            attrs = network.source_attributes[str(rid)]
            name, en = _text(attrs, "StreetNameTC", "StreetNameEN"), _text(attrs, "StreetNameEN")
            if name:
                key = normalized(en or name)
                group = streets.setdefault(key, ["street:" + hashlib.sha256(key.encode()).hexdigest()[:14], name, en, "street", 25, set(), [name, en]])
                group[5].add(rid)
        groups.extend(streets.values())
        # Group connected source routes into selectable facilities, keeping Z-aware
        # graph nodes: crossing bridges at different levels are not merged.
        for feature_type, kind, tc, en in ((2, "footbridge", "天橋", "Footbridge"),
                                           (4, "subway", "地下通道", "Pedestrian subway")):
            routes = {rid for rid in self.route_nodes
                      if network.source_attributes[str(rid)].get("FeatureType") == feature_type}
            by_node = {}
            for rid in routes:
                for nid in self.route_nodes[rid]: by_node.setdefault(nid, set()).add(rid)
            while routes:
                seed = min(routes); routes.remove(seed); component = {seed}; pending = [seed]
                while pending:
                    for nid in self.route_nodes[pending.pop()]:
                        neighbours = by_node[nid] & routes
                        routes.difference_update(neighbours); component.update(neighbours); pending.extend(neighbours)
                attrs = network.source_attributes[str(seed)]
                street = _text(attrs, "StreetNameTC", "StreetNameEN")
                street_en = _text(attrs, "StreetNameEN")
                name = _text(attrs, "AliasNameTC") or f"{street} {tc}".strip()
                name_en = _text(attrs, "AliasNameEN") or f"{street_en} {en}".strip()
                groups.append([f"{kind}:{seed}", name, name_en, kind, 68,
                               component, [name, name_en]])
        # Same-named building/site records describing the same related routes
        # are one user-facing place, rather than two indistinguishable suggestions.
        removed = set()
        for a in groups:
            if a[3] != "site": continue
            for b in groups:
                if b[3] == "building" and normalized(a[2] or a[1]) == normalized(b[2] or b[1]) and a[5] & b[5]:
                    a[5].update(b[5]); removed.add(b[0])
        self.places = {}
        self.entries = {}
        for pid, name, en, kind, priority, routes, aliases in groups:
            if pid in removed: continue
            en = english_place_name(name, en)
            name = chinese_place_name(name, en)
            aliases.extend(label for label in (name, en) if label and label not in aliases)
            token = normalized(en)
            if kind == "site" and token == "internationalfinancecentre":
                aliases.extend(["IFC", "国际金融中心", "國際金融中心"])
                priority = 110
            elif "ifcmall" in token:
                aliases.extend(["IFC Mall", "IFC商场", "IFC商場"])
            elif token == "oneinternationalfinancecentre": aliases.extend(["IFC 1", "IFC一期"])
            elif token == "twointernationalfinancecentre": aliases.extend(["IFC 2", "IFC二期"])
            if token == "hongkongstation": priority = 108
            elif token == "centralstation": priority = 106
            elif token == "exchangesquare": priority = 95
            nids = set().union(*(self.route_nodes[rid] for rid in routes))
            points = [graph.nodes[nid] for nid in nids]
            anchor = tuple(median(p[i] for p in points) for i in range(3))
            place = Place(pid, name, en, kind, tuple(a for a in aliases if a), anchor, priority, frozenset(routes), tuple(sorted(nids)))
            self.places[pid] = place
            self.entries[pid] = tuple(sorted(nids, key=lambda nid: self._rank(place, nid)))
        if not self.places and artificial_geometry:
            for index, nid in enumerate(sorted(graph.nodes)):
                pid, name = f"demo:{index}", f"示例地点 {chr(65 + index)}"
                self.places[pid] = Place(pid, name, f"Demo place {chr(65 + index)}", "site", (name, f"demo {chr(65 + index)}", f"Demo place {chr(65 + index)}"),
                                        graph.nodes[nid], 80, frozenset(self.incident[nid]), (nid,))
                self.entries[pid] = (nid,)
        self.node_places = {nid: [] for nid in graph.nodes}
        for place in self.places.values():
            for nid in place.node_ids: self.node_places[nid].append(place.place_id)

    def _rank(self, place, nid):
        linked = self.incident[nid] & place.route_ids
        boundary = bool(self.incident[nid] - place.route_ids)
        ordinary = any(self.graph.network.source_attributes[str(rid)].get("FeatureType") not in {8,9,10,11,12,13} for rid in linked)
        point = self.graph.nodes[nid]
        return (not boundary, not ordinary, math.dist(point[:2], place.point_3d[:2]), abs(point[2] - place.point_3d[2]), nid)

    def public(self, place):
        terminal_type = next((row.get("TerminalType") for row in self.graph.network.related_tables.get("PedRouteRelTerminalPoly", [])
                              if place.place_id == f"station:{int(row['TerminalID'])}"), None)
        return dict(place_id=place.place_id, name=place.name, name_en=place.name_en, kind=place.kind,
                    point_3d=place.point_3d, importance=place.importance, terminal_type=terminal_type)

    def search(self, query, limit=12):
        if not isinstance(query, str) or len(query) > 100 or type(limit) is not int or not 1 <= limit <= 30:
            raise ContractError("invalid place search query or limit")
        q = normalized(query)
        hits = []
        for place in self.places.values():
            values = [normalized(a) for a in place.aliases]
            score = 0 if q in values else 1 if any(a.startswith(q) for a in values) else 2 if any(q in a for a in values) else None
            if score is not None:
                hits.append((score, -place.importance, place.name, place.place_id))
        hits.sort()
        return [{**self.public(self.places[pid]), "exact_match": bool(q) and score == 0} for score, _, _, pid in hits[:limit]]

    def entry(self, place, nid):
        attrs = self.graph.network.source_attributes
        routes = sorted(self.incident[nid] & place.route_ids)
        labels, details = [], []
        for rid in routes:
            row = attrs[str(rid)]
            street = _text(row, "StreetNameTC", "StreetNameEN")
            floor = self.floors.get(str(int(row["FloorID"]))) if row.get("FloorID") else None
            label = " · ".join(s for s in (street, floor) if s)
            if label and label not in labels: labels.append(label)
            floor_row = self.floor_names.get(str(int(row["FloorID"])), {}) if row.get("FloorID") else {}
            detail = dict(street=_text(row, "StreetNameTC", "StreetNameEN"), street_en=_text(row, "StreetNameEN"),
                          floor=_text(floor_row, "ChineseName", "EnglishName"), floor_en=_text(floor_row, "EnglishName"))
            if any(detail.values()) and detail not in details: details.append(detail)
        detail = " / ".join(labels[:2]) or "接入通道（待现场核验）"
        return dict(entry_id=nid, label=f"{place.name} · {detail} · 高度 {self.graph.nodes[nid][2]:.2f} m",
                    point_3d=self.graph.nodes[nid], access_details=details[:2], method="source_relation_existing_node", field_verified=False)

    def detail(self, pid):
        if pid not in self.places: raise EndpointUnmatched("未找到所选地点，请重新搜索。")
        place = self.places[pid]
        # Show varied access locations/floors instead of dozens of identical labels.
        entries, seen = [], set()
        for nid in self.entries[pid]:
            entry = self.entry(place, nid)
            point = entry["point_3d"]
            key = (entry["label"].rsplit(" · 高度", 1)[0], round(point[0]/40), round(point[1]/40), round(point[2]/3))
            if key in seen: continue
            seen.add(key); entries.append(entry)
            if len(entries) == 24: break
        return {**self.public(place), "entries": entries}

    def resolve(self, pid, snapshot, role, entry_id=None):
        if pid not in self.places: raise EndpointUnmatched("未找到所选地点，请重新搜索。")
        place = self.places[pid]
        candidates = self.entries[pid]
        if entry_id is not None:
            if entry_id not in candidates: raise EndpointUnmatched("所选接入位置不属于这个地点。")
            candidates = (entry_id,)
        for nid in candidates:
            edges = self.graph.outgoing[nid] if role == "origin" else self.incoming[nid]
            member_edges = [edge for edge in (*self.graph.outgoing[nid], *self.incoming[nid]) if edge.segment.source_route_id in place.route_ids]
            if any(snapshot.edge_access(edge).allowed for edge in member_edges) and any(snapshot.edge_access(edge).allowed for edge in edges):
                return nid, {**self.public(place), "entry": self.entry(place, nid)}
        raise EndpointUnmatched(f"{place.name} 在此时刻没有可用的源路网接入位置。")

    def map_places(self):
        return [self.public(p) for p in sorted(self.places.values(), key=lambda p:(-p.importance, p.place_id))]
