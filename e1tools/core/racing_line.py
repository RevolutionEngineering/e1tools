import math
import numpy as np
from scipy.interpolate import splprep, splev
from typing import List, Tuple, Optional

from e1tools.core.data_loader import TrackConfig


def _gps_to_xy(lat: float, lon: float, ref_lat: float, ref_lon: float) -> Tuple[float, float]:
    R = 6_371_000.0
    x = R * math.radians(lon - ref_lon) * math.cos(math.radians(ref_lat))
    y = R * math.radians(lat - ref_lat)
    return x, y


def _xy_to_gps(x: float, y: float, ref_lat: float, ref_lon: float) -> Tuple[float, float]:
    R = 6_371_000.0
    lon = ref_lon + math.degrees(x / (R * math.cos(math.radians(ref_lat))))
    lat = ref_lat + math.degrees(y / R)
    return lat, lon


def _normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-10 else v


def _side_normal(d: np.ndarray, side: str) -> np.ndarray:
    """Return unit normal perpendicular to direction d on the required side.
    'P' (leave to port)  → boat is to the RIGHT → normal points right.
    'S' (leave to stbd)  → boat is to the LEFT  → normal points left.
    """
    if side == 'S':
        return np.array([-d[1], d[0]])   # left  (CCW 90°)
    return np.array([d[1], -d[0]])        # right (CW  90°)


def _offset_line(p1: np.ndarray, p2: np.ndarray, side: str, dist: float):
    """Return (start_point, unit_direction) of the leg p1→p2 offset by dist on `side`."""
    d = _normalize(p2 - p1)
    n = _side_normal(d, side)
    return p1 + n * dist, d


