import logging
import sys
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))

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


def test_run_simulation_sets_video_capture_environment(monkeypatch, tmp_path):
    fuzzer = _minimal_fuzzer(tmp_path)
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs["env"]
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("src.simulation.sim_runner.subprocess.run", fake_run)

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

    def fake_run(cmd, **kwargs):
        captured["env"] = kwargs["env"]
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("src.simulation.sim_runner.subprocess.run", fake_run)

    assert fuzzer.run_simulation_with_timeout(1) == 0

    assert "CAPCO_VIDEO_FRAME_DIR" not in captured["env"]
    assert not (tmp_path / "video_frames").exists()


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
