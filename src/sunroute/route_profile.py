"""Ordered, length-conserving exposure intervals for a snapshot route display."""
from datetime import datetime
import math

from .contracts import ContractError, aware_utc


def route_profile(route, graph, shade, by_segment):
    if route is None or route.status != 'ok' or not route.edge_ids:
        return None
    if (shade['network_version'] != route.network_version
            or shade['exposure_version'] != route.exposure_version
            or aware_utc(datetime.fromisoformat(shade['timestamp'])) != aware_utc(route.timestamp)):
        raise ContractError('route profile and route must use the same exposure instant and version')
    pieces, offset = [], 0.
    totals = dict(sunlit=0., shaded=0., sheltered=0.)
    for eid in route.edge_ids:
        edge = graph.edges[eid]
        samples = by_segment.get(edge.segment.segment_id, [])
        if not samples:
            raise ContractError('route profile has no samples for a traversed segment')
        weight = edge.segment.length_m / len(samples)
        ordered = reversed(samples) if edge.reversed else samples
        for sample in ordered:
            if sample['status'] not in {'sunlit', 'shaded'}:
                raise ContractError('route profile requires complete exposure states')
            kind = 'sheltered' if sample.get('fixed_cover_source') else sample['status']
            geometry = list(reversed(sample['geometry_2d'])) if edge.reversed else sample['geometry_2d']
            pieces.append(dict(kind=kind, length_m=weight, from_m=offset, to_m=offset+weight,
                               geometry_2d=geometry))
            offset += weight
            totals[kind] += weight
    if not math.isclose(offset, route.distance_m, rel_tol=1e-10, abs_tol=1e-7):
        raise ContractError('route profile length does not match route distance')
    if route.sunlit_distance_m is None or not math.isclose(totals['sunlit'], route.sunlit_distance_m, rel_tol=1e-10, abs_tol=1e-7):
        raise ContractError('route profile sunlight does not match route metrics')
    return dict(network_version=route.network_version, exposure_version=route.exposure_version,
                timestamp=route.timestamp.isoformat(), length_m=route.distance_m,
                totals_m=totals, pieces=pieces)


def route_profiles(routes, graph, shade):
    by_segment = {}
    for sample in shade['pieces']:
        by_segment.setdefault(sample['segment_id'], []).append(sample)
    return {name: route_profile(route, graph, shade, by_segment) for name, route in routes.items()}
