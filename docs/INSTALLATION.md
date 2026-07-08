# Installation Guide

This guide will help you set up the CapCo framework for Carla-Apollo co-simulation.

## Current Verified Quickstart

These commands describe the current working path on this branch.

```bash
# Python dependencies
conda activate capco
pip install -r requirements.txt
pip install -r src/backend/requirements.txt
ffmpeg -version

# Frontend dependencies and browser test runtime
cd src/frontend
npm install
npx playwright install chromium
cd ../..
```

After `dependencies/leaderboard` exists, apply the tracked runtime patches before
simulation smokes or web video capture. The script is idempotent and covers the
CapCo Apollo agent patch plus the video frame capture hook used to generate
per-experiment clips.

`ffmpeg` must be available on `PATH` for the runner to compress captured frames
into `simulation.mp4`; without it, simulations still complete but no browser
video artifact is produced.

```bash
./scripts/apply_runtime_patches.sh
```

Run the focused verification suite:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 conda run -n capco pytest tests -q
npm --prefix src/frontend run type-check
npm --prefix src/frontend test -- --run
npm --prefix src/frontend run build
npm --prefix src/frontend run test:e2e
```

The default Playwright suite keeps the hardware-dependent Apollo/CARLA smoke
skipped. After the backend and frontend are running and the external Apollo
runtime is ready, run the live Apollo webpage smoke explicitly:

```bash
CAPCO_RUN_LIVE_APOLLO_E2E=1 \
E2E_BASE_URL="http://${CAPCO_TS_IP:-127.0.0.1}:3000" \
npm --prefix src/frontend run test:e2e -- e2e/apollo-live-smoke.spec.ts --project=chromium
```

Run the verified BA simulation smoke:

```bash
timeout 900 env -u PYTHONPATH conda run -n capco \
  python src/simulation/sim_runner.py 1 \
  --method random --iterations 1 --route-file default \
  --timeout 300 --headless --agent ba
```

Start the web UI for local browser access.

Terminal 1, backend:

```bash
conda run -n capco python -m uvicorn main:app \
  --app-dir src/backend --host 127.0.0.1 --port 8089
```

Terminal 2, frontend:

```bash
npm --prefix src/frontend run build
npm --prefix src/frontend run preview -- --host 127.0.0.1 --port 3000
```

Start the web UI for this machine's Tailscale IP. Replace the IP if `tailscale0`
changes.

Terminal 1, backend:

```bash
export CAPCO_TS_IP=100.107.200.30

FUZZING_ALLOWED_ORIGINS="[\"http://localhost:3000\",\"http://127.0.0.1:3000\",\"http://${CAPCO_TS_IP}:3000\"]" \
  conda run -n capco python -m uvicorn main:app \
  --app-dir src/backend --host 0.0.0.0 --port 8089
```

Terminal 2, frontend:

```bash
export CAPCO_TS_IP=100.107.200.30
npm --prefix src/frontend run build
npm --prefix src/frontend run preview -- --host 0.0.0.0 --port 3000
```

Use `npm --prefix src/frontend run dev -- --host 0.0.0.0 --port 3000` when
actively developing frontend code. For smoke checks, `preview` avoids local file
watcher limits and serves the tested production bundle.

Verify Tailscale reachability:

```bash
curl -fsS "http://${CAPCO_TS_IP}:8089/health"
curl -fsSI "http://${CAPCO_TS_IP}:3000"
curl -i -X OPTIONS "http://${CAPCO_TS_IP}:8089/health" \
  -H "Origin: http://${CAPCO_TS_IP}:3000" \
  -H "Access-Control-Request-Method: GET"
