import logging
import csv
import math
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))

from sim_runner import ScenarioFuzzer, SKO_AVAILABLE  # noqa: E402


class DummyProgressLogger:
    def start_experiment(self, total_iterations):
        self.total_iterations = total_iterations

    def start_iteration(self, iteration_num):
        pass

    def end_iteration(self, iteration_num):
        pass

    def start_scenario(self, scenario_num, iteration_num, total_iterations):
        pass

    def end_scenario(self, scenario_num, iteration_num, total_iterations):
        pass

    def log_reward(self, reward):
        pass

    def end_experiment(self):
        pass


def _algorithm_fuzzer(tmp_path: Path, method: str, iterations: int = 3) -> ScenarioFuzzer:
    fuzzer = ScenarioFuzzer.__new__(ScenarioFuzzer)
    fuzzer.route_id = "1"
    fuzzer.route_file = "default"
    fuzzer.search_method = method
    fuzzer.num_iterations = iterations
    fuzzer.random_seed = 11
    fuzzer._search_bounds = [(0.0, 1.0), (-1.0, 1.0)]
    fuzzer._param_names = ["x", "y"]
    fuzzer._detected_parameters = {"x": {}, "y": {}}
    fuzzer.should_exit = False
    fuzzer.logger = logging.getLogger(f"test_search_algorithms.{method}")
    fuzzer.progress_logger = DummyProgressLogger()
    fuzzer.output_dir = tmp_path
    fuzzer.current_iteration = 0
    fuzzer.current_optimization_iteration = 0
    fuzzer.current_population_index = 0
    fuzzer.population_size = 1
    fuzzer.carla_running = False
    fuzzer.pso_pop_size = 4
    fuzzer.pso_w = 0.9
    fuzzer.pso_c1 = 0.5
    fuzzer.pso_c2 = 0.3
    fuzzer.ga_pop_size = 4
    fuzzer.ga_prob_mut = 0.1
    fuzzer.de_pop_size = 4
    fuzzer.de_mutation = 0.7
    fuzzer.de_recombination = 0.8
    fuzzer.sa_initial_temperature = 2.0
    fuzzer.sa_cooling_rate = 0.5
    fuzzer.sa_step_scale = 0.2
    fuzzer.bo_initial_samples = 2
    fuzzer.bo_candidate_pool = 16
    fuzzer.bo_exploration = 1.0
    fuzzer._save_search_results = lambda: None
    fuzzer._create_simulation_video = lambda: None
    fuzzer.cleanup = lambda: None

    evaluations = []

    def evaluate(parameters):
        fuzzer.current_iteration += 1
        vector = [float(value) for value in parameters]
        evaluations.append(vector)
        reward = sum((value - 0.25) ** 2 for value in vector)
        if reward < fuzzer.best_reward:
            fuzzer.best_reward = reward
            fuzzer.best_solution = vector
        return reward

    fuzzer.evaluations = evaluations
    fuzzer._evaluate_scenario = evaluate
    return fuzzer


def test_differential_evolution_runs_exact_three_generation_population_budget(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "de", iterations=3)

    best_parameters, best_reward = fuzzer.search_de(iterations=3, pop_size=4)

    assert len(fuzzer.evaluations) == 12
    assert len(best_parameters) == 2
    assert math.isfinite(best_reward)
    assert all(0.0 <= params[0] <= 1.0 and -1.0 <= params[1] <= 1.0 for params in fuzzer.evaluations)


def test_simulated_annealing_runs_one_evaluation_per_iteration(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "sa", iterations=3)

    best_parameters, best_reward = fuzzer.search_sa(iterations=3)

    assert len(fuzzer.evaluations) == 3
    assert len(best_parameters) == 2
    assert best_reward == fuzzer.best_reward


def test_bayesian_optimization_runs_one_evaluation_per_iteration(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "bo", iterations=3)

    best_parameters, best_reward = fuzzer.search_bo(iterations=3)

    assert len(fuzzer.evaluations) == 3
    assert len(best_parameters) == 2
    assert best_reward == fuzzer.best_reward


def test_bayesian_optimization_raises_when_all_rewards_are_non_finite(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "bo", iterations=3)

    def evaluate(parameters):
        fuzzer.current_iteration += 1
        fuzzer.evaluations.append([float(value) for value in parameters])
        return float("inf")

    fuzzer._evaluate_scenario = evaluate

    with pytest.raises(ValueError, match="No valid solution"):
        fuzzer.search_bo(iterations=3, initial_samples=3, candidate_pool=8)

    assert len(fuzzer.evaluations) == 3
    assert fuzzer.best_solution is None
    assert fuzzer.best_reward == float("inf")