def _intersect(p: np.ndarray, d: np.ndarray, q: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Intersect lines  p + t·d  and  q + s·e.  Falls back to midpoint if parallel."""
    cross = d[0] * e[1] - d[1] * e[0]
    if abs(cross) < 1e-10:
        return (p + q) * 0.5
    diff = q - p
    t = (diff[0] * e[1] - diff[1] * e[0]) / cross
    return p + t * d


def compute_racing_line(
    config: TrackConfig,
    clearance_m: float = 8.0,
    n_samples: int = 500,
) -> List[Tuple[float, float]]:
    """Generate a smooth theoretical racing line for a closed buoy track.

    Uses parallel offset lines: each leg is offset laterally by the buoy
    clearance on the correct side, and consecutive offset legs are intersected
    to find the natural apex for each buoy.  This guarantees the buoy stays
    on the correct side of both the approach and the exit leg.

      'P' (leave to port)  → boat passes to the RIGHT of the buoy
      'S' (leave to stbd)  → boat passes to the LEFT  of the buoy

    Returns a list of (lat, lon) tuples.
    """
    coords = list(config.coordinates[:-1])
    sides   = list(config.sides[:-1])
    offsets = list(config.offsets[:-1])

    # Remove any extra closing duplicates already present in the sequence
    while len(coords) > 3 and coords[-1] == coords[0]:
        coords.pop(); sides.pop(); offsets.pop()

    if len(coords) < 3:
        return list(config.coordinates)

    ref_lat, ref_lon = coords[0]
    xy = np.array([_gps_to_xy(lat, lon, ref_lat, ref_lon) for lat, lon in coords])
    n  = len(xy)

    # Resolve per-buoy clearance (None → use global)
    offsets = (offsets + [None] * n)[:n]
    dists = [float(o) if o is not None else clearance_m for o in offsets]

    apex_pts = []
    for i in range(n):
        prev_i = (i - 1) % n
        next_i = (i + 1) % n

        side = sides[i] if i < len(sides) else 'P'
        dist = dists[i]

        # Apex: intersection of the arriving and departing offset legs.
        p_arr, d_arr = _offset_line(xy[prev_i], xy[i],      side, dist)
        p_dep, d_dep = _offset_line(xy[i],      xy[next_i], side, dist)
        apex_pts.append(_intersect(p_arr, d_arr, p_dep, d_dep))

    # Build the control point list with targeted midpoints only where needed.
    # Strategy: test each buoy using the n-apex spline; for any that end up on
    # the wrong side insert ONE midpoint at the 1/3 position along the
    # approaching leg (close to the previous apex, so the spline stays near the
    # offset line through the critical region). Use s=0 exact interpolation on
    # the final n+k point set — with k typically 1-2, the spline stays smooth.
    ctrl = list(apex_pts)

    # Initial check with n-apex exact spline
    ctrl_arr = np.array(ctrl)
    tck_tmp, _ = splprep([ctrl_arr[:, 0], ctrl_arr[:, 1]], s=0, per=True, k=3)
    t_chk = np.linspace(0, 1, n_samples, endpoint=False)
    xc, yc = splev(t_chk, tck_tmp)
    rl_chk = np.stack([xc, yc], axis=1)

    # For any buoy that ends up on the wrong side, insert waypoints both
    # before AND after its apex to spread the sharp direction-change across
    # multiple segments — this prevents cubic spline overshoot.
    insertions = []  # list of (ctrl_index, point) to insert before apex[i]
    appensions  = []  # list of (ctrl_index, point) to insert after  apex[i]
    for i in range(n):
        buoy = xy[i]
        da = np.linalg.norm(rl_chk - buoy, axis=1)
        ci = np.argmin(da)
        t_dir = rl_chk[(ci + 1) % len(rl_chk)] - rl_chk[(ci - 1) % len(rl_chk)]
        t_dir /= np.linalg.norm(t_dir) + 1e-12
        cross = t_dir[0] * (buoy - rl_chk[ci])[1] - t_dir[1] * (buoy - rl_chk[ci])[0]
        actual = 'P' if cross > 0 else 'S'
        spec   = sides[i] if i < len(sides) else 'P'
        if actual != spec:
            prev_i = (i - 1) % n
            next_i = (i + 1) % n
            # Before apex[i]: 1/3 along the approaching leg, on correct side
            d_in  = _normalize(xy[i] - xy[prev_i])
            n_in  = _side_normal(d_in, spec)
            mid_before = xy[prev_i] + (xy[i] - xy[prev_i]) / 3.0 + n_in * dists[i]
            # After apex[i]: 1/3 along the departing leg, on correct side
            side_next  = sides[next_i] if next_i < len(sides) else 'P'
            d_out = _normalize(xy[next_i] - xy[i])
            n_out = _side_normal(d_out, side_next)
            mid_after  = xy[i] + (xy[next_i] - xy[i]) / 3.0 + n_out * dists[next_i]
            insertions.append((i, mid_before))
            appensions.append((i, mid_after))

    # Build final ctrl list: insert before and after each flagged apex
    new_ctrl = []
    for idx, apex in enumerate(apex_pts):
        for fi, pt in insertions:
            if fi == idx:
                new_ctrl.append(pt)
        new_ctrl.append(apex)
        for fi, pt in appensions:
            if fi == idx:
                new_ctrl.append(pt)

    ctrl_final = np.array(new_ctrl)
    tck, _ = splprep([ctrl_final[:, 0], ctrl_final[:, 1]], s=0, per=True, k=3)
    t_fine = np.linspace(0, 1, n_samples, endpoint=False)
    x_fine, y_fine = splev(t_fine, tck)

    return [_xy_to_gps(x, y, ref_lat, ref_lon) for x, y in zip(x_fine, y_fine)]


def racing_line_length_m(racing_line: List[Tuple[float, float]]) -> float:
    """Return total arc length of a racing line in metres."""
    from e1tools.core.gps import Position, haversine_distance
    total = 0.0
    pts = racing_line + [racing_line[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        total += haversine_distance(Position(*a), Position(*b))
    return total
