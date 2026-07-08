import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { VideoCameraIcon, ExclamationTriangleIcon, InformationCircleIcon } from '@heroicons/react/24/outline'
import { apiClient } from '../../services/api'
import { getApiBaseUrl } from '../../services/endpoints'
import type { ExperimentStatus, ExperimentVideo, FileInfo } from '../../types'

interface ExperimentVideoPanelProps {
  experimentId: string
  experimentStatus: ExperimentStatus
}

const DOWNLOADABLE_FALLBACK_VIDEO_FILENAMES = new Set([
  'simulation.mp4',
  'experiment.mp4',
  'clip.mp4',
  'simulation.webm',
  'experiment.webm',
  'clip.webm',
])

function resolveStreamUrl(streamUrl?: string | null): string | null {
  if (!streamUrl) {
    return null
  }

  const apiBaseUrl = getApiBaseUrl(import.meta.env.VITE_API_BASE_URL)

  if (/^https?:\/\//.test(streamUrl)) {
    const parsedUrl = new URL(streamUrl)
    if (parsedUrl.port === '8089' && parsedUrl.pathname.startsWith('/api/results/video/')) {
      return `${apiBaseUrl}${parsedUrl.pathname}${parsedUrl.search}${parsedUrl.hash}`
    }
    return streamUrl
  }

  return `${apiBaseUrl}${streamUrl.startsWith('/') ? streamUrl : `/${streamUrl}`}`
}

function isNotFoundError(error: unknown): boolean {
  return typeof error === 'object' && error !== null && (error as any).response?.status === 404
}

function isPlayableVideoFile(file: FileInfo): boolean {
  const name = file.name.toLowerCase()
  return name.endsWith('.mp4') || name.endsWith('.webm')
}

function isDownloadableFallbackVideoFile(file: FileInfo): boolean {
  return isPlayableVideoFile(file) && DOWNLOADABLE_FALLBACK_VIDEO_FILENAMES.has(file.name.toLowerCase())
}

function waitingVideoInfo(experimentStatus: ExperimentStatus): ExperimentVideo {
  const isRunning = experimentStatus === 'running'
  return {
    available: false,
    status: isRunning ? 'running' : 'missing',
    filename: null,
    size: null,
    modified: null,
    mime_type: null,
    stream_url: null,
    message: isRunning
      ? 'Waiting for the experiment to produce a simulation video.'
      : 'No browser-playable simulation video artifact is available for this experiment.',
  }
}

async function getExperimentVideoWithFallback(
  experimentId: string,
  experimentStatus: ExperimentStatus,
): Promise<ExperimentVideo[]> {
  try {
    const artifacts = await apiClient.getExperimentVideoArtifacts(experimentId, { suppressToast: true })
    if (artifacts.length > 0) {
      const hasPerRun = artifacts.some((artifact) => artifact.run_number !== null && artifact.run_number !== undefined)
      return hasPerRun
        ? artifacts.filter((artifact) => artifact.run_number !== null && artifact.run_number !== undefined)
        : artifacts
    }
  } catch (error) {
    if (!isNotFoundError(error)) {
      throw error
    }
  }

  let legacyVideo: ExperimentVideo | null = null
  try {
    legacyVideo = await apiClient.getExperimentVideo(experimentId, { suppressToast: true })
    if (legacyVideo.available) {
      return [legacyVideo]
    }
  } catch (error) {
    if (!isNotFoundError(error)) {
      throw error
    }
  }

  try {
    const files = await apiClient.listExperimentFiles(experimentId, { suppressToast: true })
    const videoFiles = files.filter(isDownloadableFallbackVideoFile)
    if (videoFiles.length > 0) {
      return videoFiles.map((videoFile) => ({
        available: true,
        status: 'ready',
        artifact_id: videoFile.name,
        label: videoFile.name,
        iteration: null,
        run_number: null,
        filename: videoFile.name,
        size: videoFile.size,
        modified: videoFile.modified,
        mime_type: videoFile.type,
        stream_url: `/api/results/download/${experimentId}/${encodeURIComponent(videoFile.name)}`,
        message: null,
      }))
    }
  } catch (filesError) {
    if (legacyVideo) {
      return [legacyVideo]
    }
    if (!isNotFoundError(filesError)) {
      throw filesError
    }
  }

  return [legacyVideo || waitingVideoInfo(experimentStatus)]
}

