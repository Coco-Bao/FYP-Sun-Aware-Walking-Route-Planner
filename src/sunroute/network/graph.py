"""Directed multigraph and access-filtered snapshots, without a search cost model."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType

from ..contracts import ContractError, Edge, aware_utc
from .access import AccessRules, HolidayCalendar
from .normalize import PreparedNetwork


@dataclass(frozen=True)
class EdgeAccess:
    edge_id: str
    status: str
    allowed: bool
    reasons: tuple[str, ...]


class DirectedMultiGraph:
    def __init__(self, network: PreparedNetwork, tables: dict[str, list[dict]]):
        self.network = network
        self.nodes = MappingProxyType(dict(network.nodes))
        self.edges = {}
        self.outgoing: dict[str, list[Edge]] = {nid:[] for nid in self.nodes}
        self.access = AccessRules(tables)
        segments = {s.segment_id:s for s in network.segments}
        if len(segments) != len(network.segments):
            raise ContractError("duplicate graph segment ID")
        for edge in network.edges:
            if edge.edge_id in self.edges or edge.from_node not in self.nodes or edge.to_node not in self.nodes:
                raise ContractError("duplicate edge ID or unknown graph node")
            points = edge.segment.geometry_3d
            expected = (points[-1],points[0]) if edge.reversed else (points[0],points[-1])
            if (self.nodes[edge.from_node],self.nodes[edge.to_node]) != expected:
                raise ContractError("graph endpoints disagree with 3D geometry")
            if edge.segment.network_version != network.version:
                raise ContractError("mixed graph network versions")
            if segments.get(edge.segment.segment_id) != edge.segment or not isinstance(edge.reversed,bool):
                raise ContractError("edge must reference a graph segment with boolean direction")
            provenance = network.provenance[edge.segment.segment_id]
            connector = provenance.get("operation") in {"numerical_endpoint_link","reviewed_endpoint_link"}
            if not connector and "direction_override" in provenance:
                raise ContractError("source segment cannot override its direction")
            if connector:
                parents = provenance.get("access_route_ids")
                if not isinstance(parents,list) or not parents or any(isinstance(rid,bool) or not isinstance(rid,int) or str(rid) not in network.source_attributes for rid in parents):
                    raise ContractError("connector needs known integer access parent IDs")
                if "direction_override" not in provenance or not isinstance(provenance.get("evidence"),str) or not provenance["evidence"].strip():
                    raise ContractError("connector needs an explicit direction and evidence")
            direction = provenance.get("direction_override",network.source_attributes[str(edge.segment.source_route_id)]["Direction"])
            if not isinstance(direction,int) or direction not in {-1,0,1} or isinstance(direction,bool) or (direction == 1 and edge.reversed) or (direction == -1 and not edge.reversed):
                raise ContractError("edge violates source/connector direction")
            self.edges[edge.edge_id] = edge
            self.outgoing[edge.from_node].append(edge)
        for edges in self.outgoing.values():
            edges.sort(key=lambda edge:edge.edge_id)
        self.edges = MappingProxyType(self.edges)
        self.outgoing = MappingProxyType({nid:tuple(edges) for nid,edges in self.outgoing.items()})

    def snapshot(self, when: datetime, *, calendar: HolidayCalendar | None = None,
                 unknown_policy: str = "exclude", segment_allowed=None) -> GraphSnapshot:
        return GraphSnapshot(self,when,calendar,unknown_policy,segment_allowed)

    def weak_components(self) -> list[set[str]]:
        neighbours = {n:set() for n in self.nodes}
        for edge in self.edges.values():
            neighbours[edge.from_node].add(edge.to_node)
            neighbours[edge.to_node].add(edge.from_node)
        remaining, result = set(neighbours), []
        while remaining:
            start = min(remaining)
            component, queue = {start}, deque([start])
            remaining.remove(start)
            while queue:
                for other in neighbours[queue.popleft()]:
                    if other in remaining:
                        remaining.remove(other)
                        component.add(other)
                        queue.append(other)
            result.append(component)
        return sorted(result,key=lambda c:(-len(c),min(c)))


class GraphSnapshot:
    def __init__(self, graph: DirectedMultiGraph, when: datetime, calendar, unknown_policy: str, segment_allowed=None):
        self.segment_allowed = segment_allowed
        aware_utc(when)
        if unknown_policy not in {"exclude","error","allow"}:
            raise ContractError("unknown access policy must be exclude, error, or allow")
        self.graph,self.when,self.calendar,self.unknown_policy = graph,when,calendar,unknown_policy
        self.decisions: dict[str, EdgeAccess] = {}
        self._routes = {}

    def edge_access(self, edge: Edge) -> EdgeAccess:
        if self.graph.edges.get(edge.edge_id) != edge:
            raise ContractError("edge is not part of this graph")
        if edge.edge_id in self.decisions:
            return self.decisions[edge.edge_id]
        if self.segment_allowed is not None and not self.segment_allowed(edge.segment.segment_id):
            result = EdgeAccess(edge.edge_id, "closed", False, ("exposure_unavailable",))
            self.decisions[edge.edge_id] = result
            return result
        provenance = self.graph.network.provenance[edge.segment.segment_id]
        route_ids = provenance.get("access_route_ids",[edge.segment.source_route_id])
        if not route_ids:
            raise ContractError("connector must retain access provenance")
        decisions = []
        for rid in route_ids:
            if rid not in self._routes:
                attributes = self.graph.network.source_attributes[str(rid)]
                self._routes[rid] = self.graph.access.for_route(attributes,self.when,self.calendar)
            decisions.append(self._routes[rid])
        status = "closed" if any(d.status == "closed" for d in decisions) else "unknown" if any(d.status == "unknown" for d in decisions) else "open"
        if status == "unknown" and self.unknown_policy == "error":
            raise ContractError(f"unknown access for edge {edge.edge_id}")
        result = EdgeAccess(edge.edge_id,status,status == "open" or status == "unknown" and self.unknown_policy == "allow",
                            tuple(d.reason for d in decisions))
        self.decisions[edge.edge_id] = result
        return result

    def outgoing(self, node_id: str) -> tuple[Edge,...]:
        if node_id not in self.graph.nodes:
            raise ContractError("unknown graph node")
        return tuple(e for e in self.graph.outgoing[node_id] if self.edge_access(e).allowed)

    def reachable(self, origin: str, destination: str) -> bool:
        if origin not in self.graph.nodes or destination not in self.graph.nodes:
            raise ContractError("unknown reachability endpoint")
        visited, queue = {origin}, deque([origin])
        while queue:
            node = queue.popleft()
            if node == destination:
                return True
            for edge in self.outgoing(node):
                if edge.to_node not in visited:
                    visited.add(edge.to_node)
                    queue.append(edge.to_node)
        return False

    def availability_counts(self) -> dict[str,int]:
        return dict(Counter(self.edge_access(edge).status for edge in self.graph.edges.values()))
