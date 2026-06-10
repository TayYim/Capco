"""
File service for handling experiment file operations.

This service manages file operations including downloads, previews,
archives, and data analysis for experiment results.
"""

import zipfile
import tarfile
import csv
import json
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple, Generator, AsyncGenerator
import logging
from datetime import datetime, timedelta
import asyncio
import shutil
import mimetypes
import pandas as pd
import numpy as np
import re

from models.api import FileInfo, FilePreview, ExperimentAnalysis, VideoArtifactInfo
from core.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

PLAYABLE_VIDEO_EXTENSIONS = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}
PREFERRED_VIDEO_FILENAMES = (
    "simulation.mp4",
    "experiment.mp4",
    "clip.mp4",
    "simulation.webm",
    "experiment.webm",
    "clip.webm",
)
SAFE_VIDEO_ARTIFACT_ID = re.compile(r"^[A-Za-z0-9_-]+$")


class FileService:
    """Service for managing experiment files and data analysis."""
    
    def __init__(self):
        # Ensure output_dir is relative to project root, not backend directory
        if Path(settings.output_dir).is_absolute():
            self.output_base_dir = Path(settings.output_dir)
        else:
            # If relative, assume it's relative to project root
            # Go up from services -> backend -> src -> project root
            project_root = Path(__file__).parent.parent.parent.parent  # services -> backend -> src -> project root
            self.output_base_dir = project_root / settings.output_dir
        self.max_preview_lines = 1000
        self.max_file_size_for_preview = 10 * 1024 * 1024  # 10MB
    
    async def list_experiment_files(self, experiment_id: str) -> Optional[List[FileInfo]]:
        """
        List all files for an experiment.
        
        Args:
            experiment_id: Experiment ID
            
        Returns:
            List of file information or None if experiment not found
        """
        try:
            experiment_dir = self._get_experiment_directory(experiment_id)
            if not experiment_dir or not experiment_dir.exists():
                return None
            
            files = []
            for file_path in experiment_dir.rglob("*"):
                if file_path.is_file():
                    try:
                        stat = file_path.stat()
                        file_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
                        
                        files.append(FileInfo(
                            name=file_path.name,
                            size=stat.st_size,
                            modified=datetime.fromtimestamp(stat.st_mtime).isoformat(),
                            type=file_type
                        ))
                    except Exception as e:
                        logger.warning(f"Error getting file info for {file_path}: {e}")
                        continue
            
            # Sort by modification time (newest first)
            files.sort(key=lambda f: f.modified, reverse=True)
            return files
            
        except Exception as e:
            logger.error(f"Error listing files for experiment {experiment_id}: {e}")
            return None
    
    async def get_file_path(self, experiment_id: str, filename: str) -> Optional[Path]:
        """
        Get the file path for a specific experiment file.
        
        Args:
            experiment_id: Experiment ID
            filename: File name
            
        Returns:
            File path if valid and exists, None otherwise
        """
        try:
            experiment_dir = self._get_experiment_directory(experiment_id)
            if not experiment_dir or not experiment_dir.exists():
                return None
            
            # Security check: ensure filename doesn't contain path traversal
            if ".." in filename or "/" in filename or "\\" in filename:
                logger.warning(f"Potentially unsafe filename: {filename}")
                return None
            
            file_path = experiment_dir / filename
            
            # Ensure the file is within the experiment directory
            try:
                file_path.resolve().relative_to(experiment_dir.resolve())
            except ValueError:
                logger.warning(f"File path outside experiment directory: {file_path}")
                return None
            
            return file_path if file_path.exists() else None
            
        except Exception as e:
            logger.error(f"Error getting file path for {experiment_id}/{filename}: {e}")
            return None

    async def get_experiment_video(self, experiment_id: str) -> VideoArtifactInfo:
        """Get browser-playable simulation video metadata for an experiment."""
        return self.get_experiment_video_sync(experiment_id)

    async def get_experiment_video_file(self, experiment_id: str) -> Optional[Path]:
        """Get the strict path to the experiment video file if available."""
        video = self.get_experiment_video_sync(experiment_id)
        if not video.available or not video.artifact_id:
            return None

        return self.get_experiment_video_artifact_file_sync(experiment_id, video.artifact_id)

    async def list_experiment_video_artifacts(self, experiment_id: str) -> List[VideoArtifactInfo]:
        """List all browser-playable video artifacts for an experiment."""
        return self.get_experiment_video_artifacts_sync(experiment_id)

    async def get_experiment_video_artifact_file(self, experiment_id: str, artifact_id: str) -> Optional[Path]:
        """Get the strict path for a selected video artifact."""
        return self.get_experiment_video_artifact_file_sync(experiment_id, artifact_id)

    def get_experiment_video_sync(self, experiment_id: str) -> VideoArtifactInfo:
        """
        Strictly discover a browser-playable video in the recorded output directory.

        This intentionally avoids the generic latest fuzzing_* fallback, since a
        video from the wrong experiment would be worse than no video.
        """
        try:
            experiment_dir = self._get_recorded_experiment_directory(experiment_id)
            if not experiment_dir:
                return self._unavailable_video_info(
                    experiment_id,
                    "No recorded output directory is available for this experiment."
                )

            artifact_paths = self._discover_video_artifact_paths(experiment_dir)
            video_path = artifact_paths[0][1] if artifact_paths else None
            if not video_path:
                return self._unavailable_video_info(
                    experiment_id,
                    "No browser-playable simulation video artifact is available for this experiment."
                )

            artifact_id, _, iteration, run_number = artifact_paths[0]
            return self._video_artifact_info(
                experiment_id,
                artifact_id,
                video_path,
                iteration=iteration,
                run_number=run_number,
                legacy_stream=True,
            )
        except Exception as e:
            logger.error(f"Error looking up video for experiment {experiment_id}: {e}")
            return VideoArtifactInfo(
                available=False,
                status="error",
                message=f"Failed to inspect simulation video artifact: {e}",
            )

    def _missing_video_info(self, message: str) -> VideoArtifactInfo:
        return VideoArtifactInfo(
            available=False,
            status="missing",
            artifact_id=None,
            label=None,
            iteration=None,
            run_number=None,
            filename=None,
            size=None,
            modified=None,
            mime_type=None,
            stream_url=None,
            message=message,
        )

    def _unavailable_video_info(self, experiment_id: str, missing_message: str) -> VideoArtifactInfo:
        if self._get_experiment_status(experiment_id) == "running":
            return VideoArtifactInfo(
                available=False,
                status="running",
                artifact_id=None,
                label=None,
                iteration=None,
                run_number=None,
                filename=None,
                size=None,
                modified=None,
                mime_type=None,
                stream_url=None,
                message="Simulation video will appear when a compressed artifact is available.",
            )

        return self._missing_video_info(missing_message)

    def _get_experiment_status(self, experiment_id: str) -> Optional[str]:
        try:
            from services import experiment_service as experiment_service_module
            experiment_service = experiment_service_module.get_experiment_service()
            status_entry = getattr(experiment_service, "experiment_status", {}).get(experiment_id)
            if not status_entry:
                return None

            status = (
                status_entry.get("status")
                if isinstance(status_entry, dict)
                else getattr(status_entry, "status", None)
            )
            if hasattr(status, "value"):
                status = status.value
            return str(status) if status else None
        except Exception as e:
            logger.debug(f"Could not resolve experiment status for video: {e}")
            return None

    def _find_video_artifact(self, experiment_dir: Path) -> Optional[Path]:
        if not experiment_dir.exists() or not experiment_dir.is_dir():
            return None

        artifact_paths = self._discover_video_artifact_paths(experiment_dir)
        return artifact_paths[0][1] if artifact_paths else None

    def get_experiment_video_artifacts_sync(self, experiment_id: str) -> List[VideoArtifactInfo]:
        """Strictly list playable videos from the recorded output directory."""
        experiment_dir = self._get_recorded_experiment_directory(experiment_id)
        if not experiment_dir:
            return []

        return [
            self._video_artifact_info(
                experiment_id,
                artifact_id,
                video_path,
                iteration=iteration,
                run_number=run_number,
            )
            for artifact_id, video_path, iteration, run_number in self._discover_video_artifact_paths(experiment_dir)
        ]

    def get_experiment_video_artifact_file_sync(self, experiment_id: str, artifact_id: str) -> Optional[Path]:
        """Resolve an opaque artifact ID to a video file under the recorded directory."""
        if not SAFE_VIDEO_ARTIFACT_ID.fullmatch(artifact_id or ""):
            logger.warning(f"Unsafe video artifact id: {artifact_id}")
            return None

        experiment_dir = self._get_recorded_experiment_directory(experiment_id)
        if not experiment_dir:
            return None

        experiment_root = experiment_dir.resolve()
        for candidate_id, video_path, _iteration, _run_number in self._discover_video_artifact_paths(experiment_dir):
            if candidate_id != artifact_id:
                continue
            try:
                resolved = video_path.resolve()
                resolved.relative_to(experiment_root)
            except ValueError:
                logger.warning(f"Video artifact escapes experiment directory: {video_path}")
                return None
            return video_path if video_path.exists() else None
        return None

    def _discover_video_artifact_paths(self, experiment_dir: Path) -> List[Tuple[str, Path, Optional[int], Optional[int]]]:
        if not experiment_dir.exists() or not experiment_dir.is_dir():
            return []

        discovered: List[Tuple[str, Path, Optional[int], Optional[int]]] = []
        seen_ids: set[str] = set()
        experiment_root = experiment_dir.resolve()

        def is_safe_video_file(path: Path) -> bool:
            if not path.is_file() or path.suffix.lower() not in PLAYABLE_VIDEO_EXTENSIONS:
                return False
            try:
                path.resolve().relative_to(experiment_root)
            except ValueError:
                logger.warning(f"Skipping video artifact outside experiment directory: {path}")
                return False
            return True

        videos_dir = experiment_dir / "videos"
        if videos_dir.is_dir():
            for path in sorted(videos_dir.iterdir()):
                if not is_safe_video_file(path):
                    continue
                match = re.fullmatch(r"run_(\d{4,})", path.stem)
                artifact_id = path.stem
                if not SAFE_VIDEO_ARTIFACT_ID.fullmatch(artifact_id) or artifact_id in seen_ids:
                    continue
                run_number = int(match.group(1)) if match else None
                discovered.append((artifact_id, path, None, run_number))
                seen_ids.add(artifact_id)

        for filename in PREFERRED_VIDEO_FILENAMES:
            candidate = experiment_dir / filename
            if is_safe_video_file(candidate):
                artifact_id = "combined" if filename.startswith("simulation.") else candidate.stem
                if artifact_id not in seen_ids:
                    discovered.append((artifact_id, candidate, None, None))
                    seen_ids.add(artifact_id)

        candidates = [
            path for path in experiment_dir.iterdir()
            if is_safe_video_file(path)
        ]
        candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        for path in candidates:
            artifact_id = path.stem
            if artifact_id == "simulation":
                artifact_id = "combined"
            if not SAFE_VIDEO_ARTIFACT_ID.fullmatch(artifact_id) or artifact_id in seen_ids:
                continue
            discovered.append((artifact_id, path, None, None))
            seen_ids.add(artifact_id)

        return discovered

    def _video_artifact_info(
        self,
        experiment_id: str,
        artifact_id: str,
        video_path: Path,
        *,
        iteration: Optional[int],
        run_number: Optional[int],
        legacy_stream: bool = False,
    ) -> VideoArtifactInfo:
        stat = video_path.stat()
        mime_type = PLAYABLE_VIDEO_EXTENSIONS.get(video_path.suffix.lower(), "application/octet-stream")
        label = (
            f"Iteration {iteration}"
            if iteration is not None
            else f"Run {run_number}"
            if run_number is not None
            else "Combined simulation"
        )
        stream_url = (
            f"/api/results/video/{experiment_id}/stream"
            if legacy_stream
            else f"/api/results/video/{experiment_id}/artifacts/{artifact_id}/stream"
        )
        return VideoArtifactInfo(
            available=True,
            status="ready",
            artifact_id=artifact_id,
            label=label,
            iteration=iteration,
            run_number=run_number,
            filename=video_path.name,
            size=stat.st_size,
            modified=datetime.fromtimestamp(stat.st_mtime).isoformat(),
            mime_type=mime_type,
            stream_url=stream_url,
            message=None,
        )

    def _get_recorded_experiment_directory(self, experiment_id: str) -> Optional[Path]:
        try:
            from services import experiment_service as experiment_service_module
            experiment_service = experiment_service_module.get_experiment_service()

            actual_dirs = getattr(experiment_service, "_actual_output_dirs", {})
            actual_output_dir = actual_dirs.get(experiment_id)
            if actual_output_dir:
                actual_path = Path(actual_output_dir)
                if actual_path.exists():
                    return actual_path

            status_dict = getattr(experiment_service, "experiment_status", {}).get(experiment_id)
            if not status_dict:
                return None

            output_dir = (
                status_dict.get("output_directory")
                if isinstance(status_dict, dict)
                else getattr(status_dict, "output_directory", None)
            )
            if not output_dir:
                return None

            output_path = Path(output_dir)
            return output_path if output_path.exists() else None
        except Exception as e:
            logger.debug(f"Could not resolve recorded output directory for video: {e}")
            return None
    
    async def create_experiment_archive(
        self, 
        experiment_id: str, 
        format: str = "zip"
    ) -> Tuple[Optional[AsyncGenerator[bytes, None]], Optional[str]]:
        """
        Create an archive of all experiment files.
        
        Args:
            experiment_id: Experiment ID
            format: Archive format ("zip" or "tar")
            
        Returns:
            Tuple of (stream_generator, filename) or (None, None) if error
        """
        try:
            experiment_dir = self._get_experiment_directory(experiment_id)
            if not experiment_dir or not experiment_dir.exists():
                return None, None
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"experiment_{experiment_id}_{timestamp}.{format}"
            
            if format == "zip":
                stream = self._create_zip_stream(experiment_dir)
            elif format == "tar":
                stream = self._create_tar_stream(experiment_dir)
            else:
                raise ValueError(f"Unsupported archive format: {format}")
            
            return stream, filename
            
        except Exception as e:
            logger.error(f"Error creating archive for experiment {experiment_id}: {e}")
            return None, None
    
    async def preview_file(
        self, 
        experiment_id: str, 
        filename: str, 
        max_lines: int = 100
    ) -> Optional[FilePreview]:
        """
        Preview file contents.
        
        Args:
            experiment_id: Experiment ID
            filename: File name
            max_lines: Maximum lines to preview
            
        Returns:
            File preview data or None if error
        """
        try:
            file_path = await self.get_file_path(experiment_id, filename)
            if not file_path:
                return None
            
            # Check file size
            file_size = file_path.stat().st_size
            if file_size > self.max_file_size_for_preview:
                return FilePreview(
                    filename=filename,
                    content=f"File too large for preview ({file_size:,} bytes). Maximum size is {self.max_file_size_for_preview:,} bytes.",
                    is_truncated=True,
                    total_lines=0,
                    displayed_lines=0
                )
            
            # Determine if file is text
            if not self._is_text_file(file_path):
                return FilePreview(
                    filename=filename,
                    content="Binary file - cannot preview",
                    is_truncated=False,
                    total_lines=0,
                    displayed_lines=0
                )
            
            # Read and preview file
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                lines = []
                total_lines = 0
                
                for line in f:
                    total_lines += 1
                    if len(lines) < max_lines:
                        lines.append(line.rstrip('\n\r'))
                    elif len(lines) >= max_lines:
                        # Count remaining lines without storing them
                        for _ in f:
                            total_lines += 1
                        break
                
                is_truncated = total_lines > max_lines
                content = '\n'.join(lines)
                
                return FilePreview(
                    filename=filename,
                    content=content,
                    is_truncated=is_truncated,
                    total_lines=total_lines,
                    displayed_lines=len(lines)
                )
            
        except Exception as e:
            logger.error(f"Error previewing file {experiment_id}/{filename}: {e}")
            return None
    
    async def analyze_experiment_data(self, experiment_id: str) -> Optional[ExperimentAnalysis]:
        """
        Analyze experiment data and generate insights.
        
        Args:
            experiment_id: Experiment ID
            
        Returns:
            Experiment analysis or None if error
        """
        try:
            experiment_dir = self._get_experiment_directory(experiment_id)
            if not experiment_dir or not experiment_dir.exists():
                return None
            
            # Load experiment results
            search_history_file = experiment_dir / "search_history.csv"
            best_solution_file = experiment_dir / "best_solution.json"
            
            if not search_history_file.exists():
                logger.warning(f"No search history found for experiment {experiment_id}")
                return None
            
            # Load best solution data
            best_solution_data = {}
            if best_solution_file.exists():
                with open(best_solution_file, 'r') as f:
                    best_solution_data = json.load(f)
            
            # Load and analyze search history
            try:
                df = pd.read_csv(search_history_file)
            except Exception as e:
                logger.error(f"Error reading search history CSV: {e}")
                return None
            
            if df.empty:
                return None
            
            # Calculate summary statistics
            total_iterations = len(df)
            collision_rate = (df['collision_flag'] == True).sum() / total_iterations if total_iterations > 0 else 0
            average_reward = df['reward'].mean() if 'reward' in df.columns else 0
            best_reward = df['reward'].min() if 'reward' in df.columns else 0  # Lower is better
            
            # Calculate total duration
            total_duration = 0.0
            if 'iteration' in df.columns and len(df) > 1:
                # Estimate duration based on iterations (placeholder)
                total_duration = len(df) * 30.0  # Assume 30 seconds per iteration
            
            # Generate trends
            reward_over_time = []
            if 'iteration' in df.columns and 'reward' in df.columns:
                for _, row in df.iterrows():
                    reward_over_time.append({
                        "iteration": int(row['iteration']),
                        "reward": float(row['reward']) if pd.notna(row['reward']) else 0.0
                    })
            
            collision_distribution = {}
            if 'collision_flag' in df.columns:
                collision_counts = df['collision_flag'].value_counts()
                for value, count in collision_counts.items():
                    collision_distribution[str(value)] = int(count)
            
            # Analyze parameters
            best_parameters = best_solution_data.get("best_parameters", {})
            
            # Calculate parameter correlations (simplified)
            parameter_correlations = {}
            parameter_columns = [col for col in df.columns if col not in [
                'iteration', 'method', 'reward', 'collision_flag', 'min_ttc', 'distance'
            ]]
            
            if 'reward' in df.columns and parameter_columns:
                for param_col in parameter_columns:
                    try:
                        correlation = df[param_col].corr(df['reward'])
                        if pd.notna(correlation):
                            parameter_correlations[param_col] = float(correlation)
                    except Exception:
                        continue
            
            return ExperimentAnalysis(
                experiment_id=experiment_id,
                summary={
                    "total_iterations": total_iterations,
                    "collision_rate": collision_rate,
                    "average_reward": average_reward,
                    "best_reward": best_reward,
                    "total_duration": total_duration
                },
                trends={
                    "reward_over_time": reward_over_time,
                    "collision_distribution": collision_distribution
                },
                parameters={
                    "best_parameters": best_parameters,
                    "parameter_correlations": parameter_correlations
                }
            )
            
        except Exception as e:
            logger.error(f"Error analyzing experiment data for {experiment_id}: {e}")
            return None
    
    async def delete_experiment_files(self, experiment_id: str) -> bool:
        """
        Delete all files for an experiment.
        
        Args:
            experiment_id: Experiment ID
            
        Returns:
            True if successful, False otherwise
        """
        try:
            experiment_dir = self._get_experiment_directory(experiment_id)
            if not experiment_dir or not experiment_dir.exists():
                return False
            
            shutil.rmtree(experiment_dir)
            logger.info(f"Deleted experiment files for {experiment_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error deleting files for experiment {experiment_id}: {e}")
            return False
    
    async def cleanup_old_files(self, days_old: int, dry_run: bool = False) -> Dict[str, Any]:
        """
        Clean up old experiment files.
        
        Args:
            days_old: Delete files older than this many days
            dry_run: If True, only report what would be deleted
            
        Returns:
            Cleanup report
        """
        try:
            cutoff_date = datetime.now() - timedelta(days=days_old)
            deleted_experiments = []
            total_size_freed = 0
            
            if not self.output_base_dir.exists():
                return {
                    "deleted_experiments": [],
                    "total_size_freed": 0,
                    "dry_run": dry_run,
                    "message": "Output directory does not exist"
                }
            
            for experiment_dir in self.output_base_dir.iterdir():
                if not experiment_dir.is_dir():
                    continue
                
                try:
                    # Check if directory is old enough
                    dir_modified = datetime.fromtimestamp(experiment_dir.stat().st_mtime)
                    if dir_modified > cutoff_date:
                        continue
                    
                    # Calculate directory size
                    dir_size = sum(f.stat().st_size for f in experiment_dir.rglob('*') if f.is_file())
                    
                    deleted_experiments.append({
                        "experiment_id": experiment_dir.name,
                        "modified_date": dir_modified.isoformat(),
                        "size_bytes": dir_size
                    })
                    
                    total_size_freed += dir_size
                    
                    # Delete if not dry run
                    if not dry_run:
                        shutil.rmtree(experiment_dir)
                        logger.info(f"Deleted old experiment directory: {experiment_dir}")
                
                except Exception as e:
                    logger.warning(f"Error processing directory {experiment_dir}: {e}")
                    continue
            
            return {
                "deleted_experiments": deleted_experiments,
                "total_size_freed": total_size_freed,
                "dry_run": dry_run,
                "message": f"{'Would delete' if dry_run else 'Deleted'} {len(deleted_experiments)} experiments ({total_size_freed:,} bytes)"
            }
            
        except Exception as e:
            logger.error(f"Error during cleanup: {e}")
            return {
                "deleted_experiments": [],
                "total_size_freed": 0,
                "dry_run": dry_run,
                "error": str(e)
            }
    
    def _get_experiment_directory(self, experiment_id: str) -> Optional[Path]:
        """Get the directory path for an experiment."""
        try:
            # First try to get the actual output directory from ExperimentService
            try:
                from services.experiment_service import get_experiment_service
                experiment_service = get_experiment_service()
                
                # Check if experiment exists and get its output directory
                if experiment_id in experiment_service.experiment_status:
                    output_dir = experiment_service.experiment_status[experiment_id].get("output_directory")
                    if output_dir:
                        dir_path = Path(output_dir)
                        if dir_path.exists() and self._has_experiment_results(dir_path):
                            logger.info(f"Found experiment directory from ExperimentService: {dir_path}")
                            return dir_path
            except Exception as e:
                logger.debug(f"Could not get directory from ExperimentService: {e}")
            
            # Fallback: Handle different possible naming patterns (but verify they have results)
            possible_patterns = [
                f"experiment_{experiment_id}",
                f"fuzzing_*_{experiment_id}_*",
                experiment_id
            ]
            
            for pattern in possible_patterns:
                if "*" in pattern:
                    # Use glob for patterns with wildcards
                    matches = list(self.output_base_dir.glob(pattern))
                    for match in matches:
                        if self._has_experiment_results(match):
                            logger.info(f"Found experiment directory via pattern matching: {match}")
                            return match
                else:
                    # Direct path check
                    dir_path = self.output_base_dir / pattern
                    if dir_path.exists() and self._has_experiment_results(dir_path):
                        logger.info(f"Found experiment directory via direct path: {dir_path}")
                        return dir_path
            
            logger.error(f"No valid experiment directory with results found for {experiment_id}")
            return None
            
        except Exception as e:
            logger.error(f"Error getting experiment directory for {experiment_id}: {e}")
            return None

    def _has_experiment_results(self, directory: Path) -> bool:
        """Check if a directory contains actual experiment results (not just config)."""
        try:
            if not directory.exists():
                return False
            
            # Look for key result files that indicate this is a real experiment output
            result_indicators = [
                "best_solution.json",
                "search_history.csv", 
                "experiment_results.csv",
                "fuzzing.log"
            ]
            
            for indicator in result_indicators:
                if (directory / indicator).exists():
                    return True
            
            # If we only find experiment_config.json and nothing else, it's not a real result directory
            files = list(directory.iterdir())
            if len(files) == 1 and files[0].name == "experiment_config.json":
                return False
                
            return False
            
        except Exception as e:
            logger.debug(f"Error checking if {directory} has experiment results: {e}")
            return False
    
    def _is_text_file(self, file_path: Path) -> bool:
        """Check if a file is a text file."""
        try:
            # Check by extension first
            text_extensions = {'.txt', '.csv', '.json', '.log', '.yaml', '.yml', '.py', '.md'}
            if file_path.suffix.lower() in text_extensions:
                return True
            
            # Check MIME type
            mime_type, _ = mimetypes.guess_type(str(file_path))
            if mime_type and mime_type.startswith('text/'):
                return True
            
            # Check first few bytes for binary content
            with open(file_path, 'rb') as f:
                chunk = f.read(1024)
                if b'\x00' in chunk:  # Null bytes indicate binary
                    return False
            
            return True
            
        except Exception:
            return False
    
    async def _create_zip_stream(self, directory: Path) -> AsyncGenerator[bytes, None]:
        """Create a streaming ZIP archive."""
        import io
        import asyncio
        
        def create_zip():
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
                for file_path in directory.rglob('*'):
                    if file_path.is_file():
                        arcname = file_path.relative_to(directory)
                        zf.write(file_path, arcname)
            return zip_buffer.getvalue()
        
        # Create ZIP in thread pool to avoid blocking
        zip_data = await asyncio.get_event_loop().run_in_executor(None, create_zip)
        
        # Yield data in chunks
        chunk_size = 8192
        for i in range(0, len(zip_data), chunk_size):
            yield zip_data[i:i + chunk_size]
    
    async def _create_tar_stream(self, directory: Path) -> AsyncGenerator[bytes, None]:
        """Create a streaming TAR archive."""
        import io
        import asyncio
        
        def create_tar():
            tar_buffer = io.BytesIO()
            with tarfile.open(fileobj=tar_buffer, mode='w') as tf:
                for file_path in directory.rglob('*'):
                    if file_path.is_file():
                        arcname = file_path.relative_to(directory)
                        tf.add(file_path, arcname)
            return tar_buffer.getvalue()
        
        # Create TAR in thread pool to avoid blocking
        tar_data = await asyncio.get_event_loop().run_in_executor(None, create_tar)
        
        # Yield data in chunks
        chunk_size = 8192
        for i in range(0, len(tar_data), chunk_size):
            yield tar_data[i:i + chunk_size]


# Dependency injection
_file_service = None

def get_file_service() -> FileService:
    """Get file service instance."""
    global _file_service
    if _file_service is None:
        _file_service = FileService()
    return _file_service
