"""
Experiment management API routes.

Provides endpoints for creating, starting, stopping, and monitoring
fuzzing experiments.
"""

from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Query

from models.experiment import (
    ExperimentCreate,
    ExperimentStatus,
    ExperimentResult,
    ExperimentListItem,
    ExperimentUpdate
)
from models.api import PaginatedResponse
from core.config import get_settings
from services.experiment_service import ExperimentService, get_experiment_service
# Simple inline log reading functionality to avoid import issues
import aiofiles
from pathlib import Path


def _configured_output_base() -> Path:
    settings = get_settings()
    output_base = Path(settings.output_dir)
    if not output_base.is_absolute():
        output_base = Path(settings.project_root) / output_base
    return output_base


def _resolve_output_directory(output_directory: str | None) -> Optional[Path]:
    if not output_directory:
        return None

    output_path = Path(output_directory)
    if not output_path.is_absolute():
        output_path = Path(get_settings().project_root) / output_path
    return output_path


def _detect_log_level(line: str) -> str:
    level = "INFO"
    line_lower = line.lower()
    if any(word in line_lower for word in ["error", "failed", "exception"]):
        level = "ERROR"
    elif any(word in line_lower for word in ["warning", "warn"]):
        level = "WARNING"
    elif any(word in line_lower for word in ["collision", "found"]):
        level = "SUCCESS"
    return level


async def _find_experiment_log_file(
    experiment_id: str,
    experiment_service: ExperimentService | None = None,
) -> Optional[Path]:
    output_base = _configured_output_base()
    candidate_paths: list[Path] = []

    if experiment_service:
        try:
            experiment = await experiment_service.get_experiment(experiment_id)
            output_directory = _resolve_output_directory(
                experiment.output_directory if experiment else None
            )
            if output_directory:
                candidate_paths.extend([
                    output_directory / "fuzzing.log",
                    output_directory / "experiment.log",
                    output_directory / "output.log",
                ])
        except Exception:
            pass

    candidate_paths.extend([
        output_base / f"experiment_{experiment_id}" / "fuzzing.log",
        output_base / experiment_id / "fuzzing.log",
    ])

    for candidate in candidate_paths:
        if candidate.exists():
            return candidate

    return None

async def get_experiment_logs_simple(experiment_id: str, lines: int = 100, experiment_service = None):
    """Simple function to get experiment logs without complex imports."""
    try:
        log_file = await _find_experiment_log_file(experiment_id, experiment_service)

        if not log_file:
            return []  # No log file found for this specific experiment

        # Read recent lines from log file
        logs = []
        if log_file.exists():
            async with aiofiles.open(log_file, 'r', encoding='utf-8', errors='replace') as f:
                all_lines = await f.readlines()
                start_index = max(0, len(all_lines) - lines)

                for line in all_lines[start_index:]:
                    line = line.strip()
                    if line:
                        logs.append((line, _detect_log_level(line)))

        return logs
    except Exception as e:
        return [("Error reading logs: " + str(e), "ERROR")]
# No authentication needed for prototype

router = APIRouter()


