import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from api.routes import experiments as experiments_route  # noqa: E402


class FakeExperimentService:
    def __init__(self, output_directory: str | None):
        self.output_directory = output_directory

    async def get_experiment(self, experiment_id: str):
        return SimpleNamespace(
            id=experiment_id,
            status="completed",
            output_directory=self.output_directory,
        )


def test_experiment_logs_use_recorded_output_directory(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "fuzzing_default_1_random_20260609_165958"
    output_dir.mkdir(parents=True)
    (output_dir / "fuzzing.log").write_text(
        "old line\nSimulation completed successfully\n",
        encoding="utf-8",
    )

    unrelated_dir = tmp_path / "output" / "fuzzing_unrelated_latest"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "fuzzing.log").write_text("unrelated failure\n", encoding="utf-8")

    monkeypatch.setattr(
        experiments_route,
        "get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    logs = asyncio.run(
        experiments_route.get_experiment_logs_simple(
            "exp-1",
            lines=1,
            experiment_service=FakeExperimentService(str(output_dir)),
        )
    )

    assert logs == [("Simulation completed successfully", "INFO")]


def test_experiment_logs_do_not_fall_back_to_unrelated_latest_fuzzing_log(monkeypatch, tmp_path):
    unrelated_dir = tmp_path / "output" / "fuzzing_unrelated_latest"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "fuzzing.log").write_text("unrelated failure\n", encoding="utf-8")

    monkeypatch.setattr(
        experiments_route,
        "get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    logs = asyncio.run(
        experiments_route.get_experiment_logs_simple(
            "exp-1",
            lines=100,
            experiment_service=FakeExperimentService(None),
        )
    )

    assert logs == []
