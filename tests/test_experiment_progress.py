import asyncio
import json
import sys
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from models.experiment import (  # noqa: E402
    ExperimentConfig,
    ExperimentStatusEnum,
    RewardFunctionEnum,
    SearchMethodEnum,
)
from services import experiment_service as experiment_service_module  # noqa: E402


class FakeStream:
    def __init__(self, lines):
        self._lines = [f"{line}\n".encode("utf-8") for line in lines]

    async def readline(self):
        if not self._lines:
            return b""
        return self._lines.pop(0)


class FinishedProcess:
    pid = 12345
    returncode = 0

    def __init__(self, stdout_lines=None, stderr_lines=None):
        self.stdout = FakeStream(stdout_lines or [])
        self.stderr = FakeStream(stderr_lines or [])

    async def wait(self):
        return self.returncode


def _config(
    name: str = "Progress Smoke",
    *,
    search_method: SearchMethodEnum = SearchMethodEnum.RANDOM,
    num_iterations: int = 3,
    pso_pop_size: int = 4,
    ga_pop_size: int = 5,
    de_pop_size: int = 6,
) -> ExperimentConfig:
    return ExperimentConfig(
        name=name,
        route_id="1",
        route_name="Route 1",
        route_file="default",
        search_method=search_method,
        num_iterations=num_iterations,
        timeout_seconds=30,
        headless=True,
        random_seed=7,
        reward_function=RewardFunctionEnum.COLLISION,
        agent="ba",
        pso_pop_size=pso_pop_size,
        ga_pop_size=ga_pop_size,
        de_pop_size=de_pop_size,
    )


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setattr(
        experiment_service_module.ExperimentService,
        "_load_experiments_from_database",
        lambda self: None,
    )
    monkeypatch.setattr(experiment_service_module, "save_experiment_record", lambda **kwargs: None)
    monkeypatch.setattr(experiment_service_module, "update_experiment_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(experiment_service_module.settings, "output_dir", str(tmp_path))
    return experiment_service_module.ExperimentService()


def _write_three_iteration_outputs(output_dir: Path, method: str):
    (output_dir / "best_solution.json").write_text(
        json.dumps(
            {
                "best_reward": 0.1,
                "best_parameters": {"speed": 4.0},
                "collision_found": False,
                "search_method": method,
            }
        ),
        encoding="utf-8",
    )
    (output_dir / "search_history.csv").write_text(
        "iteration,method,reward,collision_flag,min_ttc,distance,speed\n"
        f"1,{method},0.3,False,4.0,20.0,1.0\n"
        f"2,{method},0.2,False,3.5,18.0,2.0\n"
        f"3,{method},0.1,False,3.0,16.0,3.0\n",
        encoding="utf-8",
    )
    (output_dir / "experiment_results.csv").write_text(
        "run_number,valid_result,reward\n"
        "1,True,0.3\n"
        "2,True,0.2\n"
        "3,True,0.1\n",
        encoding="utf-8",
    )
    (output_dir / "fuzzing.log").write_text(
        "[Progress] Total iterations: 3\n"
        "[Progress] Start iteration 1\n"
        "[Progress] End scenario execution 1, iteration 1/3\n"
        "[Progress] Reward: 0.3\n"
        "[Progress] Start iteration 2\n"
        "[Progress] End scenario execution 2, iteration 2/3\n"
        "[Progress] Reward: 0.2\n"
        "[Progress] Start iteration 3\n"
        "[Progress] End scenario execution 3, iteration 3/3\n"
        "[Progress] Reward: 0.1\n",
        encoding="utf-8",
    )
    videos_dir = output_dir / "videos"
    videos_dir.mkdir()
    for run_number in range(1, 4):
        (videos_dir / f"run_{run_number:04d}.mp4").write_bytes(f"run-{run_number}".encode("utf-8"))
    (output_dir / "simulation.mp4").write_bytes(b"combined")


def _record(
    *,
    experiment_id: str = "reloaded-exp",
    output_directory: str | None = None,
    search_method: str = "sa",
    num_iterations: int = 3,
    status: str = "completed",
):
    return SimpleNamespace(
        id=experiment_id,
        search_method=search_method,
        num_iterations=num_iterations,
        current_iteration=3,
        scenarios_executed=3,
        scenarios_this_iteration=1,
        status=status,
        best_reward=0.1,
        collision_found=False,
        output_directory=output_directory,
    )


def test_successful_partial_results_do_not_fabricate_complete_progress(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config(num_iterations=3))
        output_dir = Path(experiment.output_directory)
        (output_dir / "best_solution.json").write_text(
            json.dumps(
                {
                    "best_reward": 1.25,
                    "best_parameters": {},
                    "collision_found": False,
                }
            ),
            encoding="utf-8",
        )
        (output_dir / "experiment_results.csv").write_text(
            "run_number,valid_result\n1,True\n",
            encoding="utf-8",
        )

        class FinishedProcess:
            pid = 12345
            returncode = 0
            stdout = None
            stderr = None

            async def wait(self):
                return self.returncode

        async def fake_create_subprocess_exec(*args, **kwargs):
            return FinishedProcess()

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

        await experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)

        status = await service.get_experiment(experiment.id)
        assert status.status == ExperimentStatusEnum.COMPLETED
        assert status.progress.scenarios_executed == 1
        assert status.progress.total_scenarios == 3
        assert status.progress.current_iteration < status.progress.total_iterations

    asyncio.run(scenario())


