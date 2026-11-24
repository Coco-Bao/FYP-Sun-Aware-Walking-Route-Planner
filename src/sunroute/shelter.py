"""Shared source-attribute rules for fixed direct-sun shelter."""

FIXED_COVER_POLICY = "indoor-and-covered-footbridge-v1"


def fixed_cover_source(segment, network):
    if network.provenance.get(segment.segment_id, {}).get("operation") in {
        "numerical_endpoint_link", "reviewed_endpoint_link"
    }:
        return None
    attrs = network.source_attributes.get(str(segment.source_route_id), {})
    if attrs.get("Location") == 2:
        return "indoor"
    if attrs.get("FeatureType") == 2 and attrs.get("WeatherProof") == 1:
        return "covered_footbridge"
    return None
