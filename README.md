# CapCo: Automating Carla-Apollo Co-Simulation and Scenario Fuzzing

**CapCo** is an open-source framework that automates the closed-loop co-simulation between the **Carla simulator** and the **Apollo autonomous driving system**. It streamlines scenario-based testing and enables systematic evaluation of ADS safety across multiple versions of Apollo.

The tool has served as the core experimental platform in our [FSE 2025 research](https://dl.acm.org/doi/10.1145/3715722) , enabling systematic evaluation of ADS safety under varying risk levels.

> 🔧 Designed for ADS developers and researchers, CapCo simplifies the setup, execution, and analysis of co-simulation tests, with support for fuzzing strategies and batch evaluation.

---

> ⚠️ **Note on Hosting**  
> Due to the substantial hardware requirements of both Carla and Apollo—particularly the need for high-end GPUs—hosting this tool online in a persistent and interactive fashion is unfortunately not feasible for us at this time. We sincerely appreciate your understanding, and kindly invite you to refer to our demo video for a comprehensive walkthrough: [https://youtu.be/CUPHQfnTVss](https://youtu.be/CUPHQfnTVss)

## 🔍 Key Features

- 🔄 **Closed-Loop Carla-Apollo Co-Simulation**  
  Automates simulation lifecycle: scenario launch, Apollo runtime configuration, and synchronized execution.

- 🧠 **Fuzzing-Driven Testing**  
  Includes multiple scenario search strategies (e.g., PSO, GA).

- 🧰 **Modular Architecture**  
  Supports extension for new scenario formats, ADS models, metrics, and search strategies.

- 🖥️ **Lightweight Interactive UI**  
  Optional frontend to configure runs and visualize scenario/test results.

---

## 🧱 System Overview

```
+--------------------------+
|    Web Interface (UI)   |  <-- Configure scenario & Apollo, monitor results
+--------------------------+
            |
            v
+--------------------------+
|   Backend Controller    |  <-- Manages lifecycle, search, data collection
+--------------------------+
            |
            v
+--------------------------+
| Carla + Apollo Runtime  |  <-- Co-simulation engine
+--------------------------+
            |
            v
+--------------------------+
|      Metric Logger      |  <-- Collision stats, TTC, trajectory, logs
+--------------------------+
            |
            v
+--------------------------+
|     Report Generator    |  <-- CSV + chart export, scoring
+--------------------------+
```

---

## 🚀 Getting Started

For detailed setup instructions, please see the [Installation Guide](./docs/INSTALLATION.md).

The current branch has a verified quickstart in the installation guide covering
Python/frontend setup, tests, the BA simulation smoke, local UI startup, and
Tailscale access through this machine's IP. Use the BA workflow as the main
end-to-end smoke. Apollo is currently bounded to the documented short-route
smoke; medium/default Apollo routes still need a dedicated CARLA/Apollo
lifecycle debug pass. After cloning external dependencies, run
`./scripts/apply_runtime_patches.sh` before attempting BA or Apollo simulation
smokes, or before relying on generated simulation video artifacts in the web UI.


---

## 🧪 Usage Workflow

1. **Select Scenario & Agent**
2. **Choose Search Strategy** (e.g., PSO, GA)
3. **Configure Test Loop**: Set number of runs, mutation budget
4. **Launch Co-Simulation**: Each scenario is tested with Apollo
5. **Record Results**: Collisions, TTC, distance, score
6. **Generate Report**: CSV logs + charts

---

## 📁 Directory Structure
```
Capco/
├── src/                      # Main source code
│   ├── frontend/             # React web UI (localhost:3000)
│   ├── backend/              # FastAPI server (localhost:8089)
│   ├── simulation/           # CARLA simulation runner & scripts
│   └── utils/                # Shared utilities
├── dependencies/             # External dependencies
│   ├── leaderboard/          # CARLA Leaderboard scenarios
│   └── scenario_runner/      # CARLA Scenario Runner
├── config/                   # Configuration files
│   ├── parameter_ranges.yaml # Fuzzing parameter definitions
│   └── apollo_config.yaml    # Apollo agent configuration
├── docs/                     # Documentation
├── output/                   # Experiment results & logs
├── experiments.db            # SQLite database
├── env_config.json           # Environment configuration
├── requirements.txt          # Python dependencies
└── README.md
```

<!-- ---

## 🎥 Demo and Materials

- Screencast: [TBD link](#)
- Sample Report: [report_example.pdf](./reports/report_example.pdf)
- Paper: See [ASE 2025 Tool Demo Submission](#) -->



---
