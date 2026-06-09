import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from api.routes import results as results_route  # noqa: E402
from models.api import FileInfo  # noqa: E402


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
