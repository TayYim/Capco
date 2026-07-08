import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from api.routes import results as results_route  # noqa: E402
from models.api import FileInfo, VideoArtifactInfo  # noqa: E402


class FakeFileService:
    async def list_experiment_files(self, experiment_id: str):
        assert experiment_id == "exp-1"
        return [
            FileInfo(
                name="best_solution.json",
                size=202,
                modified="2026-06-09T20:26:33.927845",
                type="application/json",
            )
        ]


def test_results_files_endpoint_serializes_file_info_models():
    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeFileService()
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get("/api/results/files/exp-1")

    assert response.status_code == 200
    assert response.json() == [
        {
            "name": "best_solution.json",
            "size": 202,
            "modified": "2026-06-09T20:26:33.927845",
            "type": "application/json",
        }
    ]


class FakeVideoFileService:
    def __init__(self, video_path: Path | None = None):
        self.video_path = video_path

    async def get_experiment_video(self, experiment_id: str):
        assert experiment_id == "exp-1"
        if not self.video_path:
            return VideoArtifactInfo(
                available=False,
                status="missing",
                artifact_id=None,
                label=None,
                iteration=None,
                run_number=None,
                message="No browser-playable simulation video artifact is available for this experiment.",
            )

        return VideoArtifactInfo(
            available=True,
            status="ready",
            artifact_id="combined",
            label="Combined simulation",
            iteration=None,
            run_number=None,
            filename=self.video_path.name,
            size=self.video_path.stat().st_size,
            modified="2026-06-09T20:26:33.927845",
            mime_type="video/mp4",
            stream_url="/api/results/video/exp-1/stream",
            message=None,
        )

    async def get_experiment_video_file(self, experiment_id: str):
        assert experiment_id == "exp-1"
        return self.video_path

    async def list_experiment_video_artifacts(self, experiment_id: str):
        assert experiment_id == "exp-1"
        if not self.video_path:
            return []
        return [
            VideoArtifactInfo(
                available=True,
                status="ready",
                artifact_id="run_0001",
                label="Run 1",
                iteration=None,
                run_number=1,
                filename="run_0001.mp4",
                size=self.video_path.stat().st_size,
                modified="2026-06-09T20:26:33.927845",
                mime_type="video/mp4",
                stream_url="/api/results/video/exp-1/artifacts/run_0001/stream",
                message=None,
            )
        ]

    async def get_experiment_video_artifact_file(self, experiment_id: str, artifact_id: str):
        assert experiment_id == "exp-1"
        if artifact_id != "run_0001":
            return None
        return self.video_path

    async def get_file_path(self, experiment_id: str, filename: str):
        assert experiment_id == "exp-1"
        assert filename == "simulation.mp4"
        return self.video_path


class FakeExperimentService:
    def __init__(self, exists: bool = True):
        self.exists = exists

    async def get_experiment(self, experiment_id: str):
        return {"id": experiment_id} if self.exists else None


def test_video_metadata_returns_unavailable_without_toasting_404():
    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService()
    app.dependency_overrides[results_route.get_experiment_service] = lambda: FakeExperimentService()
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get("/api/results/video/exp-1")

    assert response.status_code == 200
    assert response.json() == {
        "available": False,
        "status": "missing",
        "artifact_id": None,
        "label": None,
        "iteration": None,
        "run_number": None,
        "filename": None,
        "size": None,
        "modified": None,
        "mime_type": None,
        "stream_url": None,
        "message": "No browser-playable simulation video artifact is available for this experiment.",
    }


def test_video_metadata_returns_ready_artifact(tmp_path):
    video_path = tmp_path / "simulation.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.dependency_overrides[results_route.get_experiment_service] = lambda: FakeExperimentService()
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get("/api/results/video/exp-1")

    assert response.status_code == 200
    assert response.json()["available"] is True
    assert response.json()["artifact_id"] == "combined"
    assert response.json()["filename"] == "simulation.mp4"
    assert response.json()["mime_type"] == "video/mp4"
    assert response.json()["stream_url"] == "/api/results/video/exp-1/stream"


def test_video_metadata_returns_not_found_for_unknown_experiment():
    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService()
    app.dependency_overrides[results_route.get_experiment_service] = lambda: FakeExperimentService(exists=False)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get("/api/results/video/exp-1")

    assert response.status_code == 404
    assert response.json()["detail"] == "Experiment exp-1 not found"


def test_video_stream_supports_range_requests(tmp_path):
    video_path = tmp_path / "simulation.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/results/video/exp-1/stream", headers={"Range": "bytes=2-5"})

    assert response.status_code == 206
    assert response.content == b"2345"
    assert response.headers["content-range"] == "bytes 2-5/10"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-type"].startswith("video/mp4")


def test_video_stream_rejects_invalid_ranges(tmp_path):
    video_path = tmp_path / "simulation.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/results/video/exp-1/stream",
        headers={"Range": "bytes=20-30"},
    )

    assert response.status_code == 416
    assert response.headers["content-range"] == "bytes */10"


def test_video_artifacts_endpoint_lists_per_run_videos(tmp_path):
    video_path = tmp_path / "run_0001.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.dependency_overrides[results_route.get_experiment_service] = lambda: FakeExperimentService()
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get("/api/results/video/exp-1/artifacts")

    assert response.status_code == 200
    assert response.json()[0]["artifact_id"] == "run_0001"
    assert response.json()[0]["iteration"] is None
    assert response.json()[0]["run_number"] == 1
    assert response.json()[0]["stream_url"] == "/api/results/video/exp-1/artifacts/run_0001/stream"


def test_selected_video_artifact_stream_supports_range_requests(tmp_path):
    video_path = tmp_path / "run_0001.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/results/video/exp-1/artifacts/run_0001/stream",
        headers={"Range": "bytes=-4"},
    )

    assert response.status_code == 206
    assert response.content == b"6789"
    assert response.headers["content-range"] == "bytes 6-9/10"


def test_selected_video_artifact_stream_rejects_unknown_artifacts(tmp_path):
    video_path = tmp_path / "run_0001.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/results/video/exp-1/artifacts/missing/stream"
    )

    assert response.status_code == 404


def test_download_video_file_uses_browser_playable_media_type(tmp_path):
    video_path = tmp_path / "simulation.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/results/download/exp-1/simulation.mp4"
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")


def test_download_video_file_supports_range_requests(tmp_path):
    video_path = tmp_path / "simulation.mp4"
    video_path.write_bytes(b"0123456789")

    app = FastAPI()
    app.dependency_overrides[results_route.get_file_service] = lambda: FakeVideoFileService(video_path)
    app.include_router(results_route.router, prefix="/api")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/results/download/exp-1/simulation.mp4",
        headers={"Range": "bytes=2-5"},
    )

    assert response.status_code == 206
    assert response.content == b"2345"
    assert response.headers["content-range"] == "bytes 2-5/10"
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-type"].startswith("video/mp4")
