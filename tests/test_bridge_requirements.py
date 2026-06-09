from pathlib import Path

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
    assert "git -C \"${LEADERBOARD_DIR}\" apply" in apply_script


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
        assert text.index("self.dreamview_connection.enable_apollo") < text.index(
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


def test_bridge_logs_bounded_apollo_routing_responses():
    for bridge_path in bridge_paths("run_osg.py"):
        text = bridge_path.read_text(encoding="utf-8")

        assert '"/apollo/routing_response"' in text
        assert "def _routing_response_updated" in text
        assert "Apollo routing response:" in text
        assert "self._routing_response_count <= 5" in text
        assert "measurement=" in text
        assert "segments=[" in text


def test_apollo_agent_forwards_perception_switch_to_bridge_container():
    agent_path = require_leaderboard_agent()
    text = agent_path.read_text(encoding="utf-8")

    assert "CAPCO_APOLLO_PERCEPTION_SWITCH" in text
    assert "-e" in text
    assert "_get_container_env_flags" in text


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
