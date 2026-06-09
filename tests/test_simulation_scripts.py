from pathlib import Path
import json


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_leaderboard_launch_scripts_discover_carla_egg():
    for script_name in ("simulate_ba.sh", "simulate_apollo.sh"):
        script = PROJECT_ROOT / "src" / "simulation" / script_name
        text = script.read_text(encoding="utf-8")

        assert "carla-0.9.14-py3.7-linux-x86_64.egg" not in text
        assert "CARLA_EGG" in text
        assert "carla-*.egg" in text


def test_leaderboard_launch_scripts_preserve_runtime_env_overrides():
    for script_name in ("simulate_ba.sh", "simulate_apollo.sh"):
        script = PROJECT_ROOT / "src" / "simulation" / script_name
        text = script.read_text(encoding="utf-8")

        assert "if os.environ.get(key):" in text
        assert "continue" in text


def test_leaderboard_launch_scripts_resolve_relative_env_config_paths():
    for script_name in ("simulate_ba.sh", "simulate_apollo.sh"):
        script = PROJECT_ROOT / "src" / "simulation" / script_name
        text = script.read_text(encoding="utf-8")

        assert 'CONFIG_FILE="$config_file" python3 <<' in text
        assert 'config_file = os.path.realpath(os.environ["CONFIG_FILE"])' in text
        assert "config_root = os.path.dirname(config_file)" in text
        assert "os.path.realpath(os.path.join(config_root, value))" in text


def test_default_leaderboard_python_command_separates_conda_args():
    config = json.loads((PROJECT_ROOT / "env_config.json").read_text(encoding="utf-8"))

    assert config["env"]["LB_PYTHON_PATH"] == "conda run -n lb -- python"


def test_apollo_bridge_scripts_do_not_pin_stale_carla_egg():
    for script_name in ("install.sh", "start.sh"):
        script = PROJECT_ROOT / "apollo-bridge" / script_name
        text = script.read_text(encoding="utf-8")

        assert "carla-0.9.14-py3.7-linux-x86_64.egg" not in text
