"""Display targets matched to existing outdoor footpath nodes for demo routing."""
import math

from .contracts import ContractError

MAX_DISTANCE_M = 30.0


def ground_edge(edge, network):
    provenance = network.provenance.get(edge.segment.segment_id, {})
    if provenance.get("operation") in {"numerical_endpoint_link", "reviewed_endpoint_link"}:
        return False
    attrs = network.source_attributes[str(edge.segment.source_route_id)]
    return attrs.get("FeatureType") == 1 and attrs.get("Location") == 1 and attrs.get("Enabled") == 1


def segment_distance(point, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0, min(1, ((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy))) if dx or dy else 0
    return math.hypot(point[0]-a[0]-t*dx, point[1]-a[1]-t*dy)


def in_ring(point, ring):
    x, y = point; inside = False
    for a, b in zip(ring, ring[1:]+ring[:1]):
        if (a[1]>y) != (b[1]>y) and x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:
            inside = not inside
    return inside


def building_distance(point, polygons):
    distance = min(segment_distance(point, a, b) for polygon in polygons
                   for a, b in zip(polygon[0], polygon[0][1:]+polygon[0][:1]))
    # Nodes on a building edge are valid; do not snap into the building interior.
    inside = any(in_ring(point, polygon[0]) and not any(in_ring(point, hole) for hole in polygon[1:]) for polygon in polygons)
    return None if inside and distance > .05 else distance


def building_anchor(polygons):
    """Choose the midpoint of a long interior horizontal span, outside holes."""
    best = None
    for polygon in polygons:
        ymin, ymax = min(p[1] for p in polygon[0]), max(p[1] for p in polygon[0])
        for fraction in (.5,.4,.6,.3,.7,.2,.8):
            y = ymin+(ymax-ymin)*fraction; xs = []
            for ring in polygon:
                for a, b in zip(ring, ring[1:]+ring[:1]):
                    if (a[1]>y) != (b[1]>y):xs.append(a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]))
            xs.sort()
            for i in range(1,len(xs),2):
                candidate = (xs[i]-xs[i-1], (xs[i]+xs[i-1])/2, y)
                if best is None or candidate[0]>best[0]:best = candidate
    return (best[1],best[2],None) if best else None


class GroundNodes:
    def __init__(self, graph):
        self.graph = graph; self.nodes = set(); self.cells = {}
        for edge in graph.edges.values():
            if ground_edge(edge,graph.network):self.nodes.update((edge.from_node,edge.to_node))
        for nid in sorted(self.nodes):
            x,y,*_ = graph.nodes[nid]
            self.cells.setdefault((math.floor(x/MAX_DISTANCE_M),math.floor(y/MAX_DISTANCE_M)),[]).append(nid)

    def candidates(self, polygons, anchor):
        points = [p for polygon in polygons for p in polygon[0]]
        left,right = min(p[0] for p in points)-MAX_DISTANCE_M,max(p[0] for p in points)+MAX_DISTANCE_M
        bottom,top = min(p[1] for p in points)-MAX_DISTANCE_M,max(p[1] for p in points)+MAX_DISTANCE_M
        candidates = []
        for x in range(math.floor(left/MAX_DISTANCE_M),math.floor(right/MAX_DISTANCE_M)+1):
            for y in range(math.floor(bottom/MAX_DISTANCE_M),math.floor(top/MAX_DISTANCE_M)+1):
                for nid in self.cells.get((x,y),[]):
                    point = self.graph.nodes[nid]; distance = building_distance(point[:2],polygons)
                    if distance is not None and distance<=MAX_DISTANCE_M:
                        candidates.append((distance,math.dist(point[:2],anchor[:2]),nid))
        return [(nid,distance) for distance,_,nid in sorted(candidates)]

    def override(self, value, polygons):
        if not isinstance(value,dict) or set(value)!={"node_id","note"} or not isinstance(value["note"],str) or not value["note"].strip():
            raise ContractError("building override requires node_id and a nonempty note")
        nid = value["node_id"]
        if not isinstance(nid,str) or nid not in self.nodes:
            raise ContractError("building override must use an existing outdoor footpath node")
        distance = building_distance(self.graph.nodes[nid][:2],polygons)
        if distance is None or distance>MAX_DISTANCE_M:
            raise ContractError("building override must be outside or on the building and within 30 m")
        return [(nid,distance)]