```

Apollo status on this branch: the short route
`capco_route1_short_no_scenarios` is the bounded Apollo smoke target and has
been verified through both `sim_runner.py --agent apollo` and the web
create/start workflow. Medium and default Apollo routes still need a dedicated
simulator/planning lifecycle debug pass and should not be documented as
generally working. The Apollo short route also requires applying
the tracked runtime patches with `./scripts/apply_runtime_patches.sh` after
cloning `dependencies/leaderboard`.

## Prerequisites

- Ubuntu 20.04/22.04
- NVIDIA GPU with CUDA drivers installed
- Docker and nvidia-docker2
- Python 3.7+ (for simulation framework)
- Python 3.12 (for CapCo core)

## 1. Core Setup

### 1.1 Clone Repository
```bash
# Clone the repo
git clone https://github.com/TayYim/CapCo.git
cd CapCo
```

The checked-in `env_config.json` uses project-relative paths for the default
dependency layout. Edit it only if your CARLA, ScenarioRunner, Leaderboard, or
project paths live somewhere else.

### 1.2 Python Environment
```bash
# Create and activate environment for CapCo
conda create -n capco python=3.12
conda activate capco
```

## 2. Simulation Framework Setup

### 2.1 Carla Installation

Install Carla 0.9.15:
1. Download from https://github.com/carla-simulator/carla/releases
2. Follow the official guide: https://carla.readthedocs.io/en/latest/start_introduction/
3. Verify that Carla runs with NVIDIA GPU (CPU mode is not supported)
4. Update `CARLA_ROOT` in `env_config.json` only if CARLA is not installed at
   `dependencies/CARLA_0.9.15`.

### 2.2 Scenario Framework

Clone the required repositories with specific branches:
```bash
cd dependencies

# Scenario Runner for scenario execution
git clone https://github.com/TayYim/scenario_runner.git -b capco

# Leaderboard for evaluation framework
git clone https://github.com/TayYim/leaderboard.git -b capco
```

Apply the tracked CapCo runtime patches to external checkouts:

```bash
cd ..
./scripts/apply_runtime_patches.sh
```

Install dependencies:
```bash
# Create and activate environment for leaderboard
conda create -n lb python=3.7 -y
conda activate lb

# Install requirements in both repositories
cd dependencies
cd scenario_runner && pip install -r requirements.txt
cd ../leaderboard && pip install -r requirements.txt
```

Finally, update `SCENARIO_RUNNER_ROOT`, `LEADERBOARD_ROOT`, or `LB_PYTHON_PATH`
in `env_config.json` only if they differ from the checked-in relative defaults.

## 3. GUI Components

### 3.1 Backend Setup

```bash
# Activate CapCo environment
conda activate capco

# Install backend dependencies
cd src/backend
pip install -r requirements.txt

# Start the server
python main.py
```

The backend will start at `http://localhost:8089` by default. Verify it's running:
- Opening `http://localhost:8089` - should show welcome message
- Check `http://localhost:8089/health` for health status
- API documentation available at `http://localhost:8089/docs` or `http://localhost:8089/redoc`

### 3.2 Frontend Setup

First, install Node.js and npm on Ubuntu. We recommend using the NodeSource repository for the latest stable version:

```bash
# Download and import the NodeSource GPG key
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo mkdir -p /etc/apt/keyrings
curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | sudo gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg

# Create deb repository
NODE_MAJOR=18
echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_$NODE_MAJOR.x nodistro main" | sudo tee /etc/apt/sources.list.d/nodesource.list

# Update and install
sudo apt-get update
sudo apt-get install -y nodejs

# Verify installation
node --version
npm --version
```

For more detailed instructions or alternative installation methods, visit the official Node.js documentation:
- Node.js downloads: https://nodejs.org/
- NodeSource installation guide: https://github.com/nodesource/distributions

Once Node.js and npm are installed, proceed with the frontend setup:

```bash
cd src/frontend
npm install
npm run build
npm run preview -- --host 127.0.0.1 --port 3000
```

This serves the built UI at `http://localhost:3000` by default. Use
`npm run dev -- --host 127.0.0.1 --port 3000` only while actively developing
frontend code.

For production deployment, build the frontend:

