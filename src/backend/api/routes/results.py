"""
API routes for results management.

Handles result file operations, downloads, and
data analysis for completed experiments.
"""

from pathlib import Path
from typing import AsyncGenerator, List, Optional
import re

from fastapi import APIRouter, HTTPException, Depends, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse

from services.file_service import FileService, get_file_service
from services.experiment_service import ExperimentService, get_experiment_service
from models.api import FileInfo, VideoArtifactInfo
from core.security import get_current_user_optional

router = APIRouter()


def _video_media_type(file_path: Path) -> str:
    return "video/webm" if file_path.suffix.lower() == ".webm" else "video/mp4"


async def _iter_file_range(file_path: Path, start: int, end: int) -> AsyncGenerator[bytes, None]:
    with file_path.open("rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = f.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
    if not match:
        return None

    start_text, end_text = match.groups()
    if not start_text and not end_text:
        return None

    if start_text:
        start = int(start_text)
        end = int(end_text) if end_text else file_size - 1
    else:
        suffix_length = int(end_text)
        if suffix_length <= 0:
            return None
        start = max(file_size - suffix_length, 0)
        end = file_size - 1

    if start >= file_size or end < start:
        return None

    return start, min(end, file_size - 1)


def _stream_video_path(file_path: Path, request: Request):
    file_size = file_path.stat().st_size
    media_type = _video_media_type(file_path)
    range_header = request.headers.get("range")
    base_headers = {
        "Accept-Ranges": "bytes",
        "Content-Type": media_type,
    }

    if not range_header:
        return StreamingResponse(
            _iter_file_range(file_path, 0, file_size - 1),
            status_code=status.HTTP_200_OK,
            media_type=media_type,
            headers={
                **base_headers,
                "Content-Length": str(file_size),
            },
        )

    parsed_range = _parse_range_header(range_header, file_size)
    if not parsed_range:
        return Response(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            headers={
                "Content-Range": f"bytes */{file_size}",
                "Accept-Ranges": "bytes",
            },
        )

    start, end = parsed_range
    return StreamingResponse(
        _iter_file_range(file_path, start, end),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=media_type,
        headers={
            **base_headers,
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(end - start + 1),
        },
    )


@router.get("/results/files/{experiment_id}", response_model=List[FileInfo])
async def list_experiment_files(
    experiment_id: str,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
) -> List[FileInfo]:
    """
    List all files for an experiment.
    
    Returns information about all files generated
    by the specified experiment.
    """
    try:
        files = await file_service.list_experiment_files(experiment_id)
        if files is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )
        return files
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list experiment files: {str(e)}"
        )


@router.get("/results/video/{experiment_id}", response_model=VideoArtifactInfo)
async def get_experiment_video(
    experiment_id: str,
    file_service: FileService = Depends(get_file_service),
    experiment_service: ExperimentService = Depends(get_experiment_service),
    current_user: dict = Depends(get_current_user_optional)
) -> VideoArtifactInfo:
    """
    Get browser-playable simulation video metadata for an experiment.

    Missing videos are a normal artifact state and return available=false with
    HTTP 200 so polling UIs do not raise global API errors.
    """
    try:
        experiment = await experiment_service.get_experiment(experiment_id)
        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )

        return await file_service.get_experiment_video(experiment_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to inspect experiment video: {str(e)}"
        )


@router.get("/results/video/{experiment_id}/artifacts", response_model=List[VideoArtifactInfo])
async def list_experiment_video_artifacts(
    experiment_id: str,
    file_service: FileService = Depends(get_file_service),
    experiment_service: ExperimentService = Depends(get_experiment_service),
    current_user: dict = Depends(get_current_user_optional)
) -> List[VideoArtifactInfo]:
    """List browser-playable simulation videos for each available iteration/run."""
    try:
        experiment = await experiment_service.get_experiment(experiment_id)
        if not experiment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )
        return await file_service.list_experiment_video_artifacts(experiment_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list experiment video artifacts: {str(e)}"
        )


@router.get("/results/video/{experiment_id}/stream")
async def stream_experiment_video(
    experiment_id: str,
    request: Request,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """Stream a browser-playable experiment video with explicit Range support."""
    try:
        file_path = await file_service.get_experiment_video_file(experiment_id)
        if not file_path or not file_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Simulation video not found for experiment {experiment_id}"
            )

        return _stream_video_path(file_path, request)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to stream experiment video: {str(e)}"
        )


@router.get("/results/video/{experiment_id}/artifacts/{artifact_id}/stream")
async def stream_experiment_video_artifact(
    experiment_id: str,
    artifact_id: str,
    request: Request,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """Stream a selected per-run video artifact with explicit Range support."""
    try:
        file_path = await file_service.get_experiment_video_artifact_file(experiment_id, artifact_id)
        if not file_path or not file_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Simulation video artifact {artifact_id} not found for experiment {experiment_id}"
            )

        return _stream_video_path(file_path, request)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to stream experiment video artifact: {str(e)}"
        )


