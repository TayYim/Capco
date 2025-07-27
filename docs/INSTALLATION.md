# Installation Guide

This guide will help you set up the CapCo framework for Carla-Apollo co-simulation.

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

Update the project root path in `env_config.json`.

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
4. Update the CARLA_ROOT in `env_config.json`.

### 2.2 Scenario Framework

Clone the required repositories with specific branches:
```bash
cd dependencies

# Scenario Runner for scenario execution
git clone https://github.com/TayYim/scenario_runner.git -b capco

# Leaderboard for evaluation framework
git clone https://github.com/TayYim/leaderboard.git -b capco
```

Install dependencies:
```bash
# Create and activate environment for leaderboard
conda create -n lb python=3.7 -y
conda activate lb

# Install requirements in both repositories
cd scenario_runner && pip install -r requirements.txt
cd ../leaderboard && pip install -r requirements.txt
```

Finally, Update the SCENARIO_RUNNER_ROOT, LEADERBOARD_ROOT, LB_PYTHON_PATH in `env_config.json`.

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
npm run dev
```

This will start the Vite development server. The frontend will be available at `http://localhost:3000` by default.

For production deployment, build the frontend:

```bash
npm run build
```

This will create optimized production files in the `dist` directory.

## 4. Apollo Setup

You can choose from three supported Apollo versions. All versions work with Carla 0.9.15.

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

# Compile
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
  container_name: "apollo_dev_9_0"  # or apollo_dev_8_ or apollo_dev_7_ based on version
```
