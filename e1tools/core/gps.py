from dataclasses import dataclass
from math import radians, sin, cos, sqrt, atan2


@dataclass(frozen=True)
class Position:
    latitude: float
    longitude: float


def haversine_distance(a: Position, b: Position) -> float:
    """Return distance in meters between two geographic positions."""
    radius = 6371000.0
    lat1, lon1, lat2, lon2 = map(radians, (a.latitude, a.longitude, b.latitude, b.longitude))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * radius * atan2(sqrt(h), sqrt(1 - h))
