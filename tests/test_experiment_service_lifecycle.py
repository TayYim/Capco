import asyncio
import json
import sys
from contextlib import suppress
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from models.experiment import (
    ExperimentConfig,
    ExperimentStatusEnum,
    RewardFunctionEnum,
    SearchMethodEnum,
)
from services import experiment_service as experiment_service_module


def _config(name: str = "Lifecycle Smoke") -> ExperimentConfig:
    return ExperimentConfig(
        name=name,
        route_id="1",
        route_name="Route 1",
        route_file="default",
        search_method=SearchMethodEnum.RANDOM,
        num_iterations=1,
        timeout_seconds=30,
        headless=True,
        random_seed=7,
        reward_function=RewardFunctionEnum.COLLISION,
        agent="ba",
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

    experiment_service = experiment_service_module.ExperimentService()

    async def wait_forever(experiment_id: str):
        await asyncio.Event().wait()

    monkeypatch.setattr(experiment_service, "_run_experiment_task", wait_forever)
    return experiment_service


def test_start_and_stop_return_updated_status(service):
    async def scenario():
        experiment = await service.create_experiment(_config())

        running = await service.start_experiment(experiment.id)
        assert running.status == ExperimentStatusEnum.RUNNING

        stopped = await service.stop_experiment(experiment.id)
        assert stopped.status == ExperimentStatusEnum.STOPPED
        assert experiment.id not in service.active_experiments

    asyncio.run(scenario())


def test_start_rejects_second_active_experiment_when_concurrency_is_one(service):
    async def scenario():
        first = await service.create_experiment(_config("First Lifecycle Smoke"))
        second = await service.create_experiment(_config("Second Lifecycle Smoke"))

        await service.start_experiment(first.id)

        with pytest.raises(ValueError, match="Maximum concurrent experiments"):
            await service.start_experiment(second.id)

        await service.stop_experiment(first.id)

    asyncio.run(scenario())


def test_stop_rejects_non_running_experiment(service):
    async def scenario():
        experiment = await service.create_experiment(_config())

        with pytest.raises(ValueError, match="is not running"):
            await service.stop_experiment(experiment.id)

    asyncio.run(scenario())


def test_start_rejects_already_running_experiment(service):
    async def scenario():
        experiment = await service.create_experiment(_config())

        await service.start_experiment(experiment.id)

        with pytest.raises(ValueError, match="already running"):
            await service.start_experiment(experiment.id)

        task = service.active_experiments.get(experiment.id)
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_concurrent_starts_cannot_bypass_capacity_limit(service):
    async def scenario():
        first = await service.create_experiment(_config("Concurrent First"))
        second = await service.create_experiment(_config("Concurrent Second"))

        results = await asyncio.gather(
            service.start_experiment(first.id),
            service.start_experiment(second.id),
            return_exceptions=True,
        )

        running = [result for result in results if isinstance(result, object) and not isinstance(result, Exception)]
        errors = [result for result in results if isinstance(result, Exception)]

        assert len(running) == 1
        assert len(errors) == 1
        assert "Maximum concurrent experiments" in str(errors[0])

        await service.stop_experiment(running[0].id)

    asyncio.run(scenario())


def test_run_experiment_launches_subprocess_in_own_session(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config("Session Launch"))
        captured_kwargs = {}

        class FinishedProcess:
            pid = 12345
            returncode = 0
            stdout = None
            stderr = None

            async def wait(self):
                return self.returncode

        async def fake_create_subprocess_exec(*args, **kwargs):
            captured_kwargs.update(kwargs)
            return FinishedProcess()

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

        await experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)

        assert captured_kwargs["start_new_session"] is True

    asyncio.run(scenario())


def test_cancelled_experiment_terminates_subprocess_group(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config("Cancellation Cleanup"))
        process_started = asyncio.Event()
        process_done = asyncio.Event()
        kill_signals = []

        class WaitingProcess:
            pid = 54321
            returncode = None
            stdout = None
            stderr = None

            async def wait(self):
                await process_done.wait()
                return self.returncode

        process = WaitingProcess()

        async def fake_create_subprocess_exec(*args, **kwargs):
            process_started.set()
            return process

        def fake_killpg(pid, sig):
            assert pid == process.pid
            kill_signals.append(sig)
            process.returncode = -sig
            process_done.set()

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
        monkeypatch.setattr(experiment_service_module.os, "killpg", fake_killpg)

        task = asyncio.create_task(
            experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)
        )
        await process_started.wait()
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        assert kill_signals == [experiment_service_module.signal.SIGTERM]
        assert experiment.id not in service.active_experiments

    asyncio.run(scenario())


def test_subprocess_failure_with_invalid_result_file_marks_experiment_failed(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config("Invalid Result Failure"))
        output_dir = Path(experiment.output_directory)
        (output_dir / "best_solution.json").write_text(
            json.dumps({
                "best_reward": None,
                "best_parameters": None,
                "collision_found": False,
            }),
            encoding="utf-8",
        )

        class FailedProcess:
            pid = 12345
            returncode = 1
            stdout = None
            stderr = None

            async def wait(self):
                return self.returncode

        async def fake_create_subprocess_exec(*args, **kwargs):
            return FailedProcess()

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

        await experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)

        status = await service.get_experiment(experiment.id)
        assert status.status == ExperimentStatusEnum.FAILED
        assert status.error_message == "Experiment subprocess failed with return code 1"

    asyncio.run(scenario())


def test_subprocess_failure_surfaces_simulation_log_cause(service, monkeypatch):
    async def scenario():
        experiment = await service.create_experiment(_config("Timeout Log Failure"))
        output_dir = Path(experiment.output_directory)
        (output_dir / "best_solution.json").write_text(
            json.dumps({
                "best_reward": None,
                "best_parameters": None,
                "collision_found": False,
            }),
            encoding="utf-8",
        )
        (output_dir / "fuzzing.log").write_text(
            "\n".join([
                "2026-06-10 10:18:31,069 - __main__ - ERROR - Simulation TIMED OUT after 300 seconds!",
                "2026-06-10 10:18:33,229 - __main__ - ERROR - Error in search method bo: No valid solution found during Bayesian Optimization",
            ]),
            encoding="utf-8",
        )

        class FailedProcess:
            pid = 12345
            returncode = 1
            stdout = None
            stderr = None

            async def wait(self):
                return self.returncode

        async def fake_create_subprocess_exec(*args, **kwargs):
            return FailedProcess()

        monkeypatch.setattr(experiment_service_module, "full_carla_cleanup", lambda logger: True)
        monkeypatch.setattr(experiment_service_module.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)

        await experiment_service_module.ExperimentService._run_experiment_task(service, experiment.id)

        status = await service.get_experiment(experiment.id)
        assert status.status == ExperimentStatusEnum.FAILED
        assert status.error_message == (
            "Experiment subprocess failed with return code 1: "
            "Simulation TIMED OUT after 300 seconds!; "
            "Error in search method bo: No valid solution found during Bayesian Optimization"
        )

    asyncio.run(scenario())