def test_database_progress_reconstruction_loads_reward_history_from_search_history(service, tmp_path):
    output_dir = tmp_path / "experiment_reloaded"
    output_dir.mkdir()
    (output_dir / "search_history.csv").write_text(
        "iteration,method,reward,collision_flag,min_ttc,distance,speed\n"
        "1,sa,0.3,False,4.0,20.0,1.0\n"
        "2,sa,inf,False,3.5,18.0,2.0\n"
        "3,sa,0.1,False,3.0,16.0,3.0\n",
        encoding="utf-8",
    )

    progress = service._create_progress_from_database_record(
        _record(output_directory=str(output_dir))
    )

    assert progress["reward_history"] == [
        {"scenario_number": 1, "reward": 0.3, "iteration": 1},
        {"scenario_number": 3, "reward": 0.1, "iteration": 3},
    ]
    assert progress["recent_rewards"] == [0.3, 0.1]
    assert progress["best_reward"] == 0.1


def test_database_progress_reconstruction_does_not_fabricate_rewards_from_runtime_results_csv(service, tmp_path):
    output_dir = tmp_path / "experiment_reloaded_runtime_csv"
    output_dir.mkdir()
    (output_dir / "experiment_results.csv").write_text(
        "run_number,collision_flag,min_ttc,distance,leaderboard_success,valid_result\n"
        "1,False,4.0,20.0,True,True\n"
        "2,False,3.5,18.0,True,True\n",
        encoding="utf-8",
    )

    progress = service._create_progress_from_database_record(
        _record(output_directory=str(output_dir))
    )

    assert progress["reward_history"] == []
    assert progress["recent_rewards"] == []
    assert progress["best_reward"] == 0.1


def test_reconcile_progress_from_result_files_rebuilds_reward_chart_without_stdout(service):
    async def scenario():
        experiment = await service.create_experiment(
            _config(
                name="Reconcile Rewards",
                search_method=SearchMethodEnum.SA,
                num_iterations=3,
            )
        )
        output_dir = Path(experiment.output_directory)
        _write_three_iteration_outputs(output_dir, "sa")

        service.experiment_status[experiment.id]["progress"]["reward_history"] = []
        service.experiment_status[experiment.id]["progress"]["recent_rewards"] = []
        service.experiment_status[experiment.id]["progress"]["best_reward"] = None

        await service._reconcile_progress_from_result_files(experiment.id, [output_dir])

        status = await service.get_experiment(experiment.id)
        assert [
            (point.scenario_number, point.reward, point.iteration)
            for point in status.progress.reward_history
        ] == [
            (1, 0.3, 1),
            (2, 0.2, 2),
            (3, 0.1, 3),
        ]
        assert status.progress.recent_rewards == [0.3, 0.2, 0.1]
        assert status.progress.best_reward == 0.1

    asyncio.run(scenario())


