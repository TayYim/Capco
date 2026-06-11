import logging
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))

import sim_runner  # noqa: E402
from sim_runner import ScenarioFuzzer  # noqa: E402


def _minimal_fuzzer(tmp_path: Path) -> ScenarioFuzzer:
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.route_id = "1"
    fuzzer.route_file = "default"
    fuzzer.agent = "ba"
    fuzzer.timeout_seconds = 30
    fuzzer.output_dir = tmp_path
    fuzzer.script_dir = Path("/workspace/src/simulation")
    fuzzer.record_video = True
    fuzzer.video_frame_stride = 7
    fuzzer.video_fps = 12
    fuzzer.logger = logging.getLogger("test_simulation_video_capture")
    return fuzzer


class FakeSimulationProcess:
    pid = 12345

    def __init__(self, returncode: int = 0):
        self.returncode = returncode

    def wait(self, timeout=None):
        return self.returncode


def _patch_successful_simulation(monkeypatch, captured: dict):
    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs["env"]
        captured["kwargs"] = kwargs
        return FakeSimulationProcess(returncode=0)

    monkeypatch.setattr(sim_runner.subprocess, "Popen", fake_popen)


def test_run_simulation_sets_video_capture_environment(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(3) == 0

    frame_dir = tmp_path / "video_frames" / "run_0003"
    assert captured["env"]["CAPCO_VIDEO_FRAME_DIR"] == str(frame_dir)
    assert captured["env"]["CAPCO_VIDEO_SENSOR_ID"] == "Left"
    assert captured["env"]["CAPCO_VIDEO_FRAME_STRIDE"] == "7"
    assert captured["env"]["CAPCO_VIDEO_MAX_FRAMES"] == "360"
    assert frame_dir.is_dir()


def test_run_simulation_can_disable_video_capture(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.record_video = False
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert "CAPCO_VIDEO_FRAME_DIR" not in captured["env"]
    assert not (tmp_path / "video_frames").exists()


def test_run_simulation_sets_unique_apollo_agent_log(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.agent = "apollo"
    fuzzer.record_video = False
    fuzzer._is_apollo_container_running = lambda: True
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(2) == 0

    assert captured["env"]["CAPCO_APOLLO_AGENT_LOG"] == str(
        tmp_path / "runs" / "run_0002" / "apollo_agent.log"
    )


def test_run_simulation_sets_route_probe_apollo_runtime_defaults(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.agent = "apollo"
    fuzzer.record_video = False
    fuzzer.route_id = "3"
    fuzzer.route_file = "capco_route3_no_scenarios_probe"
    fuzzer._is_apollo_container_running = lambda: True
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert captured["env"]["CAPCO_APOLLO_PERCEPTION_SWITCH"] == "1"
    assert captured["env"]["CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS"] == "0"
    assert captured["env"]["CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE"] == "1"
    assert captured["env"]["CAPCO_APOLLO_RESTART_ON_STALE_PLANNING"] == "1"
    assert captured["env"]["CAPCO_APOLLO_PACE_BRIDGE_TICKS"] == "1"
    assert captured["env"]["CAPCO_APOLLO_ROUTE_WAYPOINT_SPACING_METERS"] == "20"
    assert captured["env"]["CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR"] == "0.6"
    assert captured["env"]["CAPCO_APOLLO_LOW_SPEED_THRESHOLD_MPS"] == "0.6"
    assert captured["env"]["CAPCO_APOLLO_LOW_SPEED_MIN_DESTINATION_DISTANCE_M"] == "0"
    assert captured["env"]["CAPCO_APOLLO_STEERING_TARGET_SIGN"] == "1"
    assert captured["env"]["CAPCO_APOLLO_MAX_ABS_STEER"] == "0.05"


def test_run_simulation_sets_route2_legacy_steering_sign(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.agent = "apollo"
    fuzzer.record_video = False
    fuzzer.route_id = "2"
    fuzzer.route_file = "capco_route2_no_scenarios_probe"
    fuzzer._is_apollo_container_running = lambda: True
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert captured["env"]["CAPCO_APOLLO_STEERING_TARGET_SIGN"] == "-1"
    assert captured["env"]["CAPCO_APOLLO_MAX_ABS_STEER"] == "0.05"


def test_run_simulation_does_not_override_user_apollo_runtime_env(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.agent = "apollo"
    fuzzer.record_video = False
    fuzzer.route_id = "2"
    fuzzer.route_file = "capco_route2_no_scenarios_probe"
    fuzzer._is_apollo_container_running = lambda: True
    monkeypatch.setenv("CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR", "0.0")
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert captured["env"]["CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR"] == "0.0"


def test_run_simulation_starts_new_session_without_preexec_fn(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    captured = {}

    _patch_successful_simulation(monkeypatch, captured)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert captured["kwargs"]["start_new_session"] is True
    assert "preexec_fn" not in captured["kwargs"]


def test_run_simulation_timeout_terminates_process_group_and_restarts_apollo(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    fuzzer.agent = "apollo"
    fuzzer.record_video = False
    fuzzer.timeout_seconds = 5
    fuzzer._is_apollo_container_running = lambda: True
    restarts = []
    fuzzer._restart_apollo_container = lambda: restarts.append("restart")
    terminated = []
    fuzzer._terminate_process_group = lambda process: terminated.append(process)

    class TimeoutProcess:
        pid = 12345

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired(cmd="simulate_apollo", timeout=timeout)

    process = TimeoutProcess()
    captured = {}

    def fake_popen(cmd, **kwargs):
        captured["kwargs"] = kwargs
        return process

    monkeypatch.setattr(sim_runner.subprocess, "Popen", fake_popen)

    assert fuzzer.run_simulation_with_timeout(4) == 124
    assert captured["kwargs"]["start_new_session"] is True
    assert "preexec_fn" not in captured["kwargs"]
    assert terminated == [process]
    assert restarts == ["restart"]


def test_terminate_process_group_escalates_when_group_survives_wrapper_exit(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    process = FakeSimulationProcess(returncode=0)
    pgid = 54321
    calls = []

    monkeypatch.setattr(sim_runner.os, "getpgid", lambda pid: pgid)

    def fake_killpg(target_pgid, sig):
        calls.append((target_pgid, sig))

    monkeypatch.setattr(sim_runner.os, "killpg", fake_killpg)

    fuzzer._terminate_process_group(process, grace_seconds=0)

    assert (pgid, signal.SIGTERM) in calls
    assert (pgid, signal.SIGKILL) in calls


def test_terminate_process_group_uses_process_pid_when_launcher_was_reaped(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    process = FakeSimulationProcess(returncode=0)
    calls = []

    def reaped_launcher(pid):
        raise ProcessLookupError

    monkeypatch.setattr(sim_runner.os, "getpgid", reaped_launcher)

    def fake_killpg(target_pgid, sig):
        calls.append((target_pgid, sig))

    monkeypatch.setattr(sim_runner.os, "killpg", fake_killpg)

    fuzzer._terminate_process_group(process, grace_seconds=0)

    assert calls[0] == (process.pid, signal.SIGTERM)


def test_create_simulation_video_compresses_frames_and_removes_raw_frames(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    frame_dir = tmp_path / "video_frames" / "run_0001"
    frame_dir.mkdir(parents=True)
    for index in range(2):
        (frame_dir / f"frame_{index:06d}.png").write_bytes(b"png")

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"mp4")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("src.simulation.sim_runner.shutil.which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr("src.simulation.sim_runner.subprocess.run", fake_run)

    video_path = fuzzer._create_simulation_video()

    assert video_path == tmp_path / "simulation.mp4"
    assert video_path.read_bytes() == b"mp4"
    assert "-framerate" in captured["cmd"]
    assert "12" in captured["cmd"]
    assert not (tmp_path / "video_frames").exists()


def test_create_simulation_video_creates_per_run_artifacts_before_cleanup(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    for run_num in (1, 2):
        frame_dir = tmp_path / "video_frames" / f"run_{run_num:04d}"
        frame_dir.mkdir(parents=True)
        for index in range(2):
            (frame_dir / f"frame_{index:06d}.png").write_bytes(b"png")

    outputs = []

    def fake_run(cmd, **kwargs):
        output_path = Path(cmd[-1])
        outputs.append(output_path)
        output_path.write_bytes(output_path.name.encode("utf-8"))
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("src.simulation.sim_runner.shutil.which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr("src.simulation.sim_runner.subprocess.run", fake_run)

    video_path = fuzzer._create_simulation_video()

    assert video_path == tmp_path / "simulation.mp4"
    assert (tmp_path / "videos" / "run_0001.mp4").read_bytes() == b"run_0001.tmp.mp4"
    assert (tmp_path / "videos" / "run_0002.mp4").read_bytes() == b"run_0002.tmp.mp4"
    assert (tmp_path / "simulation.mp4").read_bytes() == b"simulation.tmp.mp4"
    assert len(outputs) == 3
    assert not (tmp_path / "video_frames").exists()


def test_create_simulation_video_removes_empty_frame_tree(tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    (tmp_path / "video_frames" / "run_0001").mkdir(parents=True)

    assert fuzzer._create_simulation_video() is None
    assert not (tmp_path / "video_frames").exists()


def test_create_simulation_video_removes_frames_when_ffmpeg_is_missing(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    frame_dir = tmp_path / "video_frames" / "run_0001"
    frame_dir.mkdir(parents=True)
    (frame_dir / "frame_000000.png").write_bytes(b"png")

    monkeypatch.setattr("src.simulation.sim_runner.shutil.which", lambda name: None)

    assert fuzzer._create_simulation_video() is None
    assert not (tmp_path / "video_frames").exists()


def test_create_simulation_video_removes_frames_when_ffmpeg_fails(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    frame_dir = tmp_path / "video_frames" / "run_0001"
    frame_dir.mkdir(parents=True)
    (frame_dir / "frame_000000.png").write_bytes(b"png")

    def fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stderr="encode failed")

    monkeypatch.setattr("src.simulation.sim_runner.shutil.which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr("src.simulation.sim_runner.subprocess.run", fake_run)

    assert fuzzer._create_simulation_video() is None
    assert not (tmp_path / "simulation.mp4").exists()
    assert not (tmp_path / "video_frames").exists()
