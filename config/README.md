# Configuration Files

This directory contains configuration files for the CARLA scenario fuzzing framework.

## Apollo Agent Configuration

### File: `apollo_config.yaml`

Simple configuration for Apollo container name and user name.

### Configuration

```yaml
# Apollo Docker container name
container_name: "apollo_dev_capco_9_0"

# User name for Docker exec commands.
# Apollo runtime modules write under /apollo/data and Dreamview state, so the
# current verified local setup uses root inside the container.
user_name: "root"
```

### Quick Setup

1. **Current local setup**: Works with the CapCo-owned Apollo 9 container named `apollo_dev_capco_9_0`
2. **Different container**: Change `container_name` to your Apollo container name
3. **Auto-detect user**: Set `user_name: null` to auto-detect current user
4. **Specific user**: Set `user_name: "your_username"` for a specific user

### Usage

```bash
# Test configuration
python -c "from src.utils.apollo_config_loader import get_apollo_container_name, get_apollo_user_name; print(f'Container: {get_apollo_container_name()}, User: {get_apollo_user_name()}')"

# Apply the tracked Leaderboard Apollo-agent patch after cloning dependencies.
./scripts/apply_runtime_patches.sh

# Run the bounded Apollo short-route smoke. This path starts CARLA and invokes
# Leaderboard through the patched Apollo agent.
CAPCO_APOLLO_AGENT_LOG="$PWD/output/apollo_short_smoke.log" \
  timeout 1000 env -u PYTHONPATH conda run --no-capture-output -n capco \
  python src/simulation/sim_runner.py 1 \
  --method random --iterations 1 \
  --route-file capco_route1_short_no_scenarios \
  --timeout 700 --headless --agent apollo
```

The medium/default Apollo routes are not currently certified as working on this
branch; use the BA workflow for the main project smoke unless you are debugging
Apollo planning or CARLA lifecycle behavior.

## Parameter Ranges Configuration

### File: `parameter_ranges.yaml`

This file defines the parameter ranges used for scenario fuzzing. It provides a hierarchical system for managing parameter ranges across different scenarios and parameter types.

### Quick Start

1. **Use existing configuration**: The default configuration should work for most scenarios automatically.

2. **Add new parameter types**: If you have new parameters that follow standard naming conventions, add them to the appropriate category in `parameter_types`:

```yaml
parameter_types:
  velocity:
    my_new_velocity_param: [5.0, 20.0]
  position:
    my_new_position_param: [10.0, 50.0]
```

3. **Add scenario-specific overrides**: For fine-tuning specific scenarios, add entries to `scenario_overrides`:

```yaml
scenario_overrides:
  MyNewScenario:
    absolute_v: [8.0, 15.0]  # More conservative range
    relative_p: [15.0, 40.0] # Specific position range
```

4. **Test your configuration**: Run the fuzzer to see if your parameters are detected correctly:

```bash
python src/simulation/sim_runner.py YOUR_ROUTE_ID --method random --iterations 5
```

### Documentation

For detailed instructions on setting up parameter ranges for new scenarios, see:
- `docs/PARAMETER_RANGES_GUIDE.md` - Complete guide with examples and best practices

### Key Features

- **Automatic parameter detection** from XML files
- **Hierarchical range resolution** (user overrides → scenario overrides → type defaults → intelligent defaults → fallback)
- **Semantic parameter categorization** (velocity, position, timing)
- **Scenario-specific customization** for fine-tuning
- **Intelligent defaults** based on current XML values
- **Built-in validation** and error handling

### File Structure

```
parameter_ranges.yaml
├── parameter_types/          # Global defaults by parameter category
│   ├── velocity/            # Speed and velocity parameters
│   ├── position/            # Distance and position parameters
│   └── timing/              # Time-related parameters
├── scenario_overrides/      # Scenario-specific range overrides
└── fallback/               # Fallback configuration for unknown parameters
```

### Support

- Check the fuzzer logs for configuration loading and parameter resolution information
- For Apollo issues: verify Docker is running and container exists
- For parameter issues: refer to the detailed parameter ranges guide
