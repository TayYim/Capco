#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LEADERBOARD_DIR="${ROOT_DIR}/dependencies/leaderboard"
APOLLO_DIR="${ROOT_DIR}/dependencies/apollo_9"
BRIDGE_SOURCE_DIR="${ROOT_DIR}/apollo-bridge"
APOLLO_BRIDGE_DIR="${APOLLO_DIR}/modules/apollo-bridge"
APOLLO_PATCH="${ROOT_DIR}/patches/leaderboard/apollo_agent_capco.patch"
VIDEO_CAPTURE_PATCH="${ROOT_DIR}/patches/leaderboard/video_capture_sensor_interface.patch"
APOLLO_PLANNING_PATCH="${ROOT_DIR}/patches/apollo/planning_config_capco.patch"
LEADERBOARD_AGENT="${LEADERBOARD_DIR}/leaderboard/autoagents/apollo_agent.py"
LEADERBOARD_SENSOR_INTERFACE="${LEADERBOARD_DIR}/leaderboard/envs/sensor_interface.py"
APOLLO_PLANNING_CONF="${APOLLO_DIR}/modules/planning/planning_component/conf/planning.conf"

if [[ ! -d "${LEADERBOARD_DIR}/.git" ]]; then
  echo "Missing dependency checkout: ${LEADERBOARD_DIR}" >&2
  echo "Install dependencies/leaderboard before applying runtime patches." >&2
  exit 1
fi

if [[ ! -d "${APOLLO_DIR}/.git" ]]; then
  echo "Missing dependency checkout: ${APOLLO_DIR}" >&2
  echo "Install dependencies/apollo_9 before applying runtime patches." >&2
  exit 1
fi

ensure_patch() {
  local target_dir="$1"
  local patch_path="$2"

  if git -C "${target_dir}" apply --check "${patch_path}"; then
    git -C "${target_dir}" apply "${patch_path}"
    echo "Applied ${patch_path}"
    return 0
  fi

  if git -C "${target_dir}" apply --reverse --check "${patch_path}"; then
    echo "Patch already applied: ${patch_path}"
    return 0
  fi

  echo "Patch cannot be applied cleanly: ${patch_path}" >&2
  echo "Check the dependencies/leaderboard revision and local modifications." >&2
  exit 1
}

if grep -q "DEFAULT_APOLLO_DESTINATION_EXTENSION_METERS = 5.0" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_AGENT_LOG" "${LEADERBOARD_AGENT}" \
  && grep -q "apollo_dest_lc = carla.Location" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_ASSUME_TRAFFIC_LIGHTS_GREEN" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_GREEN_TRAFFIC_LIGHT_IDS" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_PACE_BRIDGE_TICKS" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_STEERING_TARGET_SIGN" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_MAX_ABS_STEER" "${LEADERBOARD_AGENT}" \
  && grep -q "APOLLO_ROUTE_WAYPOINT_ENV" "${LEADERBOARD_AGENT}" \
  && grep -q "def _write_route_waypoint_file" "${LEADERBOARD_AGENT}"; then
  echo "Patch already applied: ${APOLLO_PATCH}"
else
  ensure_patch "${LEADERBOARD_DIR}" "${APOLLO_PATCH}"
fi

if grep -q "CAPCO_VIDEO_FRAME_DIR" "${LEADERBOARD_SENSOR_INTERFACE}" \
  && grep -q "_capture_video_frame" "${LEADERBOARD_SENSOR_INTERFACE}" \
  && grep -A1 "self._data_provider.update_sensor(tag, array, image.frame)" "${LEADERBOARD_SENSOR_INTERFACE}" \
    | grep -q "self._capture_video_frame(image, tag)"; then
  echo "Patch already applied: ${VIDEO_CAPTURE_PATCH}"
else
  ensure_patch "${LEADERBOARD_DIR}" "${VIDEO_CAPTURE_PATCH}"
fi

if grep -q -- "--destination_check_distance=0.5" "${APOLLO_PLANNING_CONF}" \
  && grep -q -- "--enable_print_curve=false" "${APOLLO_PLANNING_CONF}" \
  && grep -q -- "--enable_record_debug=false" "${APOLLO_PLANNING_CONF}" \
  && grep -q -- "--export_chart=false" "${APOLLO_PLANNING_CONF}"; then
  echo "Patch already applied: ${APOLLO_PLANNING_PATCH}"
else
  ensure_patch "${APOLLO_DIR}" "${APOLLO_PLANNING_PATCH}"
fi

mkdir -p "${APOLLO_BRIDGE_DIR}"
cp -a "${BRIDGE_SOURCE_DIR}/." "${APOLLO_BRIDGE_DIR}/"
echo "Synced Apollo bridge runtime tree: ${BRIDGE_SOURCE_DIR} -> ${APOLLO_BRIDGE_DIR}"
