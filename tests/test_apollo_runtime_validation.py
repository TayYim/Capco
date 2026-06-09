import logging
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))


from sim_runner import ScenarioFuzzer  # noqa: E402


class ProgressLoggerStub:
    def start_experiment(self, total_iterations):
        pass

    def end_experiment(self):
        pass

    def start_iteration(self, iteration):
        pass

    def start_scenario(self, scenario, iteration, total_iterations):
        pass

    def log_reward(self, reward):
        self.last_reward = reward

    def end_scenario(self, scenario, iteration, total_iterations):
        pass

    def end_iteration(self, iteration):
        pass


def apollo_agent_path() -> Path:
    agent = (
        PROJECT_ROOT
        / "dependencies"
        / "leaderboard"
        / "leaderboard"
        / "autoagents"
        / "apollo_agent.py"
    )
    if not agent.exists():
        pytest.skip("External leaderboard checkout is not installed")
    return agent


def test_epoch_result_is_invalid_when_leaderboard_route_failed(tmp_path):
    script_dir = tmp_path / "src" / "simulation"
    script_dir.mkdir(parents=True)
    (script_dir / "epoch_result.json").write_text(
        '{"collision_flag": false, "min_ttc": 10, "distance": 0, "collision_status": {"EGO": [], "NPC": []}}',
        encoding="utf-8",
    )

    results_dir = tmp_path / "dependencies" / "leaderboard"
    results_dir.mkdir(parents=True)
    (results_dir / "results.json").write_text(
        """
{
  "entry_status": "Finished",
  "_checkpoint": {
    "global_record": {"status": "Failed"},
    "records": [
      {
        "status": "Failed - Agent timed out",
        "scores": {"score_route": 0.0},
        "infractions": {"route_timeout": ["Route timeout."]}
      }
    ]
  }
}
""",
        encoding="utf-8",
    )

    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.script_dir = script_dir
    fuzzer.project_root = tmp_path
    fuzzer.scenario_parameters = {}
    fuzzer.logger = logging.getLogger("test_epoch_result_is_invalid")

    result = fuzzer.process_epoch_result(1)

    assert result["leaderboard_success"] is False
    assert result["leaderboard_status"] == "Failed - Agent timed out"
    assert result["collision_flag"] is None
    assert result["min_ttc"] is None
    assert result["distance"] is None


def test_route_only_leaderboard_success_is_valid_without_epoch_metrics(tmp_path):
    script_dir = tmp_path / "src" / "simulation"
    script_dir.mkdir(parents=True)

    results_dir = tmp_path / "dependencies" / "leaderboard"
    results_dir.mkdir(parents=True)
    (results_dir / "results.json").write_text(
        """
{
  "entry_status": "Finished",
  "_checkpoint": {
    "global_record": {"status": "Perfect", "scores_mean": {"score_route": 100.0}},
    "records": [
      {
        "status": "Perfect",
        "scores": {"score_route": 100.0},
        "infractions": {
          "collisions_vehicle": [],
          "route_timeout": []
        }
      }
    ]
  }
}
""",
        encoding="utf-8",
    )

    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.script_dir = script_dir
    fuzzer.project_root = tmp_path
    fuzzer.scenario_parameters = {}
    fuzzer._detected_parameters = {}
    fuzzer._search_bounds = []
    fuzzer.logger = logging.getLogger("test_route_only_leaderboard_success")

    result = fuzzer.process_epoch_result(1)

    assert result["leaderboard_success"] is True
    assert result["leaderboard_status"] == "Perfect"
    assert result["leaderboard_route_score"] == 100.0
    assert result["collision_flag"] is False
    assert fuzzer._is_valid_simulation_result(result, 0) is True


