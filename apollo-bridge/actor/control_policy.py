#!/usr/bin/env python

import os


def _clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def get_env_float(name, default, minimum=None, maximum=None, environ=None):
    source = os.environ if environ is None else environ
    raw_value = source.get(name)
    if raw_value is None:
        return default

    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return default

    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def get_steering_target_sign(environ=None):
    sign = get_env_float(
        "CAPCO_APOLLO_STEERING_TARGET_SIGN",
        -1.0,
        minimum=-1.0,
        maximum=1.0,
        environ=environ,
    )
    return 1.0 if sign > 0.0 else -1.0


def convert_steering_target_to_carla(
    *,
    steering_target,
    steering_target_sign,
    left_turn_ratio,
    right_turn_ratio,
    max_abs_steer=1.0,
):
    adjusted_target = float(steering_target)
    if adjusted_target < 0:
        adjusted_target *= right_turn_ratio
    else:
        adjusted_target *= left_turn_ratio

    carla_steer = _clamp(
        adjusted_target * steering_target_sign / 100.0,
        -_clamp(float(max_abs_steer), 0.0, 1.0),
        _clamp(float(max_abs_steer), 0.0, 1.0),
    )
    return carla_steer, adjusted_target


def apply_low_speed_throttle_floor(
    *,
    throttle,
    brake,
    speed_mps,
    destination_distance_m,
    planning_age_sec,
    planning_has_points,
    floor,
    speed_threshold_mps,
    min_destination_distance_m,
    max_planning_age_sec,
):
    throttle = _clamp(float(throttle), 0.0, 1.0)
    brake = _clamp(float(brake), 0.0, 1.0)
    floor = _clamp(float(floor), 0.0, 1.0)

    if floor <= 0.0:
        return throttle, False
    if throttle <= 0.0 or brake > 0.0:
        return throttle, False
    if not planning_has_points:
        return throttle, False
    if planning_age_sec is None or planning_age_sec > max_planning_age_sec:
        return throttle, False
    if speed_mps >= speed_threshold_mps:
        return throttle, False
    if (
        destination_distance_m is not None
        and destination_distance_m < min_destination_distance_m
    ):
        return throttle, False

    adjusted = max(throttle, floor)
    return adjusted, adjusted > throttle
