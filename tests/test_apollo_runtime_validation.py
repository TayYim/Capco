import csv
import logging
from types import SimpleNamespace
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))


import sim_runner  # noqa: E402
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


def test_apollo_cli_default_route_uses_verified_route_only_smoke():
    assert (
        sim_runner.resolve_default_route_file("apollo", None)
        == "capco_route1_short_no_scenarios"
    )
    assert sim_runner.resolve_default_route_file("ba", None) == "default"
    assert sim_runner.resolve_default_route_file("apollo", "default") == "default"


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


def test_experiment_result_records_current_candidate_parameters():
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.current_iteration = 0
    fuzzer.search_method = "random"
    fuzzer.current_optimization_iteration = 0
    fuzzer.num_iterations = 1
    fuzzer.runs_since_restart = 0
    fuzzer.restart_gap = 999
    fuzzer.agent = "ba"
    fuzzer.progress_logger = ProgressLoggerStub()
    fuzzer._param_names = ["absolute_v", "relative_p_1"]
    fuzzer.scenario_parameters = {
        "scenario_name": "CutIn_Tow_1",
        "scenario_type": "OSG_CutIn_Two",
        "param_absolute_v": 9.0,
        "param_relative_p_1": 15.0,
    }
    fuzzer._update_scenario_xml = lambda parameters: None
    fuzzer.run_simulation_with_timeout = lambda run_number: 0
    fuzzer.process_epoch_result = lambda run_number: {
        **fuzzer._empty_epoch_result(run_number),
        "collision_flag": False,
        "min_ttc": 2.5,
    }
    fuzzer.experiment_results = []
    fuzzer.reward_function = lambda result: 1.0
    fuzzer.reward_function_name = "collision"
    fuzzer.logger = logging.getLogger("test_experiment_result_records_current_candidate_parameters")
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

    reward = fuzzer._evaluate_scenario([12.0, 24.0])

    assert reward == 1.0
    row = fuzzer.experiment_results[0]
    assert row["valid_result"] is True
    assert row["scenario_name"] == "CutIn_Tow_1"
    assert row["param_absolute_v"] == 12.0
    assert row["param_relative_p_1"] == 24.0


def test_evaluate_scenario_clears_stale_runtime_results_before_each_run(tmp_path):
    script_dir = tmp_path / "src" / "simulation"
    script_dir.mkdir(parents=True)
    stale_epoch = script_dir / "epoch_result.json"
    stale_epoch.write_text('{"collision_flag": true, "min_ttc": 0.1}', encoding="utf-8")

    leaderboard_dir = tmp_path / "dependencies" / "leaderboard"
    leaderboard_dir.mkdir(parents=True)
    stale_leaderboard = leaderboard_dir / "results.json"
    stale_leaderboard.write_text('{"entry_status": "Finished"}', encoding="utf-8")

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
    fuzzer.script_dir = script_dir
    fuzzer.project_root = tmp_path
    fuzzer._update_scenario_xml = lambda parameters: None

    def assert_runtime_results_were_cleared(run_number):
        assert run_number == 1
        assert not stale_epoch.exists()
        assert not stale_leaderboard.exists()
        return 124

    fuzzer.run_simulation_with_timeout = assert_runtime_results_were_cleared
    fuzzer.process_epoch_result = lambda run_number: fuzzer._empty_epoch_result(run_number)
    fuzzer.experiment_results = []
    fuzzer.reward_function = lambda result: 1.0
    fuzzer.reward_function_name = "collision"
    fuzzer.logger = logging.getLogger("test_evaluate_scenario_clears_stale_runtime_results")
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
    assert fuzzer.experiment_results[0]["collision_flag"] is None
    assert fuzzer.experiment_results[0]["invalid_reason"] == "simulation exited with code 124"


