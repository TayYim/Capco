import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from api.websockets import console_logs  # noqa: E402


def test_websocket_log_lookup_uses_service_recorded_output_directory(monkeypatch, tmp_path):
    output_dir = tmp_path / "output" / "fuzzing_default_1_random_20260609_173849"
    output_dir.mkdir(parents=True)
    log_file = output_dir / "fuzzing.log"
    log_file.write_text("Simulation completed successfully\n", encoding="utf-8")

    async def service_candidates(experiment_id: str):
        assert experiment_id == "exp-1"
        return [output_dir / "fuzzing.log"]

    monkeypatch.setattr(console_logs, "_service_log_candidates", service_candidates)
    monkeypatch.setattr(
        console_logs,
        "get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    assert asyncio.run(console_logs._find_log_file("exp-1")) == log_file


def test_websocket_log_lookup_does_not_use_unrelated_fuzzing_log(monkeypatch, tmp_path):
    unrelated_dir = tmp_path / "output" / "fuzzing_unrelated_latest"
    unrelated_dir.mkdir(parents=True)
    (unrelated_dir / "fuzzing.log").write_text("unrelated\n", encoding="utf-8")

    async def no_service_candidates(experiment_id: str):
        return []

    monkeypatch.setattr(console_logs, "_service_log_candidates", no_service_candidates)
    monkeypatch.setattr(
        console_logs,
        "get_settings",
        lambda: SimpleNamespace(project_root=str(tmp_path), output_dir="output"),
    )

    assert asyncio.run(console_logs._find_log_file("exp-1")) is None
