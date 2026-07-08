# Run the leaderboard with the ba agent

script_dir=$(dirname "$(realpath "$0")")
config_file="$script_dir/../../env_config.json"

while IFS="=" read -r key value
do
    export $key="$value"
done < <(CONFIG_FILE="$config_file" python3 <<'PY'
import json
import os

config_file = os.path.realpath(os.environ["CONFIG_FILE"])
config_root = os.path.dirname(config_file)
with open(config_file, encoding="utf-8") as f:
    config = json.load(f)

path_keys = {"CARLA_ROOT", "SCENARIO_RUNNER_ROOT", "LEADERBOARD_ROOT", "PROJECT_ROOT"}
for key, value in config.get("env", {}).items():
    if os.environ.get(key):
        continue

    value = str(value)
    if key in path_keys and not os.path.isabs(os.path.expanduser(value)):
        value = os.path.realpath(os.path.join(config_root, value))
    print(f"{key}={value}")
PY
)

export PYTHONPATH=${PROJECT_ROOT}:${PYTHONPATH}
CARLA_EGG=$(find "${CARLA_ROOT}/PythonAPI/carla/dist" -maxdepth 1 -name 'carla-*.egg' 2>/dev/null | sort | tail -n 1)
if [ -z "$CARLA_EGG" ]; then
    echo "Unable to find CARLA Python egg under ${CARLA_ROOT}/PythonAPI/carla/dist" >&2
    exit 1
fi
export PYTHONPATH="${CARLA_ROOT}/PythonAPI/carla/":"${CARLA_EGG}":${PYTHONPATH}
export PYTHONPATH="${SCENARIO_RUNNER_ROOT}":"${LEADERBOARD_ROOT}":${PYTHONPATH}

# Process route id passed as argument
if [ -z "$1" ]
then
    export ROUTES_SUBSET=1
else
    export ROUTES_SUBSET=$1
fi

# Process route name passed as second argument
if [ -z "$2" ]
then
    export ROUTE_FILE="default"
else
    export ROUTE_FILE=$2
fi

export ROUTES=${LEADERBOARD_ROOT}/data/${ROUTE_FILE}.xml
export REPETITIONS=1
export DEBUG_CHALLENGE=0
export TEAM_AGENT=${LEADERBOARD_ROOT}/leaderboard/autoagents/ba_agent.py
export CHECKPOINT_ENDPOINT=${LEADERBOARD_ROOT}/results.json
export CHALLENGE_TRACK_CODENAME=SENSORS

${LB_PYTHON_PATH} ${LEADERBOARD_ROOT}/leaderboard/leaderboard_evaluator.py \
--routes=${ROUTES} \
--routes-subset=${ROUTES_SUBSET} \
--repetitions=${REPETITIONS} \
--track=${CHALLENGE_TRACK_CODENAME} \
--checkpoint=${CHECKPOINT_ENDPOINT} \
--debug-checkpoint=${DEBUG_CHECKPOINT_ENDPOINT} \
--agent=${TEAM_AGENT} \
--agent-config=${TEAM_CONFIG} \
--debug=${DEBUG_CHALLENGE} \
--record=${RECORD_PATH} \
--resume=${RESUME}
