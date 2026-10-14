"""Resolve explicit node IDs; coordinate snapping is deliberately a later API."""
from ..contracts import ContractError
from ..network.graph import DirectedMultiGraph


class EndpointUnmatched(ContractError):
    pass


def resolve_node(graph: DirectedMultiGraph, node_id: str) -> str:
    if not isinstance(node_id, str) or not node_id.strip():
        raise ContractError("endpoint must be a nonempty node_id")
    if node_id not in graph.nodes:
        raise EndpointUnmatched(f"node is absent from this network: {node_id}")
    return node_id
