import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


from src.backend.core.config import Settings  # noqa: E402


def test_backend_settings_default_to_project_env_config(monkeypatch):
    monkeypatch.delenv("FUZZING_PROJECT_ROOT", raising=False)
    monkeypatch.delenv("FUZZING_CARLA_PATH", raising=False)

    settings = Settings()

    assert settings.project_root == str(PROJECT_ROOT)
    assert settings.carla_path == str(PROJECT_ROOT / "dependencies" / "CARLA_0.9.15")