@router.get("/results/download/{experiment_id}/{filename}")
async def download_file(
    experiment_id: str,
    filename: str,
    request: Request,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Download a specific experiment file.
    
    Downloads the requested file if it exists and belongs
    to the specified experiment.
    """
    try:
        file_path = await file_service.get_file_path(experiment_id, filename)
        
        if not file_path or not file_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"File {filename} not found for experiment {experiment_id}"
            )
        
        media_type = _video_media_type(file_path) if file_path.suffix.lower() in {".mp4", ".webm"} else "application/octet-stream"
        if media_type.startswith("video/"):
            file_size = file_path.stat().st_size
            range_header = request.headers.get("range")
            base_headers = {
                "Accept-Ranges": "bytes",
                "Content-Type": media_type,
                "Content-Disposition": f'inline; filename="{filename}"',
            }

            if not range_header:
                return StreamingResponse(
                    _iter_file_range(file_path, 0, file_size - 1),
                    status_code=status.HTTP_200_OK,
                    media_type=media_type,
                    headers={
                        **base_headers,
                        "Content-Length": str(file_size),
                    },
                )

            parsed_range = _parse_range_header(range_header, file_size)
            if not parsed_range:
                return Response(
                    status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                    headers={
                        "Content-Range": f"bytes */{file_size}",
                        "Accept-Ranges": "bytes",
                    },
                )

            start, end = parsed_range
            return StreamingResponse(
                _iter_file_range(file_path, start, end),
                status_code=status.HTTP_206_PARTIAL_CONTENT,
                media_type=media_type,
                headers={
                    **base_headers,
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(end - start + 1),
                },
            )

        response = FileResponse(
            path=str(file_path),
            filename=filename,
            media_type=media_type,
        )
        return response
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to download file: {str(e)}"
        )


@router.get("/results/download-archive/{experiment_id}")
async def download_experiment_archive(
    experiment_id: str,
    format: str = Query("zip", regex="^(zip|tar)$"),
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Download all experiment files as an archive.
    
    Creates and downloads a ZIP or TAR archive containing
    all files from the specified experiment.
    """
    try:
        archive_stream, filename = await file_service.create_experiment_archive(
            experiment_id, format
        )
        
        if archive_stream is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found or has no files"
            )
        
        media_type = "application/zip" if format == "zip" else "application/x-tar"
        
        return StreamingResponse(
            archive_stream,
            media_type=media_type,
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create archive: {str(e)}"
        )


@router.get("/results/preview/{experiment_id}/{filename}")
async def preview_file(
    experiment_id: str,
    filename: str,
    max_lines: int = Query(100, ge=1, le=1000),
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Preview file contents.
    
    Returns a preview of text file contents with optional
    line limiting for large files.
    """
    try:
        preview_data = await file_service.preview_file(
            experiment_id, filename, max_lines
        )
        
        if preview_data is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"File {filename} not found for experiment {experiment_id}"
            )
        
        return preview_data
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to preview file: {str(e)}"
        )


@router.get("/results/analysis/{experiment_id}")
async def get_experiment_analysis(
    experiment_id: str,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Get experiment data analysis.
    
    Returns statistical analysis and summaries of
    experiment results and performance data.
    """
    try:
        analysis = await file_service.analyze_experiment_data(experiment_id)
        
        if analysis is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found or has no data"
            )
        
        return analysis
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to analyze experiment data: {str(e)}"
        )


@router.delete("/results/{experiment_id}")
async def delete_experiment_files(
    experiment_id: str,
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Delete all files for an experiment.
    
    Permanently removes all files associated with
    the specified experiment. Cannot be undone.
    """
    try:
        success = await file_service.delete_experiment_files(experiment_id)
        
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Experiment {experiment_id} not found"
            )
        
        return {"message": f"All files for experiment {experiment_id} deleted successfully"}
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete experiment files: {str(e)}"
        )


@router.post("/results/cleanup")
async def cleanup_old_files(
    days_old: int = Query(30, ge=1, le=365),
    dry_run: bool = Query(False),
    file_service: FileService = Depends(get_file_service),
    current_user: dict = Depends(get_current_user_optional)
):
    """
    Cleanup old experiment files.
    
    Removes experiment files older than the specified number of days.
    Use dry_run=true to see what would be deleted without actually deleting.
    """
    try:
        result = await file_service.cleanup_old_files(days_old, dry_run)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to cleanup old files: {str(e)}"
        )
