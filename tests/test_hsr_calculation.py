import math
import sys
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.data_process.hsr_calculation import (
    compute_dsee_carla,
    compute_see_carla,
    grid_to_decimal,
)


def test_compute_see_carla_returns_expected_grid_and_points():
    collected = {
        "vehicle_id": [1, 2],
        "x": [0.0, 5.0],
        "y": [0.0, 0.0],
        "vx": [0.0, -1.0],
        "vy": [0.0, 0.0],
        "is_ego": [True, False],
    }

    see, points = compute_see_carla(10, 10, 4, 3, collected, ego_id=1)

    assert see.shape == (3, 4)
    assert np.count_nonzero(see) == 1
    assert points == [(5.0, 0.0)]


def test_grid_to_decimal_flattens_binary_grid():
    grid = np.array([[1, 0], [1, 1]])

    assert grid_to_decimal(grid) == int("1011", 2)


def test_compute_dsee_carla_returns_min_time_to_collision():
    collected = {
        "vehicle_id": [1, 2],
        "x": [0.0, 10.0],
        "y": [0.0, 0.0],
        "vx": [0.0, -2.0],
        "vy": [0.0, 0.0],
        "is_ego": [True, False],
    }

    assert math.isclose(compute_dsee_carla(collected, ego_id=1), 5.0)
