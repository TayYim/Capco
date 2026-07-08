from pathlib import Path
import subprocess


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_capture_method():
    source = PROJECT_ROOT / "dependencies" / "leaderboard" / "leaderboard" / "envs" / "sensor_interface.py"
    namespace = {
        "os": __import__("os"),
        "logging": __import__("logging"),
        "_VIDEO_FRAME_COUNTS": {},
        "_VIDEO_CAPTURE_WARNED": set(),
    }
    lines = source.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("    def _capture_video_frame"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("    def _parse_lidar_cb"))
    function_source = "\n".join(line[4:] for line in lines[start:end])
    exec(function_source, namespace)
    return namespace["_capture_video_frame"], namespace


class FakeImage:
    def __init__(self, frame):
        self.frame = frame
        self.saved_paths = []

    def save_to_disk(self, path):
        self.saved_paths.append(path)
        Path(path).write_text("frame", encoding="utf-8")


def test_leaderboard_capture_writes_strided_selected_sensor_frames(monkeypatch, tmp_path):
    capture, namespace = _load_capture_method()
    monkeypatch.setenv("CAPCO_VIDEO_FRAME_DIR", str(tmp_path))
    monkeypatch.setenv("CAPCO_VIDEO_SENSOR_ID", "Left")
    monkeypatch.setenv("CAPCO_VIDEO_FRAME_STRIDE", "5")
    monkeypatch.setenv("CAPCO_VIDEO_MAX_FRAMES", "1")

    skipped = FakeImage(frame=9)
    wrong_sensor = FakeImage(frame=10)
    captured = FakeImage(frame=10)
    capped = FakeImage(frame=15)

    capture(object(), skipped, "Left")
    capture(object(), wrong_sensor, "Right")
    capture(object(), captured, "Left")
    capture(object(), capped, "Left")

    assert skipped.saved_paths == []
    assert wrong_sensor.saved_paths == []
    assert len(captured.saved_paths) == 1
    assert capped.saved_paths == []
    assert (tmp_path / "frame_000000.png").read_text(encoding="utf-8") == "frame"
    assert namespace["_VIDEO_FRAME_COUNTS"][(str(tmp_path), "Left")] == 1


def test_persisted_leaderboard_video_capture_patch_applies_to_clean_checkout(tmp_path):
    source_checkout = PROJECT_ROOT / "dependencies" / "leaderboard"
    patch_file = PROJECT_ROOT / "patches" / "leaderboard" / "video_capture_sensor_interface.patch"
    clean_checkout = tmp_path / "leaderboard"

    subprocess.run(
        ["git", "clone", "--quiet", "--no-checkout", str(source_checkout), str(clean_checkout)],
        check=True,
    )
    subprocess.run(["git", "checkout", "--quiet", "HEAD", "--", "."], cwd=clean_checkout, check=True)

    subprocess.run(["git", "apply", "--check", str(patch_file)], cwd=clean_checkout, check=True)
    subprocess.run(["git", "apply", str(patch_file)], cwd=clean_checkout, check=True)

    patched_source = (clean_checkout / "leaderboard" / "envs" / "sensor_interface.py").read_text(encoding="utf-8")
    assert "CAPCO_VIDEO_FRAME_DIR" in patched_source
    assert "self._data_provider.update_sensor(tag, array, image.frame)\n        self._capture_video_frame(image, tag)" in patched_source
