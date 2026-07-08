from pathlib import Path
import subprocess

import pytest
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_BRIDGE_ROOT = PROJECT_ROOT / "dependencies" / "apollo_9" / "modules" / "apollo-bridge"
RUNTIME_APOLLO_ROOT = PROJECT_ROOT / "dependencies" / "apollo_9"
LEADERBOARD_ROOT = PROJECT_ROOT / "dependencies" / "leaderboard"


def bridge_paths(*parts: str) -> list[Path]:
    paths = [PROJECT_ROOT / "apollo-bridge" / Path(*parts)]
    runtime_path = RUNTIME_BRIDGE_ROOT / Path(*parts)
    if runtime_path.exists():
        paths.append(runtime_path)
    return paths


def require_runtime_path(*parts: str) -> Path:
    path = RUNTIME_APOLLO_ROOT / Path(*parts)
    if not path.exists():
        pytest.skip("External Apollo runtime checkout is not installed")
    return path


def require_leaderboard_agent() -> Path:
    agent_path = LEADERBOARD_ROOT / "leaderboard" / "autoagents" / "apollo_agent.py"
    if not agent_path.exists():
        pytest.skip("External leaderboard checkout is not installed")
    return agent_path


def assert_patch_applies_or_is_applied(target_dir: Path, patch_path: Path):
    if not (target_dir / ".git").exists():
        pytest.skip(f"External dependency checkout is not installed: {target_dir}")

    apply_result = subprocess.run(
        ["git", "-C", str(target_dir), "apply", "--check", str(patch_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    reverse_result = subprocess.run(
        ["git", "-C", str(target_dir), "apply", "--reverse", "--check", str(patch_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )

    assert apply_result.returncode == 0 or reverse_result.returncode == 0, (
        f"{patch_path} neither applies nor reverse-applies cleanly.\n"
        f"apply stderr:\n{apply_result.stderr}\n"
        f"reverse stderr:\n{reverse_result.stderr}"
    )


def test_bridge_requirements_avoid_broken_opencv_pin():
    for requirements in bridge_paths("requirements.txt"):
        text = requirements.read_text(encoding="utf-8")

        assert "opencv-python==4.6.0.66" not in text
        assert "opencv-python==4.5.5.64" in text


def test_apollo_config_uses_container_root_for_runtime_writes():
    config = yaml.safe_load((PROJECT_ROOT / "config" / "apollo_config.yaml").read_text(encoding="utf-8"))

    assert config["user_name"] == "root"


def test_tracked_leaderboard_runtime_patch_documents_apollo_agent_changes():
    patch = (PROJECT_ROOT / "patches" / "leaderboard" / "apollo_agent_capco.patch").read_text(
        encoding="utf-8"
    )
    apply_script = (PROJECT_ROOT / "scripts" / "apply_runtime_patches.sh").read_text(
        encoding="utf-8"
    )

    assert "leaderboard/autoagents/apollo_agent.py" in patch
    assert "DEFAULT_APOLLO_DESTINATION_EXTENSION_METERS = 5.0" in patch
    assert "CAPCO_APOLLO_AGENT_LOG" in patch
    assert "apollo_dev_capco_9_0" in patch
    assert "CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS" in patch
    assert "CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE" in patch
    assert "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING" in patch
    assert "CAPCO_APOLLO_ASSUME_TRAFFIC_LIGHTS_GREEN" in patch
    assert "CAPCO_APOLLO_GREEN_TRAFFIC_LIGHT_IDS" in patch
    assert "CAPCO_APOLLO_PACE_BRIDGE_TICKS" in patch
    assert "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR" in patch
    assert "APOLLO_ROUTE_WAYPOINT_ENV" in patch
    assert "def _write_route_waypoint_file" in patch
    assert 'ensure_patch "${LEADERBOARD_DIR}" "${APOLLO_PATCH}"' in apply_script
    assert "apollo_agent_container_env_capco.patch" not in apply_script
    assert "apollo_agent_control_env_capco.patch" not in apply_script
    assert "CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS" in apply_script
    assert "CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE" in apply_script
    assert "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING" in apply_script
    assert "CAPCO_APOLLO_ASSUME_TRAFFIC_LIGHTS_GREEN" in apply_script
    assert "CAPCO_APOLLO_GREEN_TRAFFIC_LIGHT_IDS" in apply_script
    assert "CAPCO_APOLLO_PACE_BRIDGE_TICKS" in apply_script
    assert "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR" in apply_script
    assert "APOLLO_ROUTE_WAYPOINT_ENV" in apply_script


def test_tracked_apollo_runtime_patch_documents_planning_changes():
    patch = (PROJECT_ROOT / "patches" / "apollo" / "planning_config_capco.patch").read_text(
        encoding="utf-8"
    )
    apply_script = (PROJECT_ROOT / "scripts" / "apply_runtime_patches.sh").read_text(
        encoding="utf-8"
    )

    assert "modules/planning/planning_component/conf/planning.conf" in patch
    assert "modules/planning/traffic_rules/traffic_light/conf/default_conf.pb.txt" in patch
    assert "--destination_check_distance=0.5" in patch
    assert "--enable_print_curve=false" in patch
    assert "--enable_record_debug=false" in patch
    assert "--export_chart=false" in patch
    assert "enabled: false" in patch
    assert "APOLLO_DIR=" in apply_script
    assert "APOLLO_PLANNING_PATCH=" in apply_script
    assert 'ensure_patch "${APOLLO_DIR}" "${APOLLO_PLANNING_PATCH}"' in apply_script


def test_apply_runtime_patches_syncs_apollo_bridge_tree():
    apply_script = (PROJECT_ROOT / "scripts" / "apply_runtime_patches.sh").read_text(
        encoding="utf-8"
    )

    assert "BRIDGE_SOURCE_DIR=" in apply_script
    assert "APOLLO_BRIDGE_DIR=" in apply_script
    assert 'cp -a "${BRIDGE_SOURCE_DIR}/." "${APOLLO_BRIDGE_DIR}/"' in apply_script


def test_runtime_apollo_bridge_copy_matches_tracked_source_when_installed():
    runtime_bridge = RUNTIME_BRIDGE_ROOT / "run_osg.py"
    if not runtime_bridge.exists():
        pytest.skip("External Apollo bridge runtime checkout is not installed")

    source_bridge = PROJECT_ROOT / "apollo-bridge" / "run_osg.py"
    assert runtime_bridge.read_bytes() == source_bridge.read_bytes()


def test_tracked_runtime_patches_apply_or_are_already_applied():
    assert_patch_applies_or_is_applied(
        LEADERBOARD_ROOT,
        PROJECT_ROOT / "patches" / "leaderboard" / "apollo_agent_capco.patch",
    )
    assert_patch_applies_or_is_applied(
        RUNTIME_APOLLO_ROOT,
        PROJECT_ROOT / "patches" / "apollo" / "planning_config_capco.patch",
    )


def test_bridge_start_forces_cpu_safe_runtime_environment():
    for script_path in bridge_paths("start.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "CUDA_VISIBLE_DEVICES=-1" in text
        assert "USE_GPU=0" in text


def test_bridge_start_exposes_built_cyber_python_wrappers():
    for script_path in bridge_paths("start.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "/apollo/bazel-bin/cyber/python/internal" in text


def test_bridge_start_exposes_bazel_built_plugins():
    for script_path in bridge_paths("start.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "APOLLO_PLUGIN_INDEX_PATH=/apollo/share/cyber_plugin_index" in text
        assert "APOLLO_PLUGIN_DESCRIPTION_PATH=/apollo" in text
        assert "APOLLO_PLUGIN_LIB_PATH=/apollo/bazel-bin:/apollo/lib:/apollo" in text


def test_bridge_start_exposes_full_apollo_runtime_environment():
    required_exports = [
        "APOLLO_CONF_PATH=/apollo",
        "APOLLO_DAG_PATH=/apollo",
        "APOLLO_FLAG_PATH=/apollo",
        "APOLLO_LAUNCH_PATH=/apollo",
        "APOLLO_MODEL_PATH=/apollo/modules/perception/data/models",
        "APOLLO_PLUGIN_SEARCH_IN_BAZEL_OUTPUT=1",
        "CYBER_PATH=/apollo/cyber",
    ]

    for script_path in bridge_paths("start.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "source /apollo/cyber/setup.bash" in text
        for required_export in required_exports:
            assert required_export in text


def test_bridge_start_normalizes_plugin_index_entries():
    for script_path in bridge_paths("start.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "normalize_plugin_index" in text
        assert "strip(\"\\r\\n\")" in text


def test_bridge_kill_script_handles_empty_processes_and_missing_logs():
    for script_path in bridge_paths("kill.sh"):
        text = script_path.read_text(encoding="utf-8")

        assert "rm -f" in text
        assert "xargs -r" in text
        assert "dreamview" in text
        assert "cyber_launch" in text


def test_bridge_publishes_ego_state_before_dreamview_routing():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "def _initialize_actor_publishers" in text
        assert "def _warmup_actor_state" in text
        assert text.index("self._warmup_actor_state(") < text.index(
            "self.dreamview_connection.enable_apollo"
        )


def test_bridge_uses_consistent_carla_to_apollo_heading():
    transform_paths = bridge_paths("utils", "transforms.py")
    heading_consumers = (
        bridge_paths("dreamview_carla", "dreamview.py")
        + bridge_paths("actor", "ego_vehicle.py")
        + bridge_paths("sensor", "gnss.py")
        + bridge_paths("sensor", "imu.py")
        + bridge_paths("sensor", "obstacle.py")
    )

    for transform_path in transform_paths:
        text = transform_path.read_text(encoding="utf-8")

        assert "def carla_rotation_to_cyber_heading" in text
        assert "yaw + 90" not in text

    for consumer_path in heading_consumers:
        text = consumer_path.read_text(encoding="utf-8")

        assert "carla_rotation_to_cyber_heading" in text


def test_bridge_perception_switch_can_be_overridden_for_diagnostics():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "CAPCO_APOLLO_PERCEPTION_SWITCH" in text
        assert "def _env_bool" in text


def test_bridge_publishes_apollo_clock_in_nanoseconds():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "def _clock_nanoseconds" in text
        assert "* 1_000_000_000" in text
        assert "Clock(clock=self._clock_nanoseconds(elapsed_seconds))" in text
        assert 'Clock(clock=int(self.timestamp["secs"]))' not in text


def test_bridge_publishes_empty_obstacles_when_truth_obstacles_are_disabled():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "obstacle_obj.update_null_obstacle()" in text
        assert text.index("if perception_switch is False:") < text.index(
            "else:\n            obstacle_obj.update_null_obstacle()"
        )


def test_bridge_sends_apollo9_lane_follow_command_directly():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "from utils import transforms as trans" in text
        assert "lane_follow_command_pb2" in text
        assert "command_status_pb2" in text
        assert '"/apollo/external_command/lane_follow"' in text
        assert "def _send_lane_follow_command" in text
        assert "LaneFollowCommand()" in text
        assert "command.mutable_end_pose" not in text
        assert "command.end_pose.x" in text
        assert "client.send_request(command)" in text
        method = text[
            text.index("def _send_lane_follow_command") : text.index(
                "def _update_actor_factor"
            )
        ]
        assert 'error_status = getattr(command_status_pb2, "ERROR", 3)' in method
        assert "status != error_status" in method
        assert (
            "self._publish_actor_state(ego_vehicle_obj, obstacle_obj, perception_switch)"
            in method
        )
        run_apollo_method = text[
            text.index("def run_apollo") : text.index("def _find_ego_vehicle")
        ]
        assert run_apollo_method.index(
            "self.dreamview_connection.enable_apollo"
        ) < run_apollo_method.index(
            "self._send_lane_follow_command(\n            ego_vehicle_obj"
        )


def test_apollo_lane_follow_stage_extends_bounds_for_carla_spawn_alignment():
    config_path = require_runtime_path(
        "modules",
        "planning",
        "scenarios",
        "lane_follow",
        "conf",
        "lane_follow_stage",
        "lane_follow_path.pb.txt",
    )

    text = config_path.read_text(encoding="utf-8")

    assert "is_extend_lane_bounds_to_include_adc: true" in text
    assert "extend_buffer: 0.5" in text


def test_apollo_destination_check_matches_leaderboard_completion_tolerance():
    config_path = require_runtime_path(
        "modules",
        "planning",
        "planning_component",
        "conf",
        "planning.conf",
    )

    text = config_path.read_text(encoding="utf-8")

    assert "--destination_check_distance=0.5" in text
    assert "--destination_check_distance=4.0" not in text


def test_apollo_planning_runtime_disables_heavy_debug_outputs():
    config_path = require_runtime_path(
        "modules",
        "planning",
        "planning_component",
        "conf",
        "planning.conf",
    )

    text = config_path.read_text(encoding="utf-8")

    assert "--enable_print_curve=false" in text
    assert "--enable_record_debug=false" in text
    assert "--export_chart=false" in text
    assert "--enable_print_curve=true" not in text
    assert "--export_chart=true" not in text


def test_bridge_logs_bounded_apollo_runtime_progress():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")
        assert "Bridge progress:" in text
        assert "self._publish_tick_count <= 5 or self._publish_tick_count % 50 == 0" in text
        assert "dest_dist=" in text

    for ego_path in bridge_paths("actor", "ego_vehicle.py"):
        text = ego_path.read_text(encoding="utf-8")
        assert "Apollo control applied:" in text
        assert "self.control_command_count <= 5 or self.control_command_count % 50 == 0" in text


def test_bridge_keeps_passive_world_tick_pacing_opt_in():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "CAPCO_APOLLO_PACE_BRIDGE_TICKS" in text
        assert "def _bridge_tick_pacing_enabled" in text
        assert "Bridge tick pacing disabled" in text
        assert "def _get_world_tick_period" in text
        assert "fixed_delta_seconds" in text
        assert "def _pace_world_tick" in text
        assert "time.monotonic()" in text
        publish_method = text[
            text.index("def _publish_actor_state") : text.index(
                "def _warmup_actor_state"
            )
        ]
        assert publish_method.index("self._pace_world_tick()") < publish_method.index(
            "self.world.tick()"
        )


def test_bridge_logs_bounded_apollo_routing_responses():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert '"/apollo/routing_response"' in text
        assert "def _routing_response_updated" in text
        assert "Apollo routing response:" in text
        assert "self._routing_response_count <= 5" in text
        assert "measurement=" in text
        assert "segments=[" in text


def test_bridge_logs_bounded_apollo_planning_diagnostics():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "planning_pb2" in text
        assert '"/apollo/planning"' in text
        assert "planning_pb2.ADCTrajectory" in text
        assert "def _planning_trajectory_updated" in text
        assert "Apollo planning trajectory:" in text
        assert "self._planning_trajectory_count <= 5" in text
        assert "total_path_length=" in text
        assert "reason_code=" in text
        assert "stop_point" in text
        assert "stop_heading" in text
        assert "estop_reason=" in text
        assert "planning_age=" in text
        assert "planning_has_points=" in text
        assert "plan_tracking=ego_apollo=" not in text


def test_bridge_can_publish_opt_in_green_traffic_light_detections_for_frozen_carla_lights():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "traffic_light_detection_pb2" in text
        assert '"/apollo/perception/traffic_light"' in text
        assert "CAPCO_APOLLO_ASSUME_TRAFFIC_LIGHTS_GREEN" in text
        assert "CAPCO_APOLLO_GREEN_TRAFFIC_LIGHT_IDS" in text
        assert "def _record_traffic_light_stop" in text
        assert "def _remember_green_traffic_light_id" in text
        assert "trajectory.decision.object_decision.decision" in text
        assert "def _publish_green_traffic_lights" in text
        assert "traffic_light_detection_pb2.TrafficLight.GREEN" in text
        assert 'prefix = "stop by "' in text
        assert 'traffic_light_id.startswith("TL_")' in text


def test_bridge_keeps_lane_follow_reissue_opt_in_when_planning_goes_stale():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "def _maybe_reissue_lane_follow_command" in text
        assert 'CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE' in text
        assert "self._lane_follow_reissue_enabled()" in text
        assert "planning_age < 5.0" in text
        assert "self._lane_follow_reissue_count >= 6" in text
        assert "now - self._last_lane_follow_reissue_time < 15.0" in text
        assert "Apollo planning stale; reissuing lane-follow command:" in text
        assert "def _filter_lane_follow_waypoints_ahead" in text
        assert "current_distance - 2.0" in text


def test_bridge_can_restart_modules_when_stale_planning_persists():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING" in text
        assert "def _stale_planning_restart_enabled" in text
        assert "def _maybe_restart_modules_for_stale_planning" in text
        assert "Apollo planning stale; restarting modules and resending lane-follow command:" in text
        assert "self.dreamview_connection.disable_module(\"Control\")" in text
        assert "self.dreamview_connection.disable_module(\"Planning\")" in text
        assert "self.dreamview_connection.enable_module(\"Prediction\")" in text
        assert "self.dreamview_connection.enable_module(\"Control\")" in text


def test_apollo_agent_forwards_perception_switch_to_bridge_container():
    agent_path = require_leaderboard_agent()
    text = agent_path.read_text(encoding="utf-8")

    assert "CAPCO_APOLLO_PERCEPTION_SWITCH" in text
    assert "CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS" in text
    assert "CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE" in text
    assert "CAPCO_APOLLO_ASSUME_TRAFFIC_LIGHTS_GREEN" in text
    assert "CAPCO_APOLLO_GREEN_TRAFFIC_LIGHT_IDS" in text
    assert "CAPCO_APOLLO_PACE_BRIDGE_TICKS" in text
    assert "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR" in text
    assert "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING" in text
    assert "CAPCO_APOLLO_STEERING_TARGET_SIGN" in text
    assert "CAPCO_APOLLO_MAX_ABS_STEER" in text
    assert "-e" in text
    assert "_get_container_env_flags" in text


def test_apollo_agent_forwards_intermediate_route_waypoints_to_bridge():
    agent_path = require_leaderboard_agent()
    text = agent_path.read_text(encoding="utf-8")
    patch = (PROJECT_ROOT / "patches" / "leaderboard" / "apollo_agent_capco.patch").read_text(
        encoding="utf-8"
    )

    for source in (text, patch):
        assert "CAPCO_APOLLO_ROUTE_WAYPOINTS_JSON" in source
        assert "runtime_route_waypoints.json" in source
        assert "DEFAULT_APOLLO_ROUTE_WAYPOINT_SPACING_METERS = 40.0" in source
        assert "def _sample_route_waypoints" in source
        assert "def _write_route_waypoint_file" in source
        assert "def _normalize_heading_radians" in source
        assert "math.radians(-transform.rotation.yaw)" in source
        assert "APOLLO_ROUTE_WAYPOINT_ENV" in source


def test_apollo_agent_synthesizes_waypoints_for_two_point_route_probes():
    agent_path = require_leaderboard_agent()
    text = agent_path.read_text(encoding="utf-8")
    patch = (PROJECT_ROOT / "patches" / "leaderboard" / "apollo_agent_capco.patch").read_text(
        encoding="utf-8"
    )

    for source in (text, patch):
        assert "def _sample_two_point_route_waypoints" in source
        assert "len(global_plan_world_coord) == 2" in source
        assert "source_distance_m" in source
        assert "math.atan2(delta_y, delta_x)" in source


def test_apollo_agent_clears_intermediate_waypoint_file_without_missing_ok():
    agent_path = require_leaderboard_agent()
    agent_text = agent_path.read_text(encoding="utf-8")
    patch_text = (PROJECT_ROOT / "patches" / "leaderboard" / "apollo_agent_capco.patch").read_text(
        encoding="utf-8"
    )

    for source in (agent_text, patch_text):
        assert "unlink(missing_ok=True)" not in source
        assert "waypoint_path = self._route_waypoint_host_path()" in source
        assert "if waypoint_path.exists():" in source
        assert "waypoint_path.unlink()" in source


def test_bridge_adds_intermediate_waypoints_to_lane_follow_command():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert "def _load_lane_follow_waypoints" in text
        assert 'CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS' in text
        assert "self._route_waypoints_enabled()" in text
        assert "CAPCO_APOLLO_ROUTE_WAYPOINTS_JSON" in text
        assert "command.way_point.add()" in text
        assert "intermediate_waypoints=" in text
        assert "command_waypoint.heading" in text


def test_ego_vehicle_uses_verified_direct_control_mapping():
    for ego_path in bridge_paths("actor", "ego_vehicle.py"):
        text = ego_path.read_text(encoding="utf-8")

        assert "CAPCO_APOLLO_STEERING_GAIN" not in text
        assert "CAPCO_APOLLO_THROTTLE_GAIN" not in text
        assert "vehicle_control.throttle = cyber_vehicle_control.throttle / 100.0" in text
        assert "apply_low_speed_throttle_floor" in text
        assert "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR" in text
        assert "self.left_turn_ratio = 1" in text
        assert "self.right_turn_ratio = 1" in text


def test_apollo_agent_compensates_destination_for_apollo_front_bumper_stop():
    agent_path = require_leaderboard_agent()
    text = agent_path.read_text(encoding="utf-8")

    assert ".next(10)" not in text
    assert "DEFAULT_APOLLO_DESTINATION_EXTENSION_METERS = 5.0" in text
    assert "CAPCO_APOLLO_DESTINATION_EXTENSION_METERS" in text
    assert "dest_lc = dest_tf.location" in text
    assert "dest_yaw = dest_tf.rotation.yaw" in text
    assert "forward = dest_tf.get_forward_vector()" in text
    assert "apollo_dest_lc = carla.Location(" in text
    assert "self.x = apollo_dest_lc.x" in text
