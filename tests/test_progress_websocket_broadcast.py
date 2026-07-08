import asyncio
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from api.websockets import console_logs  # noqa: E402


def test_progress_broadcast_uses_progress_connection_key(monkeypatch):
    calls = []

    async def fake_send_message(message, experiment_id):
        calls.append((message, experiment_id))

    monkeypatch.setattr(console_logs.manager, "send_message", fake_send_message)

    asyncio.run(
        console_logs.broadcast_progress_update(
            "exp-1",
            {"best_reward": 0.25, "reward_history": [{"reward": 0.25}]},
        )
    )

    assert calls == [
        (
            {
                "type": "progress",
                "experiment_id": "exp-1",
                "data": {"best_reward": 0.25, "reward_history": [{"reward": 0.25}]},
                "timestamp": calls[0][0]["timestamp"],
            },
            "exp-1_progress",
        )
    ]
