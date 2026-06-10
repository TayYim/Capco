#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LEADERBOARD_DIR="${ROOT_DIR}/dependencies/leaderboard"
APOLLO_PATCH="${ROOT_DIR}/patches/leaderboard/apollo_agent_capco.patch"
VIDEO_CAPTURE_PATCH="${ROOT_DIR}/patches/leaderboard/video_capture_sensor_interface.patch"
LEADERBOARD_AGENT="${LEADERBOARD_DIR}/leaderboard/autoagents/apollo_agent.py"
LEADERBOARD_SENSOR_INTERFACE="${LEADERBOARD_DIR}/leaderboard/envs/sensor_interface.py"

if [[ ! -d "${LEADERBOARD_DIR}/.git" ]]; then
  echo "Missing dependency checkout: ${LEADERBOARD_DIR}" >&2
  echo "Install dependencies/leaderboard before applying runtime patches." >&2
  exit 1
fi

ensure_patch() {
  local patch_path="$1"

  if git -C "${LEADERBOARD_DIR}" apply --check "${patch_path}"; then
    git -C "${LEADERBOARD_DIR}" apply "${patch_path}"
    echo "Applied ${patch_path}"
    return 0
  fi

  if git -C "${LEADERBOARD_DIR}" apply --reverse --check "${patch_path}"; then
    echo "Patch already applied: ${patch_path}"
    return 0
  fi

  echo "Patch cannot be applied cleanly: ${patch_path}" >&2
  echo "Check the dependencies/leaderboard revision and local modifications." >&2
  exit 1
}

if grep -q "DEFAULT_APOLLO_DESTINATION_EXTENSION_METERS = 5.0" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_AGENT_LOG" "${LEADERBOARD_AGENT}" \
  && grep -q "apollo_dest_lc = carla.Location" "${LEADERBOARD_AGENT}"; then
  echo "Patch already applied: ${APOLLO_PATCH}"
else
  ensure_patch "${APOLLO_PATCH}"
fi

if grep -q "CAPCO_VIDEO_FRAME_DIR" "${LEADERBOARD_SENSOR_INTERFACE}" \
  && grep -q "_capture_video_frame" "${LEADERBOARD_SENSOR_INTERFACE}" \
  && grep -A1 "self._data_provider.update_sensor(tag, array, image.frame)" "${LEADERBOARD_SENSOR_INTERFACE}" \
    | grep -q "self._capture_video_frame(image, tag)"; then
  echo "Patch already applied: ${VIDEO_CAPTURE_PATCH}"
else
  ensure_patch "${VIDEO_CAPTURE_PATCH}"
fi
