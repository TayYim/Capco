"""
Configuration management for the FastAPI backend.

Handles environment variables, application settings, and
configuration validation.
"""

from functools import lru_cache
import json
from typing import List
from pydantic_settings import BaseSettings
from pydantic import Field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
PATH_CONFIG_KEYS = {"CARLA_ROOT", "PROJECT_ROOT"}


def _load_env_config() -> dict:
    config_path = PROJECT_ROOT / "env_config.json"
    if not config_path.exists():
        return {}

    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    env = config.get("env", {})
    return env if isinstance(env, dict) else {}


def _env_config_value(key: str, fallback: str) -> str:
    value = _load_env_config().get(key)
    if not value:
        return fallback

    value = str(value)
    if key in PATH_CONFIG_KEYS:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return str(path.resolve())

    return value


class Settings(BaseSettings):
    """Application settings."""

    # Server configuration
    host: str = Field(default="127.0.0.1", description="Server host")
    port: int = Field(default=8089, description="Server port")
    debug: bool = Field(default=True, description="Debug mode")

    # CORS configuration
    allowed_origins: List[str] = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        description="Allowed CORS origins"
    )

    # Fuzzing framework paths
    carla_path: str = Field(
        default_factory=lambda: _env_config_value(
            "CARLA_ROOT",
            str(PROJECT_ROOT / "dependencies" / "CARLA_0.9.15")
        ),
        description="Path to CARLA installation"
    )
    project_root: str = Field(
        default_factory=lambda: _env_config_value("PROJECT_ROOT", str(PROJECT_ROOT)),
        description="Path to project root directory"
    )

    # Experiment configuration
    max_concurrent_experiments: int = Field(
        default=1,
        description="Maximum number of concurrent experiments"
    )
    default_timeout: int = Field(
        default=300,
        description="Default experiment timeout in seconds"
    )

    # File storage configuration
    output_dir: str = Field(
        default="output",
        description="Directory for experiment outputs"
    )
    max_file_size: int = Field(
        default=100 * 1024 * 1024,  # 100MB
        description="Maximum file upload size in bytes"
    )

    # Database configuration (optional)
    database_url: str = Field(
        default="sqlite:///" + str(Path(__file__).parent.parent.parent.parent / "experiments.db"),
        description="Database URL for experiment history"
    )

    # No security configuration needed for prototype

    # Logging configuration
    log_level: str = Field(
        default="INFO",
        description="Logging level"
    )

    class Config:
        env_file = ".env"
        env_prefix = "FUZZING_"


@lru_cache()
def get_settings() -> Settings:
    """Get application settings (cached)."""
    return Settings()
