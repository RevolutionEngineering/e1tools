import math
import numpy as np
from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional


@dataclass
class VehicleParams:
    mass: float = 1500.0           # kg
    prop_pitch_m: float = 16 * 0.0254  # 16 inches in metres
    torque_normal: float = 120.0   # Nm
    torque_boost: float = 200.0    # Nm
    max_lateral_accel: float = 8.0       # m/s²
    max_lateral_accel_boost: float = 20.0  # m/s² (effectively no limit)
    drag_coeff: float = 0.3
    water_density: float = 1022.5  # kg/m³
    area_grounded: float = 0.1155  # m² (hull in water)
    area_foiling: float = 0.0450   # m² (foiling, reduced drag)
    max_boost_time: float = 20.0   # s total budget
    boost_recharge_ratio: float = 0.5  # recharges at half the drain rate
    straight_radius_threshold: float = 200.0  # m — R above this = straight


@dataclass
class LapResult:
    lap_number: int
    config_name: str
    lap_time: float            # seconds
    distance: List[float]      # cumulative distance (m) at each step
    speed: List[float]         # m/s at each step
    elapsed_time: List[float]  # cumulative lap time (s) at each step
    boost_active: List[bool]
    boost_available: List[float]  # budget remaining (s) at each step


def _compute_radius(p_prev: np.ndarray, p_curr: np.ndarray, p_next: np.ndarray) -> float:
    """Circumradius of the triangle formed by three consecutive points (law of sines)."""
    d_prev = float(np.linalg.norm(p_curr - p_prev))
    d_next = float(np.linalg.norm(p_next - p_curr))
    d_pn   = float(np.linalg.norm(p_next - p_prev))
    if d_prev < 1e-10 or d_next < 1e-10:
        return math.inf
    cos_a = (d_next**2 + d_prev**2 - d_pn**2) / (2.0 * d_next * d_prev)
    cos_a = max(-1.0, min(1.0, cos_a))
    sin_a = math.sin(math.acos(cos_a))
    return d_pn / (2.0 * sin_a) if sin_a > 1e-10 else math.inf


def _gps_to_xy(coords: List[Tuple[float, float]]) -> np.ndarray:
    ref_lat, ref_lon = coords[0]
    R = 6_371_000.0
    pts = []
    for lat, lon in coords:
        x = R * math.radians(lon - ref_lon) * math.cos(math.radians(ref_lat))
        y = R * math.radians(lat - ref_lat)
        pts.append([x, y])
    return np.array(pts)


@dataclass
class QualifyingResult:
    qualifying_time: float          # start line → start line
    speed: List[float]              # m/s at each step (full path incl. approach)
    time_from_mill: List[float]     # cumulative time from milling point
    dist_from_mill: List[float]     # cumulative distance from milling point
    start_line_idx: int             # index in above lists where timing begins
    boost_active: List[bool]        # boost state at each step
    boost_available: List[float]    # budget remaining (s) at each step
    curvature_radius: List[float]   # R at each step (inf on straights)


def _build_qualifying_path(xy: np.ndarray, distance_behind: float):
    """Construct full XY path: [milling_pt → ... → start_line → full_race_lap → start_line].

    Returns (full_path, start_line_idx) where start_line_idx is the position of the
    first start-line crossing in full_path.
    """
    n = len(xy)
    cum = 0.0

    for i in range(1, n):
        near_idx = (n - i + 1) % n   # closer to pt_0 (the start line)
        far_idx  = n - i
        near_pt  = xy[near_idx]
        far_pt   = xy[far_idx]
        seg_len  = float(np.linalg.norm(near_pt - far_pt))

        if cum + seg_len >= distance_behind or i == n - 1:
            frac = min((distance_behind - cum) / seg_len, 1.0) if seg_len > 1e-10 else 0.0
            milling_pt = near_pt + frac * (far_pt - near_pt)

            if near_idx == 0:
                approach = np.array([milling_pt, xy[0]])
            else:
                approach = np.vstack(
                    [milling_pt] + [xy[j] for j in range(near_idx, n)] + [xy[0:1]]
                )

            # Full path: approach (ends at xy[0]) + rest of lap + xy[0] to close
            full_path = np.vstack([approach, xy[1:], xy[0:1]])
            return full_path, len(approach) - 1

        cum += seg_len

    full_path = np.vstack([xy, xy[0:1]])
    return full_path, 0


