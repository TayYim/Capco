"""
WebSocket handlers for real-time console log streaming.

Provides real-time streaming of experiment logs and progress
updates to connected clients.
"""

import asyncio
import json
import sys
from typing import Dict, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pathlib import Path

# Add the backend directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# Simple log streaming functionality to avoid import issues
import aiofiles
from core.config import get_settings

# Store active log streaming tasks
active_log_tasks = {}


def _configured_output_base() -> Path:
    settings = get_settings()
    output_base = Path(settings.output_dir)
    if not output_base.is_absolute():
        output_base = Path(settings.project_root) / output_base
    return output_base


def _resolve_output_directory(output_directory: str | None) -> Path | None:
    if not output_directory:
        return None

    output_path = Path(output_directory)
    if not output_path.is_absolute():
        output_path = Path(get_settings().project_root) / output_path
    return output_path


async def _service_log_candidates(experiment_id: str) -> list[Path]:
    try:
        from services.experiment_service import get_experiment_service

        experiment_service = get_experiment_service()
        candidates = []

        actual_output_dir = getattr(experiment_service, "_actual_output_dirs", {}).get(experiment_id)
        actual_output_path = _resolve_output_directory(actual_output_dir)
        if actual_output_path:
            candidates.append(actual_output_path / "fuzzing.log")

        experiment = await experiment_service.get_experiment(experiment_id)
        recorded_output_path = _resolve_output_directory(
            experiment.output_directory if experiment else None
        )
        if recorded_output_path:
            candidates.extend([
                recorded_output_path / "fuzzing.log",
                recorded_output_path / "experiment.log",
                recorded_output_path / "output.log",
            ])

        return candidates
    except Exception:
        return []


async def _find_log_file(experiment_id: str) -> Path | None:
    output_base = _configured_output_base()
    candidate_paths = await _service_log_candidates(experiment_id)
    candidate_paths.extend([
        output_base / f"experiment_{experiment_id}" / "fuzzing.log",
        output_base / experiment_id / "fuzzing.log",
    ])

    for candidate in candidate_paths:
        if candidate.exists():
            return candidate

    return None


def _detect_log_level(line: str) -> str:
    line_lower = line.lower()
    if any(word in line_lower for word in ["error", "failed", "exception"]):
        return "ERROR"
    if any(word in line_lower for word in ["warning", "warn"]):
        return "WARNING"
    if any(word in line_lower for word in ["collision", "found"]):
        return "SUCCESS"
    return "INFO"

async def simple_log_streaming(experiment_id: str):
    """Simple log streaming function."""
    try:
        log_file = None
        last_position = 0
        waiting_notice_sent = False

        while True:
            try:
                if not log_file or not log_file.exists():
                    log_file = await _find_log_file(experiment_id)
                    if not log_file:
                        if not waiting_notice_sent:
                            await manager.broadcast_log("Waiting for experiment log file", experiment_id, "INFO")
                            waiting_notice_sent = True
                        await asyncio.sleep(1)
                        continue
                    last_position = 0

                if not log_file.exists():
                    await asyncio.sleep(1)
                    continue

                current_size = log_file.stat().st_size

                if current_size > last_position:
                    # File has grown, read new content
                    async with aiofiles.open(log_file, 'r', encoding='utf-8', errors='replace') as f:
                        await f.seek(last_position)
                        new_content = await f.read()

                        if new_content:
                            # Process new lines
                            lines = new_content.split('\n')
                            for line in lines:
                                line = line.strip()
                                if line:
                                    await manager.broadcast_log(line, experiment_id, _detect_log_level(line))

                            last_position = current_size

                elif current_size < last_position:
                    # File was truncated, start from beginning
                    last_position = 0
                    await manager.broadcast_log("Log file was rotated", experiment_id, "INFO")

                # Wait before checking again
                await asyncio.sleep(0.5)

            except asyncio.CancelledError:
                break
            except Exception as e:
                await manager.broadcast_log(f"Error monitoring log: {str(e)}", experiment_id, "ERROR")
                await asyncio.sleep(2)

    except Exception as e:
        await manager.broadcast_log(f"Fatal error streaming logs: {str(e)}", experiment_id, "ERROR")
# No authentication needed for prototype

router = APIRouter()

# Store active WebSocket connections
active_connections: Dict[str, Set[WebSocket]] = {}