```bash
npm run build
```

This will create optimized production files in the `dist` directory.

## 4. Apollo Setup

The current verified Apollo path on this branch is the CapCo-owned Apollo 9
container in `config/apollo_config.yaml` plus the bounded short-route smoke
documented above. The notes below are legacy upstream setup notes retained for
reference; do not treat all Apollo versions or route lengths as currently
certified on this branch.

### 4.1 Apollo 9.0

```bash
# Clone Apollo
git clone https://github.com/ApolloAuto/apollo.git -b r9.0.0 apollo_9

# Install NVIDIA Docker
distribution=$(. /etc/os-release;echo $ID$VERSION_ID) \
&& curl -s -L https://nvidia.github.io/nvidia-docker/gpgkey | sudo apt-key add - \
&& curl -s -L https://nvidia.github.io/nvidia-docker/$distribution/nvidia-docker.list | sudo tee /etc/apt/sources.list.d/nvidia-docker.list \
&& sudo apt-get -y update \
&& sudo apt-get install -y nvidia-docker2

# Restart Docker
sudo systemctl restart docker

# Start Apollo container
bash docker/scripts/dev_start.sh

# Enter container
bash docker/scripts/dev_into.sh

# Compile. On the current local Apollo 9 runtime, targeted CPU/runtime builds
# were used; build_opt_gpu is a historical upstream command and may fail on
# newer GPUs/CUDA combinations.
./apollo.sh build_opt_gpu
```

Required configuration changes:
1. In `modules/planning/planning_base/gflags/planning_gflags.cc`:
   ```c
   DEFINE_int32(planning_loop_rate, 100, "Loop rate for planning node");
   ```

2. In `modules/planning/planning_component/conf/planning.conf`:
   ```
   --planning_upper_speed_limit=40.00
   --default_cruise_speed=20.00
   ```

3. In `modules/planning/planning_component/conf/traffic_rule_config.pb.txt`:
   ```
   rule {
     name: "TRAFFIC_LIGHT"
     type: "TrafficLight"
     enabled: false
   }
   ```

### 4.2 Apollo 8.0

```bash
git clone https://github.com/ApolloAuto/apollo.git -b r8.0.0 apollo_8
```

Follow the same configuration changes as Apollo 9.0. Additionally:
1. Modify `dev_start.sh` & `dev_into.sh` to avoid docker name conflicts:
   ```bash
   DEV_CONTAINER_PREFIX='apollo_dev_8_'
   ```

2. Install additional dependency:
   ```bash
   sudo apt install python3-pip -y
   ```

### 4.3 Apollo 7.0

```bash
git clone https://github.com/ApolloAuto/apollo.git -b r7.0.0 apollo_7
```

Follow the same steps as Apollo 8.0. Additionally, modify `WORKSPACE` to fix zlib version:
```python
http_archive(
    name = "zlib",
    build_file = "@com_google_protobuf//:third_party/zlib.BUILD",
    sha256 = "629380c90a77b964d896ed37163f5c3a34f6e6d897311f1df2a7016355c45eff",
    strip_prefix = "zlib-1.2.11",
    urls = ["https://github.com/madler/zlib/archive/v1.2.11.tar.gz"],
)
```

### 4.4 Carla Apollo Bridge

The Carla Apollo Bridge enables communication between Carla and Apollo. Install it inside the Apollo docker container:

```bash
# Copy bridge module to Apollo
cp -r apollo-bridge /path/to/apollo/modules/

# Enter Apollo container if not already inside
bash docker/scripts/dev_into.sh

# Install bridge
cd modules/apollo-bridge
./install.sh

# Verify installation
ls /apollo/cyber/bridge  # Should show bridge files
```

### 4.5 Apollo Configuration

After completing all installations, update the environment configuration:

Update Apollo configuration in `config/apollo_config.yaml`:
```yaml
docker:
  container_name: "apollo_dev_capco_9_0"
user_name: "root"
```