def test_failed_simulation_result_is_not_selected_as_best_solution():
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.current_iteration = 0
    fuzzer.search_method = "random"
    fuzzer.current_optimization_iteration = 0
    fuzzer.num_iterations = 1
    fuzzer.runs_since_restart = 0
    fuzzer.restart_gap = 999
    fuzzer.agent = "ba"
    fuzzer.progress_logger = ProgressLoggerStub()
    fuzzer._param_names = ["absolute_v"]
    fuzzer.scenario_parameters = {}
    fuzzer._update_scenario_xml = lambda parameters: None
    fuzzer.run_simulation_with_timeout = lambda run_number: 1
    fuzzer.process_epoch_result = lambda run_number: fuzzer._empty_epoch_result(run_number)
    fuzzer.experiment_results = []
    fuzzer.reward_function = lambda result: 1000.0
    fuzzer.reward_function_name = "ttc"
    fuzzer.logger = logging.getLogger("test_failed_simulation_result")
    fuzzer.best_reward = float("inf")
    fuzzer.best_solution = None
    fuzzer.search_history_data = {
        "parameters": [],
        "rewards": [],
        "collision_flags": [],
        "min_ttcs": [],
        "distances": [],
        "iterations": [],
        "methods": [],
    }
    fuzzer.current_search_method = "random"

    reward = fuzzer._evaluate_scenario([12.0])

    assert reward == float("inf")
    assert fuzzer.best_solution is None
    assert fuzzer.experiment_results[0]["valid_result"] is False
    assert fuzzer.experiment_results[0]["simulation_exit_code"] == 1
    assert fuzzer.experiment_results[0]["invalid_reason"] == "simulation exited with code 1"


def test_random_search_runs_route_only_smoke_when_no_parameters(tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.route_file = "capco_route1_short_no_scenarios"
    fuzzer.route_id = "1"
    fuzzer.project_root = PROJECT_ROOT
    fuzzer.search_method = "random"
    fuzzer.current_search_method = "random"
    fuzzer.output_dir = tmp_path
    fuzzer.num_iterations = 1
    fuzzer.random_seed = 42
    fuzzer.should_exit = False
    fuzzer._detected_parameters = {}
    fuzzer._search_bounds = []
    fuzzer._param_names = []
    fuzzer.current_iteration = 0
    fuzzer.current_optimization_iteration = 0
    fuzzer.population_size = 1
    fuzzer.runs_since_restart = 0
    fuzzer.restart_gap = 999
    fuzzer.agent = "apollo"
    fuzzer.progress_logger = ProgressLoggerStub()
    fuzzer.scenario_parameters = {}
    fuzzer.extract_scenario_parameters = lambda: None
    fuzzer.clear_existing_logs = lambda: None
    fuzzer._monitor_user_input = lambda: None
    fuzzer._save_search_results = lambda: None
    fuzzer.start_carla = lambda: True
    fuzzer.cleanup_called = False
    fuzzer.cleanup = lambda: setattr(fuzzer, "cleanup_called", True)
    fuzzer._update_scenario_xml = lambda parameters: None
    fuzzer.run_simulation_with_timeout = lambda run_number: 0
    fuzzer.process_epoch_result = lambda run_number: {
        "run_number": run_number,
        "collision_flag": False,
        "min_ttc": 4.2,
        "distance": 0.0,
        "leaderboard_success": True,
        "leaderboard_entry_status": "Finished",
        "leaderboard_status": "Perfect",
        "leaderboard_route_score": 100.0,
        "leaderboard_failure_reason": None,
    }
    fuzzer.experiment_results = []
    fuzzer.reward_function = lambda result: result["min_ttc"]
    fuzzer.reward_function_name = "ttc"
    fuzzer.logger = logging.getLogger("test_route_only_random_search")
    fuzzer.best_reward = float("inf")
    fuzzer.best_solution = None
    fuzzer.search_history_data = {
        "parameters": [],
        "rewards": [],
        "collision_flags": [],
        "min_ttcs": [],
        "distances": [],
        "iterations": [],
        "methods": [],
    }

    best_params, best_reward = fuzzer.run_search()

    assert best_params == []
    assert best_reward == 4.2
    assert fuzzer.cleanup_called is True
    assert fuzzer.experiment_results[0]["valid_result"] is True


def test_apollo_agent_does_not_capture_bridge_output_in_unread_pipes():
    agent = apollo_agent_path()
    text = agent.read_text(encoding="utf-8")

    assert "stdout=subprocess.PIPE" not in text
    assert "stderr=subprocess.PIPE" not in text
    assert "CAPCO_APOLLO_AGENT_LOG" in text


def test_apollo_agent_discovers_capco_config_instead_of_tay_fallback():
    agent = apollo_agent_path()
    text = agent.read_text(encoding="utf-8")

    assert "current_file.parent.parent.parent.parent.parent" not in text
    assert "parameter_ranges.yaml" in text
    assert "apollo_dev_tay" not in text
    assert "apollo_dev_capco_9_0" in text


def test_carla_port_cleanup_does_not_mix_capture_output_and_stderr():
    runner = PROJECT_ROOT / "src" / "simulation" / "sim_runner.py"
    text = runner.read_text(encoding="utf-8")

    assert 'capture_output=True, check=False, stderr=subprocess.DEVNULL' not in text
