import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))


from sim_runner import load_env_config, resolve_carla_path  # noqa: E402


def test_load_env_config_reads_project_carla_root():
    env = load_env_config(PROJECT_ROOT / "env_config.json")

    assert Path(env["CARLA_ROOT"]) == PROJECT_ROOT / "dependencies" / "CARLA_0.9.15"


def test_resolve_carla_path_prefers_runtime_override(monkeypatch, tmp_path):
    override = tmp_path / "CARLA_override"
    monkeypatch.setenv("FUZZING_CARLA_PATH", str(override))

    assert resolve_carla_path(PROJECT_ROOT) == override