def run_qualifying_sim(
    racing_line: List[Tuple[float, float]],
    distance_behind_m: float = 100.0,
    starting_speed: float = 8.0,
    params: Optional[VehicleParams] = None,
    boost_schedule: Optional[np.ndarray] = None,
) -> QualifyingResult:
    """Simulate a qualifying lap.

    The boat starts at `distance_behind_m` metres before the start line,
    travelling at `starting_speed`.  Timing begins at the start line and ends
    when the full lap is complete.

    Args:
        boost_schedule: optional bool array (one entry per sim step).  True = boost
            active at that step.  If None, no boost is applied.
    """
    if params is None:
        params = VehicleParams()

    xy = _gps_to_xy(racing_line)
    full_path, start_line_idx = _build_qualifying_path(xy, distance_behind_m)

    speed = starting_speed
    cum_dist = 0.0
    cum_time = 0.0
    boost_avail = params.max_boost_time
    boost_delay = 0.0

    speed_trace:  List[float] = []
    time_trace:   List[float] = []
    dist_trace:   List[float] = []
    boost_trace:  List[bool]  = []
    bavail_trace: List[float] = []
    radius_trace: List[float] = []

    n = len(full_path)
    step = 0
    for i in range(n - 1):
        p_prev = full_path[max(0, i - 1)]
        p_curr = full_path[i]
        p_next = full_path[i + 1]

        seg_len = float(np.linalg.norm(p_next - p_curr))
        if seg_len < 1e-10:
            continue

        R = _compute_radius(p_prev, p_curr, p_next)

        height   = speed / 1250.0 * (R if not math.isinf(R) else 1e9)
        corner_h = R / 150.0 if not math.isinf(R) else 1e9
        height   = min(height, corner_h, 1.0)
        area     = params.area_grounded + height * (params.area_foiling - params.area_grounded)

        boost_req = boost_schedule is not None and step < len(boost_schedule) and bool(boost_schedule[step])
        if boost_req and boost_avail > boost_delay:
            boost_on = True
            torque   = params.torque_boost
            lat_lim  = params.max_lateral_accel_boost
        else:
            boost_on = False
            torque   = params.torque_normal
            lat_lim  = params.max_lateral_accel

        thrust = (2.0 * math.pi * torque) / params.prop_pitch_m
        drag   = 0.5 * params.drag_coeff * area * params.water_density * speed ** 2
        dt     = seg_len / max(speed, 0.1)

        if boost_on:
            boost_avail = max(0.0, boost_avail - dt)
            if boost_avail == 0.0:
                boost_delay = 4.0
        else:
            boost_avail = min(params.max_boost_time,
                              boost_avail + dt * params.boost_recharge_ratio)
            boost_delay = max(0.0, boost_delay - dt)

        if not math.isinf(R) and speed > math.sqrt(lat_lim * R):
            accel = -drag / params.mass
        else:
            accel = (thrust - drag) / params.mass

        cum_dist += seg_len
        cum_time += dt
        speed = max(0.5, speed + accel * dt)
        step += 1

        dist_trace.append(cum_dist)
        time_trace.append(cum_time)
        speed_trace.append(speed)
        boost_trace.append(boost_on)
        bavail_trace.append(boost_avail)
        radius_trace.append(R)

    sl_idx = start_line_idx - 1   # trace index of start line
    approach_time = time_trace[sl_idx] if sl_idx >= 0 else 0.0
    qual_time = cum_time - approach_time

    return QualifyingResult(
        qualifying_time=qual_time,
        speed=speed_trace,
        time_from_mill=time_trace,
        dist_from_mill=dist_trace,
        start_line_idx=sl_idx,
        boost_active=boost_trace,
        boost_available=bavail_trace,
        curvature_radius=radius_trace,
    )


def buoy_pair_to_step_range(
    racing_line: List[Tuple[float, float]],
    from_latlon: Tuple[float, float],
    to_latlon: Tuple[float, float],
    start_line_idx: int,
) -> Tuple[int, int]:
    """Map a from→to buoy GPS pair to (start_step, end_step) in the qualifying sim trace.

    The qualifying sim trace has one entry per racing-line segment, with the race-lap
    portion starting at start_line_idx.  Racing line point k maps to trace index
    start_line_idx + k (where k=0 is the start/finish).

    Returns (start_step, end_step) inclusive.
    """
    rl = np.array(racing_line)
    n_rl = len(rl)

    k_from = int(np.argmin(np.linalg.norm(rl - np.array(from_latlon), axis=1)))
    k_to   = int(np.argmin(np.linalg.norm(rl - np.array(to_latlon),   axis=1)))

    step_from = start_line_idx + k_from
    if k_to > k_from:
        step_to = start_line_idx + k_to - 1
    else:
        step_to = start_line_idx + n_rl + k_to - 1

    return step_from, step_to


