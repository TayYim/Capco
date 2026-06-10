import sys
from pathlib import Path
from types import SimpleNamespace
import asyncio


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from services import experiment_service as experiment_service_module  # noqa: E402
from services.file_service import FileService  # noqa: E402


def test_video_lookup_uses_recorded_output_directory(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "experiment_exp-1"
    output_dir.mkdir(parents=True)
    video_path = output_dir / "simulation.mp4"
    video_path.write_bytes(b"video")

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "output_directory": str(output_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)
    monkeypatch.setattr(
        "services.file_service.get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    video = FileService().get_experiment_video_sync("exp-1")

    assert video.available is True
    assert video.filename == "simulation.mp4"
    assert video.mime_type == "video/mp4"


def test_video_lookup_does_not_use_unrelated_latest_fuzzing_directory(monkeypatch, tmp_path):
    recorded_dir = tmp_path / "output" / "experiment_exp-1"
    recorded_dir.mkdir(parents=True)
    unrelated_dir = tmp_path / "output" / "fuzzing_unrelated_latest"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "simulation.mp4").write_bytes(b"wrong-video")

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "output_directory": str(recorded_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)
    monkeypatch.setattr(
        "services.file_service.get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    video = FileService().get_experiment_video_sync("exp-1")

    assert video.available is False
    assert video.status == "missing"


def test_video_lookup_reports_running_state_before_artifact_exists(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "experiment_exp-1"
    output_dir.mkdir(parents=True)

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "status": "running",
                "output_directory": str(output_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)

    video = FileService().get_experiment_video_sync("exp-1")

    assert video.available is False
    assert video.status == "running"
    assert video.message == "Simulation video will appear when a compressed artifact is available."


def test_video_artifact_lookup_lists_per_run_videos(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "experiment_exp-1"
    videos_dir = output_dir / "videos"
    videos_dir.mkdir(parents=True)
    (videos_dir / "run_0001.mp4").write_bytes(b"run-1")
    (videos_dir / "run_0002.mp4").write_bytes(b"run-2")
    (output_dir / "simulation.mp4").write_bytes(b"combined")

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "output_directory": str(output_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)

    artifacts = FileService().get_experiment_video_artifacts_sync("exp-1")

    assert [artifact.artifact_id for artifact in artifacts] == ["run_0001", "run_0002", "combined"]
    assert artifacts[0].iteration is None
    assert artifacts[0].run_number == 1
    assert artifacts[0].label == "Run 1"
    assert artifacts[0].stream_url == "/api/results/video/exp-1/artifacts/run_0001/stream"
    assert artifacts[2].filename == "simulation.mp4"


def test_video_artifact_file_lookup_rejects_unknown_and_path_like_ids(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "experiment_exp-1"
    videos_dir = output_dir / "videos"
    videos_dir.mkdir(parents=True)
    expected = videos_dir / "run_0001.mp4"
    expected.write_bytes(b"run-1")

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "output_directory": str(output_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)

    file_service = FileService()

    assert file_service.get_experiment_video_artifact_file_sync("exp-1", "run_0001") == expected
    assert file_service.get_experiment_video_artifact_file_sync("exp-1", "../run_0001") is None
    assert file_service.get_experiment_video_artifact_file_sync("exp-1", "missing") is None


def test_video_artifact_listing_skips_symlink_escape(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "experiment_exp-1"
    videos_dir = output_dir / "videos"
    videos_dir.mkdir(parents=True)
    (videos_dir / "run_0001.mp4").write_bytes(b"run-1")
    outside_video = tmp_path / "outside.mp4"
    outside_video.write_bytes(b"outside")
    (videos_dir / "run_0002.mp4").symlink_to(outside_video)

    service = SimpleNamespace(
        experiment_status={
            "exp-1": {
                "output_directory": str(output_dir),
            }
        }
    )
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)

    artifacts = FileService().get_experiment_video_artifacts_sync("exp-1")

    assert [artifact.artifact_id for artifact in artifacts] == ["run_0001"]
    assert FileService().get_experiment_video_artifact_file_sync("exp-1", "run_0002") is None


def test_file_listing_does_not_use_unrelated_latest_fuzzing_directory(monkeypatch, tmp_path):
    unrelated_dir = tmp_path / "output" / "fuzzing_unrelated_latest"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "simulation.mp4").write_bytes(b"wrong-video")
    (unrelated_dir / "best_solution.json").write_text("{}", encoding="utf-8")

    service = SimpleNamespace(experiment_status={})
    monkeypatch.setattr(experiment_service_module, "get_experiment_service", lambda: service)

    file_service = FileService()
    file_service.output_base_dir = tmp_path / "output"

    assert asyncio.run(file_service.list_experiment_files("missing-exp")) is None