@router.post("/experiments", response_model=ExperimentStatus, status_code=status.HTTP_201_CREATED)
async def create_experiment(
    request: ExperimentCreate,
    background_tasks: BackgroundTasks,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Create a new fuzzing experiment.

    Creates a new experiment with the specified configuration.
    Optionally starts the experiment immediately if start_immediately is True.
    """
    try:
        experiment = await experiment_service.create_experiment(
            config=request.config
        )

        if request.start_immediately:
            background_tasks.add_task(
                experiment_service.start_experiment,
                experiment.id
            )

        return experiment

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create experiment: {str(e)}"
        )


@router.get("/experiments", response_model=List[ExperimentListItem])
async def list_experiments(
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of experiments to return"),
    offset: int = Query(0, ge=0, description="Number of experiments to skip"),
    status_filter: Optional[str] = None,
    search_method: Optional[str] = None,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> List[ExperimentListItem]:
    """
    List experiments with optional filtering.

    Returns a paginated list of experiments with optional filters
    for status and search method.
    """
    try:
        experiments = await experiment_service.list_experiments(
            limit=limit,
            offset=offset,
            status_filter=status_filter,
            search_method=search_method
        )
        return experiments

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list experiments: {str(e)}"
        )


@router.get("/experiments/stats")
async def get_experiments_stats(
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, Any]:
    """
    Get experiment statistics and summary.

    Returns overall statistics about experiments.
    """
    try:
        experiments = await experiment_service.list_experiments(limit=1000)

        total_experiments = len(experiments)
        status_counts = {}
        method_counts = {}
        recent_experiments = 0

        from datetime import datetime, timedelta
        recent_cutoff = datetime.utcnow() - timedelta(days=7)

        for exp in experiments:
            # Count by status
            status_counts[exp.status] = status_counts.get(exp.status, 0) + 1

            # Count by method
            method_counts[exp.search_method] = method_counts.get(exp.search_method, 0) + 1

            # Count recent experiments
            if exp.created_at > recent_cutoff:
                recent_experiments += 1

        return {
            "total_experiments": total_experiments,
            "recent_experiments": recent_experiments,
            "status_counts": status_counts,
            "method_counts": method_counts,
            "success_rate": 0.0,  # Placeholder
            "average_duration": 0.0  # Placeholder
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment stats: {str(e)}"
        )


@router.get("/experiments/summary")
async def get_experiments_summary(
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, Any]:
    """
    Get experiment summary for dashboard.

    Returns summary information for the experiments dashboard.
    """
    try:
        experiments = await experiment_service.list_experiments(limit=100)

        # Calculate summary stats
        total = len(experiments)
        running = sum(1 for exp in experiments if exp.status == "running")
        completed = sum(1 for exp in experiments if exp.status == "completed")
        failed = sum(1 for exp in experiments if exp.status == "failed")

        # Recent activity (last 5 experiments)
        recent_experiments = experiments[:5] if experiments else []

        return {
            "total_experiments": total,
            "running_experiments": running,
            "completed_experiments": completed,
            "failed_experiments": failed,
            "recent_experiments": [
                {
                    "id": exp.id,
                    "status": exp.status,
                    "route_id": exp.route_id,
                    "created_at": exp.created_at.isoformat(),
                    "search_method": exp.search_method
                }
                for exp in recent_experiments
            ]
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment summary: {str(e)}"
        )


@router.get("/experiments/count")
async def get_experiments_count(
    status_filter: Optional[str] = Query(None),
    search_method: Optional[str] = Query(None),
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, int]:
    """
    Get count of experiments with optional filtering.

    Returns the count of experiments matching the specified filters.
    """
    try:
        experiments = await experiment_service.list_experiments(
            limit=10000,  # Large limit to get all
            status_filter=status_filter,
            search_method=search_method
        )

        return {"count": len(experiments)}

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment count: {str(e)}"
        )


@router.get("/experiments/status-counts")
async def get_experiments_status_counts(
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, int]:
    """
    Get count of experiments by status.

    Returns the number of experiments in each status.
    """
    try:
        experiments = await experiment_service.list_experiments(limit=10000)

        status_counts = {}
        for exp in experiments:
            status_counts[exp.status] = status_counts.get(exp.status, 0) + 1

        # Ensure all possible statuses are included
        for status_enum in ["created", "running", "completed", "failed", "stopped"]:
            if status_enum not in status_counts:
                status_counts[status_enum] = 0

        return status_counts

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get status counts: {str(e)}"
        )


@router.get("/experiments/{experiment_id}", response_model=ExperimentStatus)
async def get_experiment(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Get detailed information about a specific experiment.

    Returns comprehensive experiment information including
    configuration, status, and results.
    """
    try:
        experiment = await experiment_service.get_experiment(experiment_id)

        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return experiment

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment: {str(e)}"
        )