def test_experiment_results_csv_preserves_per_candidate_parameters(tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.current_iteration = 0
    fuzzer.search_method = "random"
    fuzzer.current_optimization_iteration = 0
    fuzzer.num_iterations = 2
    fuzzer.runs_since_restart = 0
    fuzzer.restart_gap = 999
    fuzzer.agent = "ba"
    fuzzer.progress_logger = ProgressLoggerStub()
    fuzzer._param_names = ["absolute_v", "relative_p_1"]
    fuzzer.scenario_parameters = {
        "scenario_name": "CutIn_Tow_1",
        "scenario_type": "OSG_CutIn_Two",
        "param_absolute_v": 9.0,
        "param_relative_p_1": 15.0,
    }
    fuzzer._update_scenario_xml = lambda parameters: None
    fuzzer.run_simulation_with_timeout = lambda run_number: 0
    fuzzer.process_epoch_result = lambda run_number: {
        **fuzzer._empty_epoch_result(run_number),
        "collision_flag": False,
        "min_ttc": 2.5 + run_number,
    }
    fuzzer.experiment_results = []
    fuzzer.output_dir = tmp_path
    fuzzer.reward_function = lambda result: result["min_ttc"]
    fuzzer.reward_function_name = "collision"
    fuzzer.logger = logging.getLogger("test_experiment_results_csv_preserves_per_candidate_parameters")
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

    fuzzer._evaluate_scenario([12.0, 24.0])
    fuzzer._evaluate_scenario([13.0, 25.0])
    fuzzer.save_results_to_csv()

    with (tmp_path / "experiment_results.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert [row["param_absolute_v"] for row in rows] == ["12.0", "13.0"]
    assert [row["param_relative_p_1"] for row in rows] == ["24.0", "25.0"]


def test_experiment_results_csv_keeps_candidate_parameters_when_scenario_snapshot_lacks_them(tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.scenario_parameters = {
        "scenario_name": "CutIn_Tow_1",
        "scenario_type": "OSG_CutIn_Two",
    }
    fuzzer.experiment_results = [
        {
            **fuzzer._empty_epoch_result(1),
            "scenario_name": "CutIn_Tow_1",
            "scenario_type": "OSG_CutIn_Two",
            "param_absolute_v": 12.0,
            "param_relative_p_1": 24.0,
        },
        {
            **fuzzer._empty_epoch_result(2),
            "scenario_name": "CutIn_Tow_1",
            "scenario_type": "OSG_CutIn_Two",
            "param_absolute_v": 13.0,
            "param_relative_p_1": 25.0,
        },
    ]
    fuzzer.output_dir = tmp_path
    fuzzer._param_names = ["absolute_v", "relative_p_1"]
    fuzzer.logger = logging.getLogger(
        "test_experiment_results_csv_keeps_candidate_parameters_when_scenario_snapshot_lacks_them"
    )

    fuzzer.save_results_to_csv()

    with (tmp_path / "experiment_results.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))

    assert [row["param_absolute_v"] for row in rows] == ["12.0", "13.0"]
    assert [row["param_relative_p_1"] for row in rows] == ["24.0", "25.0"]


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


def test_carla_responsiveness_requires_tcp_port_not_only_process_match(monkeypatch):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.carla_process = SimpleNamespace(poll=lambda: None)
    fuzzer.logger = logging.getLogger("test_carla_responsiveness_requires_tcp_port")

    monkeypatch.setattr(
        sim_runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0),
    )

    def refused_connection(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(sim_runner.socket, "create_connection", refused_connection)

    assert fuzzer.is_carla_responsive() is False


def test_start_carla_fails_fast_when_launcher_exits_before_port(monkeypatch, tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.agent = "ba"
    fuzzer.headless = False
    fuzzer.output_dir = tmp_path
    fuzzer.carla_path = tmp_path
    fuzzer.logger = logging.getLogger("test_start_carla_fails_fast_when_launcher_exits")
    fuzzer.carla_process = None
    fuzzer.kill_carla_processes = lambda force=False: None

    class ExitedProcess:
        pid = 12345
        returncode = 1

        def poll(self):
            return self.returncode

    monkeypatch.setattr(sim_runner.subprocess, "Popen", lambda *args, **kwargs: ExitedProcess())
    monkeypatch.setattr(
        sim_runner.socket,
        "create_connection",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("connection refused")),
    )

    sleep_calls = []
    monkeypatch.setattr(sim_runner.time, "sleep", lambda seconds: sleep_calls.append(seconds))

    assert fuzzer.start_carla() is False
    assert fuzzer.carla_running is False
    assert sleep_calls == [3]


def test_start_carla_cleans_up_process_group_when_launcher_exits(monkeypatch, tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.agent = "ba"
    fuzzer.headless = False
    fuzzer.output_dir = tmp_path
    fuzzer.carla_path = tmp_path
    fuzzer.logger = logging.getLogger("test_start_carla_cleans_up_process_group_when_launcher_exits")
    fuzzer.carla_process = None
    fuzzer.kill_carla_processes = lambda force=False: None

    class ExitedProcess:
        pid = 12345
        returncode = 1

        def poll(self):
            return self.returncode

    process = ExitedProcess()
    terminated = []

    monkeypatch.setattr(sim_runner.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        sim_runner.socket,
        "create_connection",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("connection refused")),
    )
    fuzzer._terminate_process_group = lambda launched: terminated.append(launched)
    monkeypatch.setattr(sim_runner.time, "sleep", lambda seconds: None)

    assert fuzzer.start_carla() is False
    assert terminated == [process]


def test_start_carla_cleans_up_running_launcher_when_readiness_times_out(monkeypatch, tmp_path):
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.agent = "ba"
    fuzzer.headless = False
    fuzzer.output_dir = tmp_path
    fuzzer.carla_path = tmp_path
    fuzzer.logger = logging.getLogger("test_start_carla_cleans_up_running_launcher")
    fuzzer.carla_process = None
    fuzzer.kill_carla_processes = lambda force=False: None

    class RunningProcess:
        pid = 12345
        returncode = None

        def poll(self):
            return None

    process = RunningProcess()
    captured = {}
    terminated = []

    def fake_popen(cmd, **kwargs):
        captured["kwargs"] = kwargs
        return process

    fuzzer.is_carla_responsive = lambda: False
    fuzzer._terminate_process_group = lambda launched: terminated.append(launched)
    monkeypatch.setattr(sim_runner.subprocess, "Popen", fake_popen)

    times = iter([0, 1, 61])
    monkeypatch.setattr(sim_runner.time, "monotonic", lambda: next(times))
    monkeypatch.setattr(sim_runner.time, "sleep", lambda seconds: None)

    assert fuzzer.start_carla() is False
    assert fuzzer.carla_running is False
    assert captured["kwargs"]["start_new_session"] is True
    assert "preexec_fn" not in captured["kwargs"]
    assert terminated == [process]