@pytest.mark.skipif(not SKO_AVAILABLE, reason="scikit-opt is required for PSO and GA")
def test_particle_swarm_runs_three_iteration_population_budget(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "pso", iterations=3)

    best_parameters, best_reward = fuzzer.search_pso(iterations=3, pop_size=4)

    assert len(fuzzer.evaluations) == 12
    assert len(best_parameters) == 2
    assert math.isfinite(best_reward)


@pytest.mark.skipif(not SKO_AVAILABLE, reason="scikit-opt is required for PSO and GA")
def test_particle_swarm_raises_when_all_rewards_are_non_finite(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "pso", iterations=2)

    def evaluate(parameters):
        fuzzer.current_iteration += 1
        fuzzer.evaluations.append([float(value) for value in parameters])
        return float("inf")

    fuzzer._evaluate_scenario = evaluate

    with pytest.raises(ValueError, match="No valid solution"):
        fuzzer.search_pso(iterations=2, pop_size=4)

    assert fuzzer.evaluations
    assert fuzzer.best_solution is None
    assert fuzzer.best_reward == float("inf")


@pytest.mark.skipif(not SKO_AVAILABLE, reason="scikit-opt is required for PSO and GA")
def test_genetic_algorithm_runs_three_generation_population_budget(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "ga", iterations=3)

    best_parameters, best_reward = fuzzer.search_ga(iterations=3, pop_size=4)

    assert len(fuzzer.evaluations) == 9
    assert len(best_parameters) == 2
    assert math.isfinite(best_reward)


@pytest.mark.skipif(not SKO_AVAILABLE, reason="scikit-opt is required for PSO and GA")
def test_genetic_algorithm_raises_when_all_rewards_are_non_finite(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "ga", iterations=2)

    def evaluate(parameters):
        fuzzer.current_iteration += 1
        fuzzer.evaluations.append([float(value) for value in parameters])
        return float("inf")

    fuzzer._evaluate_scenario = evaluate

    with pytest.raises(ValueError, match="No valid solution"):
        fuzzer.search_ga(iterations=2, pop_size=4)

    assert fuzzer.evaluations
    assert fuzzer.best_solution is None
    assert fuzzer.best_reward == float("inf")


def test_bayesian_optimization_excludes_non_finite_rewards_from_surrogate(monkeypatch, tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "bo", iterations=4)
    rewards = [float("inf"), 0.8, 0.6, 0.4]

    def evaluate(parameters):
        fuzzer.current_iteration += 1
        vector = [float(value) for value in parameters]
        fuzzer.evaluations.append(vector)
        reward = rewards.pop(0)
        if math.isfinite(reward) and reward < fuzzer.best_reward:
            fuzzer.best_reward = reward
            fuzzer.best_solution = vector
        return reward

    checked_train_y = []

    def finite_surrogate(train_x, train_y, candidates):
        checked_train_y.extend(float(value) for value in train_y)
        assert all(math.isfinite(float(value)) for value in train_y)
        mean = candidates[:, 0]
        std = candidates[:, 0] * 0 + 1.0
        return mean, std

    fuzzer._evaluate_scenario = evaluate
    monkeypatch.setattr(fuzzer, "_rbf_surrogate_predict", finite_surrogate)

    best_parameters, best_reward = fuzzer.search_bo(iterations=4, initial_samples=2, candidate_pool=8)

    assert len(fuzzer.evaluations) == 4
    assert checked_train_y
    assert len(best_parameters) == 2
    assert best_reward == fuzzer.best_reward


def test_experiment_results_csv_ignores_runtime_only_reward_config(tmp_path):
    fuzzer = _algorithm_fuzzer(tmp_path, "random", iterations=1)
    fuzzer.scenario_parameters = {}
    fuzzer.experiment_results = [
        {
            "run_number": 1,
            "collision_flag": False,
            "min_ttc": 2.5,
            "distance": 12.0,
            "ego_x": 1.0,
            "ego_y": 2.0,
            "ego_velocity": 3.0,
            "ego_yaw": 0.0,
            "npc_x": 4.0,
            "npc_y": 5.0,
            "npc_velocity": 2.0,
            "npc_yaw": 0.0,
            "leaderboard_success": True,
            "leaderboard_entry_status": "Completed",
            "leaderboard_status": "Completed",
            "leaderboard_route_score": 100.0,
            "leaderboard_failure_reason": None,
            "simulation_exit_code": 0,
            "valid_result": True,
            "invalid_reason": None,
            "reward_config": {"ttc_weight": 0.5},
        }
    ]

    fuzzer.save_results_to_csv()

    with (tmp_path / "experiment_results.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert "reward_config" not in rows[0]