def _build_boost_schedule(
    ref: QualifyingResult,
    start_offset_s: float,
    min_duration_s: float,
    params: VehicleParams,
    priority_ranges: Optional[List[Tuple[int, int]]] = None,
    initial_budget: Optional[float] = None,
    exclude: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Build a boost schedule from a reference sim result.

    Two-phase scheduling:
      Phase 1 — Priority ranges (user-defined buoy-pair zones) are scheduled first in
                 order.  Each range must span at least min_duration_s to be eligible.
      Phase 2 — Remaining budget fills straight segments (R > straight_radius_threshold)
                 that are not inside any priority range.  Same min_duration_s filter.

    Args:
        ref:             Reference sim result (timing and curvature profile).
        start_offset_s:  Seconds relative to start line before boost is eligible.
        min_duration_s:  Minimum continuous boost activation in seconds.
        params:          Vehicle parameters.
        priority_ranges: List of (start_step, end_step) inclusive — scheduled first.
        initial_budget:  Starting boost budget (defaults to params.max_boost_time).
        exclude:         Bool array — already-scheduled steps to skip.

    Returns:
        Bool array length len(ref.speed) — True where boost should be active.
    """
    times = np.array(ref.time_from_mill)
    radii = np.array(ref.curvature_radius)
    n     = len(times)
    sl    = ref.start_line_idx

    t_start    = times[sl] if 0 <= sl < n else 0.0
    t_earliest = t_start + start_offset_s

    dts = np.zeros(n)
    dts[0] = times[0]
    if n > 1:
        dts[1:] = np.diff(times)

    excl     = exclude if exclude is not None else np.zeros(n, dtype=bool)
    budget   = initial_budget if initial_budget is not None else params.max_boost_time
    schedule = np.zeros(n, dtype=bool)
    last_boost_end_t = t_earliest

    def _try_schedule_range(s: int, e: int) -> None:
        """Greedily schedule eligible steps in [s, e] using available budget."""
        nonlocal budget, last_boost_end_t
        s = max(0, min(n - 1, s))
        e = max(0, min(n - 1, e))
        if s > e or budget <= 1e-6:
            return
        eligible = [i for i in range(s, e + 1)
                    if not excl[i] and not schedule[i] and times[i] >= t_earliest]
        if not eligible:
            return
        dur = times[eligible[-1]] - times[eligible[0]]
        if dur < min_duration_s:
            return
        gap = max(0.0, (times[eligible[0]] - dts[eligible[0]]) - last_boost_end_t)
        budget = min(params.max_boost_time, budget + gap * params.boost_recharge_ratio)
        for i in eligible:
            if budget <= 1e-6 or budget < dts[i]:
                break
            schedule[i] = True
            budget -= dts[i]
            last_boost_end_t = times[i]

    # Phase 1: priority ranges (chronological order)
    if priority_ranges:
        for s, e in sorted(priority_ranges, key=lambda r: r[0]):
            if budget <= 1e-6:
                break
            _try_schedule_range(s, e)

    # Phase 2: straight segments (R > threshold) outside priority ranges
    in_priority = np.zeros(n, dtype=bool)
    if priority_ranges:
        for s, e in priority_ranges:
            lo, hi = max(0, s), min(n - 1, e)
            if lo <= hi:
                in_priority[lo:hi + 1] = True

    is_straight = np.zeros(n, dtype=bool)
    for i in range(n):
        if excl[i] or schedule[i] or in_priority[i] or times[i] < t_earliest:
            continue
        R = radii[i]
        if math.isinf(R) or R > params.straight_radius_threshold:
            is_straight[i] = True

    windows: List[Tuple[int, int, float]] = []
    in_win, w_start = False, 0
    for i in range(n):
        if is_straight[i] and not in_win:
            w_start, in_win = i, True
        elif not is_straight[i] and in_win:
            windows.append((w_start, i - 1, times[i - 1] - times[w_start]))
            in_win = False
    if in_win:
        windows.append((w_start, n - 1, times[-1] - times[w_start]))

    for s, e, dur in windows:
        if budget <= 1e-6:
            break
        if dur >= min_duration_s:
            _try_schedule_range(s, e)

    return schedule


def optimize_qualifying_boost(
    racing_line: List[Tuple[float, float]],
    distance_behind_m: float,
    starting_speed: float,
    start_offset_s: float,
    min_boost_duration_s: float,
    params: Optional[VehicleParams] = None,
    priority_ranges: Optional[List[Tuple[int, int]]] = None,
    max_iterations: int = 8,
    converge_threshold_s: float = 0.5,
) -> Tuple['QualifyingResult', 'QualifyingResult']:
    """Run baseline + iteratively optimised boost qualifying simulations.

    Each iteration runs the sim with the current schedule, checks how much boost
    budget remains at the end of the lap, then schedules additional windows on
    previously un-boosted segments using that remaining budget.  Priority ranges
    are scheduled before any remaining straight segments in every pass.

    Returns:
        (baseline_result, optimised_result)
    """
    if params is None:
        params = VehicleParams()

    baseline = run_qualifying_sim(racing_line, distance_behind_m, starting_speed, params)

    schedule = _build_boost_schedule(
        baseline, start_offset_s, min_boost_duration_s, params,
        priority_ranges=priority_ranges)
    optimised = run_qualifying_sim(racing_line, distance_behind_m, starting_speed, params, schedule)

    for _ in range(max_iterations - 1):
        remaining = optimised.boost_available[-1] if optimised.boost_available else 0.0
        if remaining < converge_threshold_s:
            break

        extra = _build_boost_schedule(
            optimised,
            start_offset_s,
            min_boost_duration_s,
            params,
            priority_ranges=priority_ranges,
            initial_budget=remaining,
            exclude=schedule,
        )

        if not extra.any():
            break

        schedule  = schedule | extra
        optimised = run_qualifying_sim(
            racing_line, distance_behind_m, starting_speed, params, schedule)

    return baseline, optimised


def run_lap_sim(
    racing_lines: Dict[str, List[Tuple[float, float]]],
    lap_sequence: List[str],
    boost_mode: str = 'none',
    params: Optional[VehicleParams] = None,
    initial_speed: float = 16.0,
) -> List[LapResult]:
    """Run the lap simulation.

    Args:
        racing_lines: dict mapping config name → list of (lat, lon) points
        lap_sequence: ordered list of config names, one per lap
        boost_mode:   'none' or 'straights_only'
        params:       vehicle parameters (uses defaults if None)
        initial_speed: starting speed in m/s
    """
    if params is None:
        params = VehicleParams()

    results: List[LapResult] = []
    speed = initial_speed
    boost_available = params.max_boost_time
    boost_delay = 0.0  # penalty delay remaining after budget exhausted

    for lap_num, config_name in enumerate(lap_sequence, start=1):
        if config_name not in racing_lines:
            continue

        xy = _gps_to_xy(racing_lines[config_name])
        n = len(xy)

        lap_time = 0.0
        lap_dist = 0.0

        dist_trace: List[float] = []
        speed_trace: List[float] = []
        time_trace: List[float] = []
        boost_trace: List[bool] = []
        avail_trace: List[float] = []

        for i in range(n - 1):
            p_prev = xy[(i - 1) % n]
            p_curr = xy[i]
            p_next = xy[i + 1]

            seg_len = float(np.linalg.norm(p_next - p_curr))
            if seg_len < 1e-10:
                continue

            R = _compute_radius(p_prev, p_curr, p_next)

            # Hydrofoil ride height → drag area
            height = speed / 1250.0 * (R if not math.isinf(R) else 1e9)
            corner_h = R / 150.0 if not math.isinf(R) else 1e9
            height = min(height, corner_h, 1.0)
            area = params.area_grounded + height * (params.area_foiling - params.area_grounded)

            # Boost request
            is_straight = math.isinf(R) or R > params.straight_radius_threshold
            boost_req = boost_mode == 'straights_only' and is_straight

            # Boost state machine
            if boost_req and boost_available > boost_delay:
                boost_on = True
                torque = params.torque_boost
                lat_lim = params.max_lateral_accel_boost
            else:
                boost_on = False
                torque = params.torque_normal
                lat_lim = params.max_lateral_accel

            thrust = (2.0 * math.pi * torque) / params.prop_pitch_m
            drag   = 0.5 * params.drag_coeff * area * params.water_density * speed ** 2

            dt = seg_len / max(speed, 0.1)

            # Update boost budget
            if boost_on:
                boost_available = max(0.0, boost_available - dt)
                if boost_available == 0.0:
                    boost_delay = 4.0
            else:
                boost_available = min(params.max_boost_time,
                                      boost_available + dt * params.boost_recharge_ratio)
                boost_delay = max(0.0, boost_delay - dt)

            # Acceleration: corner-limited or full thrust
            if not math.isinf(R) and speed > math.sqrt(lat_lim * R):
                accel = -drag / params.mass      # lift off throttle
            else:
                accel = (thrust - drag) / params.mass

            lap_time += dt
            lap_dist += seg_len
            speed = max(0.5, speed + accel * dt)

            dist_trace.append(lap_dist)
            speed_trace.append(speed)
            time_trace.append(lap_time)
            boost_trace.append(boost_on)
            avail_trace.append(boost_available)

        results.append(LapResult(
            lap_number=lap_num,
            config_name=config_name,
            lap_time=lap_time,
            distance=dist_trace,
            speed=speed_trace,
            elapsed_time=time_trace,
            boost_active=boost_trace,
            boost_available=avail_trace,
        ))

    return results
