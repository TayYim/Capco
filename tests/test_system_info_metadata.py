import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from models.configuration import ConfigurationStatus  # noqa: E402
from services import parameter_service as parameter_service_module  # noqa: E402


def test_system_info_reports_uptime_active_experiments_and_new_metadata(monkeypatch):
    service = parameter_service_module.ParameterService()

    async def fake_status():
        return ConfigurationStatus(
            is_valid=True,
            carla_available=True,
            apollo_available=False,
            parameter_ranges_loaded=True,
            output_directory_writable=True,
            errors=[],
            warnings=[],
        )

    monkeypatch.setattr(service, "get_configuration_status", fake_status)
    monkeypatch.setattr(parameter_service_module, "SERVER_START_MONOTONIC", 100.0)
    monkeypatch.setattr(parameter_service_module.time, "monotonic", lambda: 465.5)

    fake_experiment_service = SimpleNamespace(
        active_experiments={
            "running": object(),
            "already-done": SimpleNamespace(done=lambda: True),
        }
    )
    monkeypatch.setattr(
        "services.experiment_service.get_experiment_service",
        lambda: fake_experiment_service,
    )

    info = asyncio.run(service.get_system_info())

    assert info.uptime == 365.5
    assert info.active_experiments == 1
    assert {"de", "sa", "bo"}.issubset(
        {method.name for method in info.available_search_methods if method.is_available}
    )
    custom_reward = next(
        reward for reward in info.available_reward_functions if reward.name == "custom"
    )
    assert "formula" in custom_reward.parameters
    assert "min_ttc" in custom_reward.variables
