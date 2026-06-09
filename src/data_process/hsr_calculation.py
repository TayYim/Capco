"""Lightweight SEE and DSEE helpers for CARLA scenario integrations.

The scenario_runner fork imports these helpers while building SPEC scenarios.
They operate on the compact dict-of-lists structures collected from CARLA.
"""

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np


Point = Tuple[float, float]


def _latest_indices(collected_data: Dict[str, List[Any]]) -> List[int]:
    vehicle_ids = collected_data.get("vehicle_id", [])
    if not vehicle_ids:
        return []

    game_times = collected_data.get("game_time")
    if not game_times:
        return list(range(len(vehicle_ids)))

    latest_time = max(game_times)
    return [idx for idx, time_value in enumerate(game_times) if time_value == latest_time]


def _find_ego_index(collected_data: Dict[str, List[Any]], ego_id: Optional[Any]) -> Optional[int]:
    vehicle_ids = collected_data.get("vehicle_id", [])
    is_ego = collected_data.get("is_ego", [])
    candidate_indices = _latest_indices(collected_data)

    for idx in candidate_indices:
        if ego_id is not None and idx < len(vehicle_ids) and vehicle_ids[idx] == ego_id:
            return idx

    for idx in candidate_indices:
        if idx < len(is_ego) and bool(is_ego[idx]):
            return idx

    return candidate_indices[0] if candidate_indices else None


def _value(values: List[Any], idx: int, default: float = 0.0) -> float:
    if idx >= len(values):
        return default
    try:
        return float(values[idx])
    except (TypeError, ValueError):
        return default


def compute_see_carla(
    lx: float,
    ly: float,
    nrad: int,
    nring: int,
    collected_data: Dict[str, List[Any]],
    ego_id: Optional[Any] = None,
    road_borders: Optional[Iterable[Any]] = None,
) -> Tuple[np.ndarray, List[Point]]:
    """Compute a simple polar occupancy grid around the ego vehicle.

    Returns a binary matrix with shape ``(nring, nrad)`` and the relative points
    that contributed to occupied cells. Road borders are accepted for API
    compatibility; callers may pass them, but vehicle occupancy remains the
    primary signal here.
    """
    if nrad <= 0 or nring <= 0:
        raise ValueError("nrad and nring must be positive")

    see = np.zeros((int(nring), int(nrad)), dtype=np.int8)
    points: List[Point] = []
    ego_idx = _find_ego_index(collected_data, ego_id)
    if ego_idx is None:
        return see, points

    xs = collected_data.get("x", [])
    ys = collected_data.get("y", [])
    vehicle_ids = collected_data.get("vehicle_id", [])
    ego_x = _value(xs, ego_idx)
    ego_y = _value(ys, ego_idx)
    max_radius = max(float(lx), float(ly), 1.0)

    for idx in _latest_indices(collected_data):
        if idx == ego_idx:
            continue
        if ego_id is not None and idx < len(vehicle_ids) and vehicle_ids[idx] == ego_id:
            continue

        dx = _value(xs, idx) - ego_x
        dy = _value(ys, idx) - ego_y
        distance = math.hypot(dx, dy)
        if distance > max_radius:
            continue

        ring = min(int(distance / max_radius * nring), nring - 1)
        angle = math.atan2(dy, dx)
        sector = min(int((angle + math.pi) / (2 * math.pi) * nrad), nrad - 1)
        see[ring, sector] = 1
        points.append((dx, dy))

    return see, points


def compute_dsee_carla(
    collected_data: Dict[str, List[Any]],
    ego_id: Optional[Any] = None,
    min_distance: float = 1.0,
) -> float:
    """Return the minimum closing-time estimate from ego to nearby vehicles."""
    ego_idx = _find_ego_index(collected_data, ego_id)
    if ego_idx is None:
        return float("inf")

    xs = collected_data.get("x", [])
    ys = collected_data.get("y", [])
    vxs = collected_data.get("vx", [])
    vys = collected_data.get("vy", [])
    vehicle_ids = collected_data.get("vehicle_id", [])

    ego_x = _value(xs, ego_idx)
    ego_y = _value(ys, ego_idx)
    ego_vx = _value(vxs, ego_idx)
    ego_vy = _value(vys, ego_idx)
    best_ttc = float("inf")

    for idx in _latest_indices(collected_data):
        if idx == ego_idx:
            continue
        if ego_id is not None and idx < len(vehicle_ids) and vehicle_ids[idx] == ego_id:
            continue

        rel_x = _value(xs, idx) - ego_x
        rel_y = _value(ys, idx) - ego_y
        distance = math.hypot(rel_x, rel_y)
        if distance <= min_distance:
            return 0.0

        rel_vx = _value(vxs, idx) - ego_vx
        rel_vy = _value(vys, idx) - ego_vy
        closing_speed = -((rel_x * rel_vx + rel_y * rel_vy) / distance)
        if closing_speed > 1e-6:
            best_ttc = min(best_ttc, distance / closing_speed)

    return best_ttc


def grid_to_decimal(grid: Any) -> int:
    """Convert a binary occupancy grid into a compact integer identifier."""
    bits = ["1" if value else "0" for value in np.asarray(grid).astype(bool).flatten()]
    return int("".join(bits), 2) if bits else 0