class ConnectionManager:
    """Manages WebSocket connections for experiment log streaming."""

    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, experiment_id: str):
        """Accept a new WebSocket connection for an experiment."""
        await websocket.accept()

        if experiment_id not in self.active_connections:
            self.active_connections[experiment_id] = set()

        self.active_connections[experiment_id].add(websocket)

    def disconnect(self, websocket: WebSocket, experiment_id: str):
        """Remove a WebSocket connection."""
        if experiment_id in self.active_connections:
            self.active_connections[experiment_id].discard(websocket)

            # Clean up empty sets
            if not self.active_connections[experiment_id]:
                del self.active_connections[experiment_id]

    async def send_message(self, message: dict, experiment_id: str):
        """Send a message to all connected clients for an experiment."""
        if experiment_id not in self.active_connections:
            return

        # Create a copy of the set to avoid modification during iteration
        connections = self.active_connections[experiment_id].copy()

        for connection in connections:
            try:
                await connection.send_text(json.dumps(message))
            except Exception:
                # Remove failed connections
                self.disconnect(connection, experiment_id)

    async def broadcast_log(self, log_line: str, experiment_id: str, log_level: str = "INFO"):
        """Broadcast a log line to all connected clients."""
        message = {
            "type": "log",
            "experiment_id": experiment_id,
            "level": log_level,
            "message": log_line,
            "timestamp": asyncio.get_event_loop().time()
        }
        await self.send_message(message, experiment_id)

    async def broadcast_progress(self, progress_data: dict, experiment_id: str):
        """Broadcast progress updates to all connected clients."""
        message = {
            "type": "progress",
            "experiment_id": experiment_id,
            "data": progress_data,
            "timestamp": asyncio.get_event_loop().time()
        }
        await self.send_message(message, experiment_id)


# Global connection manager
manager = ConnectionManager()


@router.websocket("/console/{experiment_id}")
async def websocket_console_logs(
    websocket: WebSocket,
    experiment_id: str
):
    """
    WebSocket endpoint for streaming console logs.

    Streams real-time console logs for the specified experiment
    to connected clients.
    """
    await manager.connect(websocket, experiment_id)

    task = None
    try:
        # Send initial connection confirmation
        await websocket.send_text(json.dumps({
            "type": "connection",
            "status": "connected",
            "experiment_id": experiment_id,
            "message": f"Connected to console logs for experiment {experiment_id}"
        }))

        # Start log streaming for this experiment
        task = active_log_tasks.get(experiment_id)
        if not task or task.done():
            task = asyncio.create_task(simple_log_streaming(experiment_id))
            active_log_tasks[experiment_id] = task

        # Keep connection alive and handle client messages
        while True:
            try:
                # Wait for client messages (like ping/pong for keep-alive)
                data = await websocket.receive_text()
                message = json.loads(data)

                if message.get("type") == "ping":
                    await websocket.send_text(json.dumps({
                        "type": "pong",
                        "timestamp": asyncio.get_event_loop().time()
                    }))

            except asyncio.TimeoutError:
                # Send periodic heartbeat
                await websocket.send_text(json.dumps({
                    "type": "heartbeat",
                    "timestamp": asyncio.get_event_loop().time()
                }))

    except WebSocketDisconnect:
        manager.disconnect(websocket, experiment_id)
    except Exception as e:
        # Log error and clean up connection
        print(f"WebSocket error for experiment {experiment_id}: {e}")
        manager.disconnect(websocket, experiment_id)
    finally:
        if experiment_id not in manager.active_connections:
            task = active_log_tasks.pop(experiment_id, None)
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


@router.websocket("/progress/{experiment_id}")
async def websocket_progress_updates(
    websocket: WebSocket,
    experiment_id: str
):
    """
    WebSocket endpoint for streaming progress updates.

    Streams real-time progress information for the specified
    experiment to connected clients.
    """
    await manager.connect(websocket, f"{experiment_id}_progress")

    try:
        # Send initial connection confirmation
        await websocket.send_text(json.dumps({
            "type": "connection",
            "status": "connected",
            "experiment_id": experiment_id,
            "message": f"Connected to progress updates for experiment {experiment_id}"
        }))

        # Keep connection alive
        while True:
            try:
                data = await websocket.receive_text()
                message = json.loads(data)

                if message.get("type") == "ping":
                    await websocket.send_text(json.dumps({
                        "type": "pong",
                        "timestamp": asyncio.get_event_loop().time()
                    }))

            except asyncio.TimeoutError:
                continue

    except WebSocketDisconnect:
        manager.disconnect(websocket, f"{experiment_id}_progress")
    except Exception as e:
        print(f"WebSocket error for progress {experiment_id}: {e}")
        manager.disconnect(websocket, f"{experiment_id}_progress")


async def stream_logs_for_experiment(experiment_id: str):
    """
    Stream logs for a specific experiment.

    Monitors log files and streams new content to connected WebSocket clients.
    """
    try:
        # Use the simple log streaming function
        await simple_log_streaming(experiment_id)
    except Exception as e:
        # Send error message to connected clients
        await manager.broadcast_log(
            f"Error streaming logs: {str(e)}",
            experiment_id,
            "ERROR"
        )


async def broadcast_progress_update(experiment_id: str, progress_data: dict):
    """
    Public function to broadcast progress updates from experiments.

    Called by the experiment service to send progress updates
    to connected WebSocket clients.
    """
    message = {
        "type": "progress",
        "experiment_id": experiment_id,
        "data": progress_data,
        "timestamp": asyncio.get_event_loop().time()
    }
    await manager.send_message(message, f"{experiment_id}_progress")


async def broadcast_log_message(experiment_id: str, message: str, level: str = "INFO"):
    """
    Public function to broadcast log messages from experiments.

    Called by the experiment service to send log messages
    to connected WebSocket clients.
    """
    await manager.broadcast_log(message, experiment_id, level)