def test_reconcile_progress_from_result_files_replaces_stale_reward_chart(service):
    async def scenario():
        experiment = await service.create_experiment(
            _config(
                name="Reconcile Stale Rewards",
                search_method=SearchMethodEnum.SA,
                num_iterations=3,
            )
        )
        output_dir = Path(experiment.output_directory)
        _write_three_iteration_outputs(output_dir, "sa")

        service.experiment_status[experiment.id]["progress"].update(
            {
                "best_reward": 9.0,
                "recent_rewards": [9.0, 8.0, 7.0],
                "reward_history": [
                    {"scenario_number": 1, "reward": 9.0, "iteration": 1},
                    {"scenario_number": 2, "reward": 8.0, "iteration": 2},
                    {"scenario_number": 3, "reward": 7.0, "iteration": 3},
                ],
            }
        )

        await service._reconcile_progress_from_result_files(experiment.id, [output_dir])

        status = await service.get_experiment(experiment.id)
        assert [
            (point.scenario_number, point.reward, point.iteration)
            for point in status.progress.reward_history
        ] == [
            (1, 0.3, 1),
            (2, 0.2, 2),
            (3, 0.1, 3),
        ]
        assert status.progress.recent_rewards == [0.3, 0.2, 0.1]
        assert status.progress.best_reward == 0.1

    asyncio.run(scenario())


def test_runtime_heartbeat_merge_preserves_parsed_reward_progress(service):
    async def scenario():
        experiment = await service.create_experiment(_config("Heartbeat Merge"))
        service.experiment_status[experiment.id]["progress"].update(
            {
                "current_iteration": 2,
                "best_reward": 0.25,
                "recent_rewards": [0.4, 0.25],
                "reward_history": [
                    {"scenario_number": 1, "reward": 0.4, "iteration": 1},
                    {"scenario_number": 2, "reward": 0.25, "iteration": 2},
                ],
            }
        )

        await service._merge_runtime_heartbeat_progress(experiment.id, elapsed_time=12.5)

        progress = service.experiment_status[experiment.id]["progress"]
        assert progress["elapsed_time"] == 12.5
        assert progress["current_iteration"] == 2
        assert progress["best_reward"] == 0.25
        assert progress["recent_rewards"] == [0.4, 0.25]
        assert progress["reward_history"] == [
            {"scenario_number": 1, "reward": 0.4, "iteration": 1},
            {"scenario_number": 2, "reward": 0.25, "iteration": 2},
        ]

    asyncio.run(scenario())


