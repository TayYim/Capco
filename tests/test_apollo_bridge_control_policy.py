import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "apollo-bridge" / "actor"))

from control_policy import (  # noqa: E402
    apply_low_speed_throttle_floor,
    convert_steering_target_to_carla,
    get_steering_target_sign,
)


def test_low_speed_throttle_floor_raises_only_stuck_forward_commands():
    adjusted, applied = apply_low_speed_throttle_floor(
        throttle=0.157,
        brake=0.0,
        speed_mps=0.024,
        destination_distance_m=140.0,
        planning_age_sec=0.1,
        planning_has_points=True,
        floor=0.35,
        speed_threshold_mps=0.2,
        min_destination_distance_m=15.0,
        max_planning_age_sec=1.0,
    )

    assert adjusted == 0.35
    assert applied is True


def test_low_speed_throttle_floor_preserves_safety_gates():
    common = {
        "throttle": 0.157,
        "brake": 0.0,
        "speed_mps": 0.024,
        "destination_distance_m": 140.0,
        "planning_age_sec": 0.1,
        "planning_has_points": True,
        "floor": 0.35,
        "speed_threshold_mps": 0.2,
        "min_destination_distance_m": 15.0,
        "max_planning_age_sec": 1.0,
    }

    for overrides in (
        {"brake": 0.01},
        {"throttle": 0.0},
        {"speed_mps": 0.3},
        {"destination_distance_m": 5.0},
        {"planning_age_sec": 2.0},
        {"planning_has_points": False},
        {"floor": 0.0},
    ):
        args = {**common, **overrides}
        adjusted, applied = apply_low_speed_throttle_floor(**args)

        assert adjusted == args["throttle"]
        assert applied is False


def test_steering_target_conversion_preserves_default_bridge_sign():
    steer, adjusted_target = convert_steering_target_to_carla(
        steering_target=25.0,
        steering_target_sign=-1.0,
        left_turn_ratio=1.0,
        right_turn_ratio=1.0,
    )

    assert steer == -0.25
    assert adjusted_target == 25.0


def test_steering_target_conversion_can_flip_sign_for_route_probe_diagnostics():
    steer, adjusted_target = convert_steering_target_to_carla(
        steering_target=25.0,
        steering_target_sign=1.0,
        left_turn_ratio=1.0,
        right_turn_ratio=1.0,
    )

    assert steer == 0.25
    assert adjusted_target == 25.0


def test_steering_target_conversion_can_cap_large_route_probe_spikes():
    steer, adjusted_target = convert_steering_target_to_carla(
        steering_target=-75.0,
        steering_target_sign=1.0,
        left_turn_ratio=1.0,
        right_turn_ratio=1.0,
        max_abs_steer=0.2,
    )

    assert steer == -0.2
    assert adjusted_target == -75.0


def test_steering_target_sign_env_is_binary_and_defaults_to_legacy_behavior():
    assert get_steering_target_sign(environ={}) == -1.0
    assert get_steering_target_sign(environ={"CAPCO_APOLLO_STEERING_TARGET_SIGN": "1"}) == 1.0
    assert get_steering_target_sign(environ={"CAPCO_APOLLO_STEERING_TARGET_SIGN": "-1"}) == -1.0