@router.patch("/experiments/{experiment_id}", response_model=ExperimentStatus)
async def update_experiment(
    experiment_id: str,
    update: ExperimentUpdate,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Update experiment configuration or metadata.

    Allows updating experiment settings and metadata.
    Running experiments cannot have their core configuration changed.
    """
    try:
        experiment = await experiment_service.update_experiment(experiment_id, update)

        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return experiment

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update experiment: {str(e)}"
        )


@router.post("/experiments/{experiment_id}/start", response_model=ExperimentStatus)
async def start_experiment(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Start a fuzzing experiment.

    Begins execution of the specified experiment in the background.
    Returns the updated experiment status.
    """
    try:
        return await experiment_service.start_experiment(experiment_id)

    except ValueError as e:
        detail = str(e)
        status_code = status.HTTP_404_NOT_FOUND if "not found" in detail else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=status_code, detail=detail)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to start experiment: {str(e)}"
        )


@router.post("/experiments/{experiment_id}/stop", response_model=ExperimentStatus)
async def stop_experiment(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Stop a running fuzzing experiment.

    Gracefully stops the specified experiment and returns
    the final status.
    """
    try:
        return await experiment_service.stop_experiment(experiment_id)

    except ValueError as e:
        detail = str(e)
        status_code = status.HTTP_404_NOT_FOUND if "not found" in detail else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=status_code, detail=detail)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to stop experiment: {str(e)}"
        )


@router.get("/experiments/{experiment_id}/status", response_model=ExperimentStatus)
async def get_experiment_status(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Get the current status of an experiment.

    Returns real-time status information including progress,
    current iteration, and any errors.
    """
    try:
        experiment = await experiment_service.get_experiment(experiment_id)

        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return experiment

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment status: {str(e)}"
        )


@router.get("/experiments/{experiment_id}/results", response_model=ExperimentResult)
async def get_experiment_results(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentResult:
    """
    Get experiment results and analysis.

    Returns comprehensive results including statistics,
    best solutions, and performance metrics.
    """
    try:
        results = await experiment_service.get_experiment_results(experiment_id)

        if not results:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Results for experiment {experiment_id} not found"
            )

        return results

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment results: {str(e)}"
        )


@router.get("/experiments/{experiment_id}/logs")
async def get_experiment_logs(
    experiment_id: str,
    lines: int = Query(100, ge=1, le=10000, description="Number of log lines to return"),
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, Any]:
    """
    Get experiment logs.

    Returns recent log entries for the specified experiment.
    """
    try:
        # Check if experiment exists
        experiment = await experiment_service.get_experiment(experiment_id)
        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        # Get recent logs using simple log reading
        log_entries = await get_experiment_logs_simple(experiment_id, lines, experiment_service)

        # Format logs for response
        formatted_logs = []
        for log_line, log_level in log_entries:
            formatted_logs.append({
                "message": log_line,
                "level": log_level,
                "timestamp": None  # Simple implementation doesn't extract timestamps
            })

        return {
            "experiment_id": experiment_id,
            "logs": formatted_logs,
            "lines_returned": len(formatted_logs),
            "total_lines_requested": lines
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get experiment logs: {str(e)}"
        )


@router.post("/experiments/{experiment_id}/duplicate", response_model=ExperimentStatus, status_code=status.HTTP_201_CREATED)
async def duplicate_experiment(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> ExperimentStatus:
    """
    Duplicate an existing experiment.

    Creates a copy of the experiment with the same configuration
    but a new ID and reset status.
    """
    try:
        duplicated_experiment = await experiment_service.duplicate_experiment(experiment_id)

        if not duplicated_experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return duplicated_experiment

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to duplicate experiment: {str(e)}"
        )


@router.delete("/experiments/{experiment_id}")
async def delete_experiment(
    experiment_id: str,
    experiment_service: ExperimentService = Depends(get_experiment_service)
) -> Dict[str, str]:
    """
    Delete an experiment and its associated data.

    Permanently removes the experiment and all its data.
    Running experiments will be stopped first.
    """
    try:
        success = await experiment_service.delete_experiment(experiment_id)

        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return {"message": f"Experiment {experiment_id} deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete experiment: {str(e)}"
        )