def test_parse_progress_broadcasts_progress_websocket_updates(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config("Progress Broadcast"))
        broadcasts = []

        async def fake_broadcast_progress_update(experiment_id, progress_data):
            broadcasts.append((experiment_id, progress_data.copy()))

        monkeypatch.setattr(
            experiment_service_module,
            "broadcast_progress_update",
            fake_broadcast_progress_update,
            raising=False,
        )

        await service._parse_progress_info(experiment.id, "[Progress] Reward: 0.250000")

        assert broadcasts
        assert broadcasts[-1][0] == experiment.id
        assert broadcasts[-1][1]["best_reward"] == 0.25
        assert broadcasts[-1][1]["reward_history"][-1]["reward"] == 0.25

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("method", "expected_flags"),
    [
        (SearchMethodEnum.SA, ["--sa-initial-temperature", "--sa-cooling-rate", "--sa-step-scale"]),
        (SearchMethodEnum.BO, ["--bo-initial-samples", "--bo-candidate-pool", "--bo-exploration"]),
        (SearchMethodEnum.DE, ["--de-pop-size", "--de-mutation", "--de-recombination"]),
    ],
)
def test_non_random_three_iteration_task_handoff_reconciles_data_progress_and_video(
    service,
    monkeypatch,
    method,
    expected_flags,
):
    async def scenario():
        experiment = await service.create_experiment(
            _config(
                name=f"{method.value.upper()} Three Iteration",
                search_method=method,
                num_iterations=3,
                de_pop_size=4,
            )
        )
        captured_commands = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            cmd = list(args)
            captured_commands.append(cmd)
            output_dir = Path(cmd[cmd.index("--output-dir") + 1])
            _write_three_iteration_outputs(output_dir, method.value)
            return FinishedProcess(
                stdout_lines=[
                    "[Progress] Total iterations: 3",
                    "[Progress] Start iteration 1",
                    "[Progress] End scenario execution 1, iteration 1/3",
                    "[Progress] Reward: 0.3",
                    "[Progress] Start iteration 2",
                    "[Progress] End scenario execution 2, iteration 2/3",
                    "[Progress] Reward: 0.2",
                    "[Progress] Start iteration 3",
                    "[Progress] End scenario execution 3, iteration 3/3",
                    "[Progress] Reward: 0.1",
                ]
            )

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

        await experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)

        assert captured_commands
        command = captured_commands[0]
        assert command[command.index("--method") + 1] == method.value
        assert method.value != "random"
        assert command[command.index("--iterations") + 1] == "3"
        for flag in expected_flags:
          assert flag in command

        status = await service.get_experiment(experiment.id)
        assert status.status == ExperimentStatusEnum.COMPLETED
        assert status.progress.scenarios_executed == 3
        assert status.progress.best_reward == 0.1
        assert len(status.progress.reward_history) == 3

        output_dir = Path(status.output_directory)
        assert (output_dir / "search_history.csv").read_text(encoding="utf-8").count(f",{method.value},") == 3
        assert len((output_dir / "experiment_results.csv").read_text(encoding="utf-8").strip().splitlines()) == 4
        assert "iteration 3/3" in (output_dir / "fuzzing.log").read_text(encoding="utf-8")
        for run_number in range(1, 4):
            assert (output_dir / "videos" / f"run_{run_number:04d}.mp4").exists()
        assert (output_dir / "simulation.mp4").exists()

    asyncio.run(scenario())


def test_database_progress_reconstruction_clamps_scenario_counts(service):
    record = SimpleNamespace(
        id="legacy-pso",
        search_method="pso",
        num_iterations=2,
        pso_pop_size=4,
        current_iteration=2,
        scenarios_executed=99,
        scenarios_this_iteration=9,
        status="completed",
        best_reward=1.0,
        collision_found=False,
    )

    progress = service._create_progress_from_database_record(record)

    assert progress["total_scenarios"] == 8
    assert progress["scenarios_executed"] == 8
    assert progress["scenarios_this_iteration"] == 4


def test_duplicate_preserves_pso_and_ga_method_parameters(service):
    async def scenario():
        pso = await service.create_experiment(
            _config(
                name="PSO Original",
                search_method=SearchMethodEnum.PSO,
                num_iterations=2,
                pso_pop_size=7,
            )
        )
        duplicated_pso = await service.duplicate_experiment(pso.id)
        assert duplicated_pso.config.pso_pop_size == 7
        assert duplicated_pso.progress.total_scenarios == 14

        ga = await service.create_experiment(
            _config(
                name="GA Original",
                search_method=SearchMethodEnum.GA,
                num_iterations=3,
                ga_pop_size=6,
            )
        )
        duplicated_ga = await service.duplicate_experiment(ga.id)
        assert duplicated_ga.config.ga_pop_size == 6
        assert duplicated_ga.progress.total_scenarios == 18

    asyncio.run(scenario())