export function ExperimentVideoPanel({ experimentId, experimentStatus }: ExperimentVideoPanelProps) {
  const [selectedArtifactId, setSelectedArtifactId] = useState<string | null>(null)
  const { data, isLoading, isError } = useQuery({
    queryKey: ['experiment-video-artifacts', experimentId, experimentStatus],
    queryFn: () => getExperimentVideoWithFallback(experimentId, experimentStatus),
    enabled: Boolean(experimentId),
    refetchInterval: (query) => {
      const videos = query.state.data || []
      if (experimentStatus === 'running' || videos.some((video) => video.status === 'running' || video.status === 'processing')) {
        return 5000
      }
      return false
    },
    refetchOnMount: true,
    retry: false,
  })

  const artifacts = data || []
  const selectedArtifact = useMemo(() => {
    if (artifacts.length === 0) {
      return undefined
    }
    return artifacts.find((artifact) => artifact.artifact_id === selectedArtifactId) || artifacts[0]
  }, [artifacts, selectedArtifactId])

  useEffect(() => {
    if (!selectedArtifact && artifacts.length > 0) {
      setSelectedArtifactId(artifacts[0].artifact_id || artifacts[0].filename || null)
      return
    }
    if (selectedArtifact && selectedArtifactId !== (selectedArtifact.artifact_id || selectedArtifact.filename || null)) {
      setSelectedArtifactId(selectedArtifact.artifact_id || selectedArtifact.filename || null)
    }
  }, [artifacts, selectedArtifact, selectedArtifactId])

  const streamUrl = useMemo(() => resolveStreamUrl(selectedArtifact?.stream_url), [selectedArtifact?.stream_url])
  const message = selectedArtifact?.message || (
    experimentStatus === 'running'
      ? 'Simulation video will appear when a compressed artifact is available.'
      : 'No browser-playable simulation video artifact is available for this experiment.'
  )

  const artifactLabel = (artifact: ExperimentVideo) =>
    artifact.label ||
    (artifact.iteration ? `Iteration ${artifact.iteration}` : undefined) ||
    (artifact.run_number ? `Run ${artifact.run_number}` : undefined) ||
    artifact.filename ||
    'Simulation video'

  return (
    <div className="bg-white dark:bg-gray-800 shadow-lg rounded-xl p-6">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-center space-x-3">
          <div className="p-2 bg-slate-100 dark:bg-slate-700 rounded-lg">
            <VideoCameraIcon className="h-5 w-5 text-slate-600 dark:text-slate-300" />
          </div>
          <h3 className="text-lg font-semibold text-gray-900 dark:text-white">
            Simulation Video
          </h3>
        </div>
        {artifacts.length > 1 && (
          <select
            value={selectedArtifact?.artifact_id || selectedArtifact?.filename || ''}
            onChange={(event) => setSelectedArtifactId(event.target.value)}
            className="max-w-[12rem] rounded-md border-gray-300 text-sm dark:border-gray-600 dark:bg-gray-700 dark:text-white"
            aria-label="Select simulation video"
          >
            {artifacts.map((artifact) => (
              <option key={artifact.artifact_id || artifact.filename || artifact.stream_url || artifactLabel(artifact)} value={artifact.artifact_id || artifact.filename || ''}>
                {artifactLabel(artifact)}
              </option>
            ))}
          </select>
        )}
      </div>

      {isLoading && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center space-x-2 text-sm text-gray-500 dark:text-gray-400"
        >
          <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-indigo-600"></div>
          <span>Checking for simulation video...</span>
        </div>
      )}

      {isError && (
        <div
          role="alert"
          className="flex items-start space-x-2 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-800 dark:bg-red-900/20 dark:text-red-300"
        >
          <ExclamationTriangleIcon className="h-5 w-5 flex-shrink-0" />
          <span>Unable to load simulation video metadata.</span>
        </div>
      )}

      {!isLoading && !isError && selectedArtifact?.available && streamUrl && (
        <div className="space-y-3">
          <video
            aria-label="Simulation video"
            src={streamUrl}
            controls
            preload="metadata"
            className="w-full rounded-lg border border-gray-200 bg-black dark:border-gray-700"
          />
          <div className="flex items-center justify-between gap-3 text-xs text-gray-500 dark:text-gray-400">
            <span>{artifactLabel(selectedArtifact)}</span>
            <span>{selectedArtifact.filename}</span>
          </div>
        </div>
      )}

      {!isLoading && !isError && (!selectedArtifact?.available || !streamUrl) && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-start space-x-2 rounded-md border border-gray-200 bg-gray-50 p-3 text-sm text-gray-600 dark:border-gray-700 dark:bg-gray-700/40 dark:text-gray-300"
        >
          <InformationCircleIcon className="h-5 w-5 flex-shrink-0 text-gray-400" />
          <span>{message}</span>
        </div>
      )}
    </div>
  )
}
