#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LEADERBOARD_DIR="${ROOT_DIR}/dependencies/leaderboard"
LEADERBOARD_PATCH="${ROOT_DIR}/patches/leaderboard/apollo_agent_capco.patch"
LEADERBOARD_AGENT="${LEADERBOARD_DIR}/leaderboard/autoagents/apollo_agent.py"

if [[ ! -d "${LEADERBOARD_DIR}/.git" ]]; then
  echo "Missing dependency checkout: ${LEADERBOARD_DIR}" >&2
  echo "Install dependencies/leaderboard before applying runtime patches." >&2
  exit 1
fi

if grep -q "DEFAULT_APOLLO_DESTINATION_EXTENSION_METERS = 5.0" "${LEADERBOARD_AGENT}" \
  && grep -q "CAPCO_APOLLO_AGENT_LOG" "${LEADERBOARD_AGENT}" \
  && grep -q "apollo_dest_lc = carla.Location" "${LEADERBOARD_AGENT}"; then
  echo "Patch already applied: ${LEADERBOARD_PATCH}"
  exit 0
fi

if git -C "${LEADERBOARD_DIR}" apply --check "${LEADERBOARD_PATCH}"; then
  git -C "${LEADERBOARD_DIR}" apply "${LEADERBOARD_PATCH}"
  echo "Applied ${LEADERBOARD_PATCH}"
  exit 0
fi

if git -C "${LEADERBOARD_DIR}" apply --reverse --check "${LEADERBOARD_PATCH}"; then
  echo "Patch already applied: ${LEADERBOARD_PATCH}"
  exit 0
fi

echo "Patch cannot be applied cleanly: ${LEADERBOARD_PATCH}" >&2
echo "Check the dependencies/leaderboard revision and local modifications." >&2
exit 1