def test_de_progress_math_uses_configured_population_size(service):
    config = _config(
        name="DE Progress",
        search_method=SearchMethodEnum.DE,
        num_iterations=2,
        de_pop_size=6,
    )

    assert service._get_population_size_from_config(config.dict()) == 6
    assert service._calculate_total_scenarios("de", 2, 6) == 12


def test_search_parameter_json_overrides_model_defaults(service):
    config = _config(
        name="Nested DE Config",
        search_method=SearchMethodEnum.DE,
        num_iterations=2,
        de_pop_size=20,
    )
    config.search_parameters = {
        "de_pop_size": 6,
        "de_mutation": 0.5,
    }
    config_dict = config.dict()

    search_parameters = service._get_search_parameters_from_config(config_dict)

    assert search_parameters["de_pop_size"] == 6
    assert search_parameters["de_mutation"] == 0.5
    assert service._get_population_size_from_config(config_dict) == 6


def test_database_progress_reconstruction_supports_search_parameter_json(service):
    record = SimpleNamespace(
        id="legacy-de",
        search_method="de",
        num_iterations=2,
        search_parameters=json.dumps({"de_pop_size": 6}),
        current_iteration=1,
        scenarios_executed=99,
        scenarios_this_iteration=9,
        status="completed",
        best_reward=1.0,
        collision_found=False,
    )

    progress = service._create_progress_from_database_record(record)

    assert progress["population_size"] == 6
    assert progress["total_scenarios"] == 12
    assert progress["scenarios_executed"] == 12
    assert progress["scenarios_this_iteration"] == 6


def test_history_list_items_include_server_duration_and_explicit_counts(service):
    async def scenario():
        service.experiment_status["exp-duration"] = {
            "id": "exp-duration",
            "name": "Duration Contract",
            "status": "completed",
            "config": {
                "name": "Duration Contract",
                "route_id": "1",
                "route_name": "Route 1",
                "route_file": "default",
                "search_method": "random",
                "num_iterations": 3,
                "timeout_seconds": 30,
                "headless": True,
                "random_seed": 7,
                "reward_function": "collision",
                "agent": "ba",
            },
            "progress": {
                "current_iteration": 2,
                "total_iterations": 3,
                "scenarios_executed": 2,
                "total_scenarios": 3,
                "scenarios_this_iteration": 1,
                "collision_found": False,
                "best_reward": 0.5,
            },
            "created_at": "2026-06-09T00:00:00",
            "started_at": "2026-06-09T10:00:00",
            "completed_at": "2026-06-09T10:02:05",
            "error_message": None,
            "output_directory": None,
        }

        experiments = await service.list_experiments(limit=10)
        item = next(exp for exp in experiments if exp.id == "exp-duration")

        assert item.started_at.isoformat() == "2026-06-09T10:00:00"
        assert item.duration_seconds == 125.0
        assert item.server_time is not None
        assert item.planned_iterations == 3
        assert item.completed_iterations == 2
        assert item.planned_scenarios == 3
        assert item.completed_scenarios == 2

    asyncio.run(scenario())


def test_cancelled_duplicate_tasks_are_cleaned_up(service):
    async def scenario():
        experiment = await service.create_experiment(_config("Cleanup Guard"))
        task = asyncio.create_task(asyncio.sleep(60))
        service.active_experiments[experiment.id] = task
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        service._prune_finished_experiments()
        assert experiment.id not in service.active_experiments

    asyncio.run(scenario())


def test_legacy_results_saved_to_parser_stores_directory_not_csv_file(service, tmp_path):
    async def scenario():
        experiment = await service.create_experiment(_config("Output Directory Guard"))
        output_dir = tmp_path / "experiment-output"
        output_dir.mkdir()
        result_file = output_dir / "experiment_results.csv"
        result_file.write_text("run_number,valid_result\n1,True\n", encoding="utf-8")

        await service._parse_legacy_patterns(
            experiment.id,
            f"INFO - Experiment results saved to: {result_file}",
        )

        assert service._actual_output_dirs[experiment.id] == str(output_dir)

    asyncio.run(scenario())
