#!/usr/bin/env python3
"""
Scenario Fuzzing Framework

A modular, extensible fuzzing framework for finding critical scenarios in CARLA
autonomous vehicle simulations. Supports multiple search algorithms including
random search, PSO, and genetic algorithms.
"""

import random
import numpy as np
import copy
import xml.etree.ElementTree as ET
import functools
import signal
import time
import threading
import argparse
import subprocess
import sys
import os
import math
import select
import socket
import termios
import tty
from pathlib import Path
from datetime import datetime
import shutil
import logging
import json
import csv
from typing import Optional, List, Tuple, Dict, Union, Any

# Import optimization libraries
try:
    from sko.PSO import PSO
    from sko.GA import GA
    SKO_AVAILABLE = True
except (ImportError, RuntimeError) as e:
    # ImportError: sko not installed
    # RuntimeError: multiprocessing context already set (happens with uvicorn --reload)
    PSO = None
    GA = None
    SKO_AVAILABLE = False
    if isinstance(e, RuntimeError) and "context has already been set" in str(e):
        # This is expected when running under uvicorn with reload
        pass

# Add src directory to Python path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.xml_utils import display_route_info, parse_route_scenarios, validate_route_exists
from utils.parameter_range_manager import ParameterRangeManager
from rewards import RewardRegistry, compile_custom_reward_formula, validate_custom_reward_formula


POPULATION_SEARCH_METHODS = {"pso", "ga", "de"}
DEFAULT_ROUTE_FILE = "default"
APOLLO_DEFAULT_ROUTE_FILE = "capco_route1_short_no_scenarios"
APOLLO_ROUTE_PROBE_RUNTIME_DEFAULTS = {
    "CAPCO_APOLLO_PERCEPTION_SWITCH": "1",
    "CAPCO_APOLLO_ENABLE_ROUTE_WAYPOINTS": "0",
    "CAPCO_APOLLO_ENABLE_LANE_FOLLOW_REISSUE": "1",
    "CAPCO_APOLLO_RESTART_ON_STALE_PLANNING": "1",
    "CAPCO_APOLLO_PACE_BRIDGE_TICKS": "1",
    "CAPCO_APOLLO_ROUTE_WAYPOINT_SPACING_METERS": "20",
    "CAPCO_APOLLO_LOW_SPEED_THROTTLE_FLOOR": "0.6",
    "CAPCO_APOLLO_LOW_SPEED_THRESHOLD_MPS": "0.6",
    "CAPCO_APOLLO_LOW_SPEED_MIN_DESTINATION_DISTANCE_M": "0",
    "CAPCO_APOLLO_MAX_ABS_STEER": "0.05",
}
APOLLO_ROUTE_PROBE_ROUTE_DEFAULTS = {
    "capco_route2_no_scenarios_probe": {
        "CAPCO_APOLLO_STEERING_TARGET_SIGN": "-1",
    },
    "capco_route3_no_scenarios_probe": {
        "CAPCO_APOLLO_STEERING_TARGET_SIGN": "1",
    },
}
APOLLO_ROUTE_PROBE_FILES = set(APOLLO_ROUTE_PROBE_ROUTE_DEFAULTS)


def resolve_default_route_file(agent: str, route_file: Optional[str]) -> str:
    if route_file:
        return route_file
    if agent == "apollo":
        return APOLLO_DEFAULT_ROUTE_FILE
    return DEFAULT_ROUTE_FILE


def _route_file_key(route_file: str) -> str:
    return Path(str(route_file)).stem


def apply_apollo_route_runtime_defaults(env: Dict[str, str], route_file: str) -> None:
    route_key = _route_file_key(route_file)
    if route_key not in APOLLO_ROUTE_PROBE_FILES:
        return

    for key, value in APOLLO_ROUTE_PROBE_RUNTIME_DEFAULTS.items():
        env.setdefault(key, value)
    for key, value in APOLLO_ROUTE_PROBE_ROUTE_DEFAULTS[route_key].items():
        env.setdefault(key, value)


def load_env_config(config_path: Optional[Union[str, Path]] = None) -> Dict[str, str]:
    """Load the project env_config.json env block."""
    if config_path is None:
        project_root = Path(__file__).resolve().parent.parent.parent
        config_path = project_root / "env_config.json"

    config_path = Path(config_path)
    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    env = config.get("env", {})
    if not isinstance(env, dict):
        raise ValueError(f"Invalid env block in {config_path}")

    path_keys = {"CARLA_ROOT", "SCENARIO_RUNNER_ROOT", "LEADERBOARD_ROOT", "PROJECT_ROOT"}
    config_root = config_path.parent
    resolved_env = {}
    for key, value in env.items():
        key = str(key)
        value = str(value)
        if key in path_keys:
            path = Path(value).expanduser()
            if not path.is_absolute():
                path = config_root / path
            value = str(path.resolve())
        resolved_env[key] = value

    return resolved_env


def resolve_carla_path(project_root: Optional[Union[str, Path]] = None) -> Path:
    """Resolve CARLA root from runtime env, env_config.json, then local default."""
    env_override = os.environ.get("FUZZING_CARLA_PATH") or os.environ.get("CARLA_ROOT")
    if env_override:
        return Path(env_override).expanduser()

    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parent.parent.parent
    env_config = root / "env_config.json"
    if env_config.exists():
        configured = load_env_config(env_config).get("CARLA_ROOT")
        if configured:
            return Path(configured).expanduser()

    return root / "dependencies" / "CARLA_0.9.15"


class ProgressLogger:
    """
    Dedicated logger for progress tracking with [Progress] prefix.
    
    Handles timing and progress logging for experiments, iterations, and scenarios.
    """
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.experiment_start_time = None
        self.current_iteration_start_time = None
        self.current_scenario_start_time = None
        
        # Progress counters
        self.total_scenarios_executed = 0
        self.current_iteration_scenarios = 0
        
    def start_experiment(self, total_iterations: int):
        """Start experiment timing and log summary."""
        self.experiment_start_time = time.perf_counter()
        self.logger.info(f"[Progress] Total iterations: {total_iterations}")
        
    def start_iteration(self, iteration_num: int):
        """Start iteration timing and log."""
        self.current_iteration_start_time = time.perf_counter()
        self.current_iteration_scenarios = 0
        self.logger.info(f"[Progress] Start iteration {iteration_num}")
        
    def end_iteration(self, iteration_num: int):
        """End iteration timing and log."""
        if self.current_iteration_start_time:
            iteration_time = time.perf_counter() - self.current_iteration_start_time
            self.logger.info(f"[Progress] Scenario executed: {self.current_iteration_scenarios}")
            self.logger.info(f"[Progress] End iteration {iteration_num}")
            self.logger.info(f"[Progress] Iteration execution time: {iteration_time:.0f}s")
            
    def start_scenario(self, scenario_num: int, iteration_num: int, total_iterations: int):
        """Start scenario timing and log."""
        self.current_scenario_start_time = time.perf_counter()
        self.current_iteration_scenarios += 1
        self.total_scenarios_executed += 1
        self.logger.info(f"[Progress] Start scenario execution {scenario_num}, iteration {iteration_num}/{total_iterations}")
        
    def end_scenario(self, scenario_num: int, iteration_num: int, total_iterations: int):
        """End scenario timing and log."""
        if self.current_scenario_start_time:
            scenario_time = time.perf_counter() - self.current_scenario_start_time
            self.logger.info(f"[Progress] End scenario execution {scenario_num}, iteration {iteration_num}/{total_iterations}")
            self.logger.info(f"[Progress] Scenario execution time: {scenario_time:.0f}s")
            
    def log_reward(self, reward: float):
        """Log reward update."""
        self.logger.info(f"[Progress] Reward: {reward:.6f}")
        
    def end_experiment(self):
        """End experiment timing and log total time."""
        if self.experiment_start_time:
            total_time = time.perf_counter() - self.experiment_start_time
            self.logger.info(f"[Progress] Total running time: {total_time:.0f}s")


class SearchMethodRegistry:
    """Registry for managing different search methods."""
    
    _methods = {}
    
    @classmethod
    def register(cls, name: str):
        """Decorator to register a search method."""
        def decorator(func):
            cls._methods[name] = func
            return func
        return decorator
    
    @classmethod
    def get_method(cls, name: str):
        """Get a registered search method."""
        if name not in cls._methods:
            raise ValueError(f"Unknown search method: {name}. Available: {list(cls._methods.keys())}")
        return cls._methods[name]
    
    @classmethod
    def list_methods(cls) -> List[str]:
        """List all available search methods."""
        return list(cls._methods.keys())


def search_method_decorator(method_name: str):
    """
    Decorator for search methods to provide consistent setup and teardown.
    
    This decorator:
    - Sets up timing and logging
    - Handles cleanup on completion/interruption
    - Saves results consistently
    - Provides graceful error handling
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            # Setup
            self.current_search_method = method_name
            self._reset_search_state()
            
            self.logger.info(f"Starting search with method: {method_name}")
            self.logger.info(f"Parameters: {dict(zip(func.__code__.co_varnames[1:], args))}")
            
            # Reset random seed for reproducibility
            self._set_random_seed(self.random_seed)
            
            def terminate_search():
                """Clean termination of search."""
                # End experiment timing
                self.progress_logger.end_experiment()
                
                # Save all results
                self._save_search_results()
                self._create_simulation_video()
                
                self.logger.info(f"Search completed. Method: {method_name}")
                self.logger.info(f"Results saved to: {self.output_dir}")
                
                # Cleanup CARLA if needed
                if hasattr(self, 'carla_running') and self.carla_running:
                    self.cleanup()
            
            def signal_handler(sig, frame):
                """Handle user interruption gracefully."""
                self.logger.info("Search interrupted by user")
                terminate_search()
                sys.exit(0)
            
            # Set up signal handler
            signal.signal(signal.SIGINT, signal_handler)
            
            try:
                # Execute the actual search method
                result = func(self, *args, **kwargs)
                
                # Normal termination
                terminate_search()
                return result
                
            except Exception as e:
                self.logger.error(f"Error in search method {method_name}: {e}")
                terminate_search()
                raise
        
        return wrapper
    return decorator


class ScenarioFuzzer:
    """
    Comprehensive scenario fuzzing framework with multiple search algorithms.
    
    This class provides a modular, extensible framework for scenario-based
    testing of autonomous vehicles. It supports multiple optimization algorithms
    and is designed for easy maintenance and extension.
    
    Features:
    - Multiple search algorithms (Random, PSO, GA)
    - Modular architecture for easy extension
    - Comprehensive result tracking and analysis
    - Enhanced progress logging with timing information
    - Robust error handling and cleanup
    - Easy-to-use interface for method selection
    """
    
    # Class-level configuration
    SUPPORTED_SEARCH_METHODS = ['random', 'de', 'sa', 'bo', 'pso', 'ga'] if SKO_AVAILABLE else ['random', 'de', 'sa', 'bo']
    SUPPORTED_AGENTS = ['ba', 'apollo']
    
    def __init__(self, 
                 route_id: str,
                 search_method: str = "random",
                 num_iterations: int = 10,
                 route_file: str = "default",
                 timeout_seconds: int = 300,
                 headless: bool = False,
                 parameter_ranges: Optional[Dict[str, Tuple[float, float]]] = None,
                 random_seed: int = 42,
                 restart_gap: int = 5,
                 reward_function: str = "ttc",
                 agent: str = "ba",
                 output_directory: Optional[Union[str, Path]] = None,
                 record_video: bool = True,
                 video_frame_stride: int = 5,
                 video_fps: int = 10,
                 # PSO parameters
                 pso_pop_size: int = 20,
                 pso_w: float = 0.8,
                 pso_c1: float = 0.5,
                 pso_c2: float = 0.5,
                 # GA parameters
                 ga_pop_size: int = 50,
                 ga_prob_mut: float = 0.1,
                 # Differential Evolution parameters
                 de_pop_size: int = 20,
                 de_mutation: float = 0.8,
                 de_recombination: float = 0.7,
                 # Simulated Annealing parameters
                 sa_initial_temperature: float = 5.0,
                 sa_cooling_rate: float = 0.85,
                 sa_step_scale: float = 0.2,
                 # Bayesian Optimization parameters
                 bo_initial_samples: int = 3,
                 bo_candidate_pool: int = 64,
                 bo_exploration: float = 1.0,
                 # Reward configuration
                 reward_config: Optional[Dict[str, float]] = None,
                 custom_reward_formula: Optional[str] = None):
        """
        Initialize the scenario fuzzer.
        
        Args:
            route_id: ID of the route to fuzz
            search_method: Search algorithm to use ('random', 'pso', 'ga', 'de', 'sa', 'bo')
            num_iterations: Number of search iterations
            route_file: Name of the route file
            timeout_seconds: Timeout for each simulation
            headless: Whether to run CARLA headless
            parameter_ranges: Custom parameter ranges for fuzzing
            random_seed: Random seed for reproducibility
            reward_function: Name of the reward function to use
            restart_gap: Number of runs before restarting CARLA
            agent: Agent type to use ('ba' for Behavior Agent, 'apollo' for Apollo)
            output_directory: Optional explicit output directory
            record_video: Capture and compress a browser-playable simulation clip
            video_frame_stride: Save one video frame per N CARLA camera frames
            video_fps: Output video frame rate
            pso_pop_size: PSO population size
            pso_w: PSO inertia weight
            pso_c1: PSO cognitive parameter
            pso_c2: PSO social parameter
            ga_pop_size: GA population size
            ga_prob_mut: GA mutation probability
        """
        # Validate search method
        if search_method not in self.SUPPORTED_SEARCH_METHODS:
            available_methods = self.SUPPORTED_SEARCH_METHODS
            if not SKO_AVAILABLE and search_method in ['pso', 'ga']:
                raise ValueError(f"Search method {search_method} requires scikit-opt library. "
                               f"Please install it with: pip install scikit-opt")
            raise ValueError(f"Unsupported search method: {search_method}. "
                           f"Available: {available_methods}")
        
        # Validate agent
        if agent not in self.SUPPORTED_AGENTS:
            raise ValueError(f"Unsupported agent: {agent}. Available: {self.SUPPORTED_AGENTS}")
        
        # Basic configuration
        self.route_id = route_id
        self.route_file = route_file
        self.agent = agent
        self.timeout_seconds = timeout_seconds
        self.headless = headless
        self.record_video = record_video
        self.video_frame_stride = max(1, int(video_frame_stride))
        self.video_fps = max(1, int(video_fps))
        
        # Agent-specific configuration
        self.restart_gap = 1 if agent == "apollo" else restart_gap  # Apollo needs frequent restarts
        
        # Apollo configuration (loaded on-demand)
        self._apollo_config_loader = None
        self._apollo_config = None
        
        # Paths
        self.script_dir = Path(__file__).parent.absolute()
        self.project_root = self.script_dir.parent.parent
        self.carla_path = resolve_carla_path(self.project_root)
        
        # State variables
        self.should_exit = False
        self.carla_running = False
        self.runs_since_restart = 0
        self.carla_process: Optional[subprocess.Popen] = None
        
        # Fuzzing configuration
        self.search_method = search_method
        self.num_iterations = num_iterations
        self.random_seed = random_seed
        self.parameter_ranges = parameter_ranges or {}
        
        # PSO parameters
        self.pso_pop_size = pso_pop_size
        self.pso_w = pso_w
        self.pso_c1 = pso_c1
        self.pso_c2 = pso_c2
        
        # GA parameters
        self.ga_pop_size = ga_pop_size
        self.ga_prob_mut = ga_prob_mut

        # Differential Evolution parameters
        self.de_pop_size = de_pop_size
        self.de_mutation = de_mutation
        self.de_recombination = de_recombination

        # Simulated Annealing parameters
        self.sa_initial_temperature = sa_initial_temperature
        self.sa_cooling_rate = sa_cooling_rate
        self.sa_step_scale = sa_step_scale

        # Bayesian Optimization parameters
        self.bo_initial_samples = bo_initial_samples
        self.bo_candidate_pool = bo_candidate_pool
        self.bo_exploration = bo_exploration
        
        # Reward function configuration
        self.reward_function_name = reward_function
        self.reward_config = reward_config or {}
        self.custom_reward_formula = custom_reward_formula
        try:
            if reward_function == "custom":
                if not custom_reward_formula:
                    raise ValueError("custom reward requires --custom-reward-formula")
                validate_custom_reward_formula(custom_reward_formula)
                self.reward_function = compile_custom_reward_formula(custom_reward_formula)
            else:
                self.reward_function = RewardRegistry.get_function(reward_function)
        except ValueError as e:
            available_functions = RewardRegistry.list_functions() + ["custom"]
            raise ValueError(f"Invalid reward function '{reward_function}'. Available: {available_functions}") from e
        
        # Search state management
        self.current_search_method = None
        self.search_history_data = {}
        self.best_solution = None
        self.best_reward = float('inf')
        self.current_iteration = 0
        
        # Enhanced progress tracking for PSO/GA
        self.current_optimization_iteration = 0  # Which PSO/GA iteration we're in
        self.current_population_index = 0        # Which individual in the population
        self.population_size = 1                 # Size of current population
        
        # Parameter management
        self._detected_parameters = {}
        self._search_bounds = None
        
        # Setup output directory
        if output_directory:
            self.output_dir = Path(output_directory)
            if not self.output_dir.is_absolute():
                self.output_dir = self.project_root / self.output_dir
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.output_dir = (self.project_root / "output" /
                              f"fuzzing_{route_file}_{route_id}_{search_method}_{timestamp}")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Data collection for experiment results
        self.experiment_results = []
        
        # Scenario parameters for this experiment
        self.scenario_parameters = {}
        
        # Setup logging
        self.setup_logging()
        
        # Initialize progress logger
        self.progress_logger = ProgressLogger(self.logger)
        
        # Log reward function after logger is set up
        self.logger.info(f"Using reward function: {reward_function}")
        self.logger.info(f"Using CARLA root: {self.carla_path}")
        
        # Initialize parameter range manager
        self.parameter_range_manager = ParameterRangeManager(logger=self.logger)
        if self.parameter_ranges:
            self.parameter_range_manager.set_user_overrides(self.parameter_ranges)
        
        # Setup signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        # Thread for monitoring user input
        self.input_thread = None
        self.old_settings = None
        
        # Initialize search infrastructure
        self._initialize_search_infrastructure()

    def _get_apollo_config(self):
        """Get Apollo configuration, loading it on first access."""
        if self.agent != "apollo":
            return None
            
        if self._apollo_config is None:
            try:
                from utils.apollo_config_loader import get_apollo_config_loader
                self._apollo_config_loader = get_apollo_config_loader()
                self._apollo_config = self._apollo_config_loader.load_config()
                container_name = self._apollo_config_loader.get_container_name()
                user_name = self._apollo_config_loader.get_user_name()
                self.logger.info(f"Apollo config loaded: container={container_name}, user={user_name}")
            except Exception as e:
                self.logger.error(f"Failed to load Apollo configuration: {e}")
                self.logger.warning("Using default Apollo settings")
                self._apollo_config = {
                    'container_name': 'apollo_dev_tay',
                    'user_name': 'tay'
                }
                
        return self._apollo_config

    def _get_apollo_container_name(self) -> str:
        """Get Apollo container name from config."""
        try:
            from utils.apollo_config_loader import get_apollo_container_name
            return get_apollo_container_name()
        except Exception:
            return "apollo_dev_tay"

    def setup_logging(self):
        """Setup comprehensive logging for the fuzzing framework."""
        log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        
        # Console handler with clean formatting
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter('%(levelname)s - %(message)s')
        console_handler.setFormatter(console_formatter)
        
        # File handler with detailed formatting
        log_file = self.output_dir / "fuzzing.log"
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(log_format)
        file_handler.setFormatter(file_formatter)
        
        # Configure logger
        self.logger = logging.getLogger(__name__)
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(console_handler)
        self.logger.addHandler(file_handler)
        
    def _signal_handler(self, signum, frame):
        """Handle interrupt signals gracefully."""
        self.logger.info("Received interrupt signal. Will exit after current run completes.")
        self.should_exit = True
        
    def _setup_terminal(self):
        """Setup terminal for non-blocking input."""
        try:
            self.old_settings = termios.tcgetattr(sys.stdin)
            tty.setraw(sys.stdin.fileno())
        except (termios.error, AttributeError):
            # Fallback for environments without termios
            self.old_settings = None
            
    def _restore_terminal(self):
        """Restore terminal settings."""
        if self.old_settings:
            try:
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)
            except termios.error:
                pass
                
    def _monitor_user_input(self):
        """Monitor for 'q' key press in a separate thread."""
        self._setup_terminal()
        try:
            while not self.should_exit:
                if sys.stdin in select.select([sys.stdin], [], [], 0.1)[0]:
                    key = sys.stdin.read(1)
                    if key.lower() == 'q':
                        self.logger.info("User requested exit. Will terminate after current run completes.")
                        self.should_exit = True
                        break
                time.sleep(0.1)
        except Exception as e:
            self.logger.debug(f"Error in input monitoring: {e}")
        finally:
            self._restore_terminal()

    def _initialize_search_infrastructure(self):
        """Initialize the search infrastructure."""
        self.logger.info("Initializing fuzzing infrastructure...")
        
        # Detect scenario parameters
        self._detect_scenario_parameters()
        
        # Setup search bounds
        self._setup_search_bounds()
        
        # Initialize search history
        self._reset_search_state()
        
        self.logger.info(f"Found {len(self._detected_parameters)} fuzzable parameters")
        self.logger.info(f"Parameter ranges: {self._search_bounds}")

    def _detect_scenario_parameters(self) -> Dict[str, Any]:
        """Detect parameters available for fuzzing from the route XML."""
        route_file_path = self.project_root / "dependencies" / "leaderboard" / "data" / f"{self.route_file}.xml"
        
        if not route_file_path.exists():
            self.logger.error(f"Route file not found: {route_file_path}")
            return {}
        
        try:
            tree = ET.parse(route_file_path)
            root = tree.getroot()
            
            # Find the specific route
            route = None
            for r in root.findall(".//route"):
                if r.get("id") == str(self.route_id):
                    route = r
                    break
            
            if route is None:
                self.logger.error(f"Route {self.route_id} not found in {self.route_file}.xml")
                return {}
            
            # Extract parameters from scenarios
            parameters = {}
            for scenario in route.findall(".//scenario"):
                scenario_name = scenario.get("type", "Unknown")
                scenario_instance_name = scenario.get("name", "Unknown")
                
                # Skip data collection scenarios as they don't have fuzzable parameters
                if "Data_Collect" in scenario_name:
                    continue
                
                # Look for parameter elements (like <absolute_v value="..."/>)
                parameter_elements = ['absolute_v', 'relative_p', 'relative_v', 
                                    'relative_p_1', 'relative_v_1', 'relative_p_2', 'relative_v_2',
                                    'r_ego', 'v_ego', 'r_1', 'v_1', 'r_2', 'v_2']
                
                for param_name in parameter_elements:
                    param_element = scenario.find(param_name)
                    if param_element is not None:
                        param_value = param_element.get("value")
                        if param_value:
                            try:
                                # Try to convert to float for numeric parameters
                                numeric_value = float(param_value)
                                parameters[param_name] = {
                                    'value': numeric_value,
                                    'scenario': scenario_name,
                                    'scenario_instance': scenario_instance_name,
                                    'element': param_element
                                }
                                self.logger.debug(f"Found parameter: {param_name} = {numeric_value} (from {scenario_name})")
                            except ValueError:
                                # Non-numeric parameters are not suitable for fuzzing
                                self.logger.debug(f"Skipping non-numeric parameter: {param_name} = {param_value}")
            
            self._detected_parameters = parameters
            return parameters
            
        except Exception as e:
            self.logger.error(f"Error detecting parameters: {e}")
            return {}

    def _setup_search_bounds(self):
        """Setup search bounds using the ParameterRangeManager."""
        bounds = []
        param_names = []
        
        # Detect scenario type for the current route
        scenario_type = self._detect_primary_scenario_type()
        
        # Get ranges for all detected parameters
        parameter_ranges = self.parameter_range_manager.get_ranges_for_parameters(
            self._detected_parameters, scenario_type
        )
        
        for param_name, param_info in self._detected_parameters.items():
            param_range = parameter_ranges.get(param_name)
            
            if param_range:
                bounds.append(param_range)
                param_names.append(param_name)
                self.logger.debug(f"Parameter {param_name}: range {param_range}")
            else:
                self.logger.warning(f"No range found for parameter {param_name}, skipping")
        
        self._search_bounds = bounds
        self._param_names = param_names
        
        self.logger.info(f"Search bounds set for {len(param_names)} parameters: {param_names}")
        
        # Log configuration info
        config_info = self.parameter_range_manager.get_configuration_info()
        self.logger.info(f"Using parameter ranges from: {config_info['config_file']}")
        if scenario_type:
            self.logger.info(f"Scenario type detected: {scenario_type}")
            if scenario_type in self.parameter_range_manager.list_scenario_overrides():
                self.logger.info(f"Using scenario-specific overrides for {scenario_type}")
        
    def _detect_primary_scenario_type(self) -> Optional[str]:
        """Detect the primary scenario type for parameter range resolution."""
        # Find the first non-data-collection scenario as the primary type
        for param_name, param_info in self._detected_parameters.items():
            scenario_type = param_info.get('scenario')
            if scenario_type and 'Data_Collect' not in scenario_type:
                return scenario_type
        return None

    def _set_random_seed(self, seed: int):
        """Set random seed for reproducibility."""
        random.seed(seed)
        np.random.seed(seed)

    def _reset_search_state(self):
        """Reset search state for a new search run."""
        self.search_history_data = {
            'parameters': [],
            'rewards': [],
            'collision_flags': [],
            'min_ttcs': [],
            'distances': [],
            'iterations': [],
            'methods': []
        }
        self.best_solution = None
        self.best_reward = float('inf')
        self.current_iteration = 0

    def _evaluate_scenario(self, parameters: List[float]) -> float:
        """
        Evaluate a scenario with given parameters.
        
        Args:
            parameters: List of parameter values to test
            
        Returns:
            Reward value (lower is better, collision = 0, no collision = min_ttc)
        """
        self.current_iteration += 1
        
        # Update population tracking for population-based methods
        if self.search_method in POPULATION_SEARCH_METHODS:
            self.current_population_index += 1
            if self.current_population_index > self.population_size:
                # End previous iteration
                self.progress_logger.end_iteration(self.current_optimization_iteration)
                # Starting new optimization iteration
                self.current_optimization_iteration += 1
                self.current_population_index = 1
                # Start new iteration
                self.progress_logger.start_iteration(self.current_optimization_iteration)
        else:
            # For random search, optimization iteration equals scenario iteration
            self.current_optimization_iteration = self.current_iteration
            # Start iteration (for random search, each scenario is an iteration)
            self.progress_logger.start_iteration(self.current_optimization_iteration)
        
        # Start scenario logging
        self.progress_logger.start_scenario(
            self.current_iteration, 
            self.current_optimization_iteration, 
            self.num_iterations
        )
        
        # Update XML with new parameters
        self._update_scenario_xml(parameters)
        
        # Log current parameters with enhanced info for population methods
        param_dict = dict(zip(self._param_names, parameters))
        if self.search_method in POPULATION_SEARCH_METHODS:
            self.logger.info(f"Testing scenario {self.current_population_index}/{self.population_size} in iteration {self.current_optimization_iteration}: {param_dict}")
        else:
            self.logger.info(f"Iteration {self.current_iteration}: Testing parameters {param_dict}")
        
        # Check if CARLA needs restart based on restart gap
        self.runs_since_restart += 1
        if self.runs_since_restart >= self.restart_gap:
            self.logger.info(f"Restarting CARLA after {self.runs_since_restart} runs (restart gap: {self.restart_gap})")
            self.kill_carla_processes(force=True)
            
            # Apollo-specific container restart
            if self.agent == "apollo":
                self._restart_apollo_container()
            
            if not self.start_carla():
                raise RuntimeError("Failed to restart CARLA")
        
        # Run simulation
        self._clear_runtime_result_files()
        run_status = self.run_simulation_with_timeout(self.current_iteration)

        # Process results
        result = self.process_epoch_result(self.current_iteration)
        result.update(self._current_parameter_fields(parameters))
        result["simulation_exit_code"] = run_status
        result["valid_result"] = self._is_valid_simulation_result(result, run_status)
        result["reward_config"] = getattr(self, "reward_config", {})
        if not result["valid_result"]:
            result["invalid_reason"] = self._invalid_result_reason(result, run_status)
            self.logger.warning(f"Invalid simulation result: {result['invalid_reason']}")
        else:
            result["invalid_reason"] = None
        self.experiment_results.append(result)

        # Calculate reward using selected reward function (lower is better)
        reward = self.reward_function(result) if result["valid_result"] else float("inf")

        # Log progress reward
        self.progress_logger.log_reward(reward)
        
        # End scenario logging
        self.progress_logger.end_scenario(
            self.current_iteration, 
            self.current_optimization_iteration, 
            self.num_iterations
        )
        
        # Log reward information
        collision_flag = result.get('collision_flag', False)
        min_ttc = result.get('min_ttc', None)
        
        if collision_flag:
            self.logger.info(f"🎯 COLLISION FOUND! Reward ({self.reward_function_name}): {reward:.3f}")
        elif min_ttc is not None:
            self.logger.info(f"No collision, min TTC: {min_ttc:.3f}, reward ({self.reward_function_name}): {reward:.3f}")
        elif result["valid_result"]:
            self.logger.info(f"Valid result without TTC metrics, reward ({self.reward_function_name}): {reward:.3f}")
        else:
            self.logger.info(f"Invalid result, reward ({self.reward_function_name}): {reward:.3f}")
        
        # Update best solution only with valid simulation results.
        if result["valid_result"] and reward < self.best_reward:
            self.best_reward = reward
            self.best_solution = parameters.copy()
            self.logger.info(f"🌟 NEW BEST SOLUTION! Reward: {reward:.3f}, Parameters: {param_dict}")
        
        # Store in history
        self.search_history_data['parameters'].append(parameters.copy())
        self.search_history_data['rewards'].append(reward)
        self.search_history_data['collision_flags'].append(collision_flag)
        self.search_history_data['min_ttcs'].append(min_ttc)
        self.search_history_data['distances'].append(result.get('distance', None))
        self.search_history_data['iterations'].append(self.current_iteration)
        self.search_history_data['methods'].append(self.current_search_method)
        
        # For random search, end iteration immediately
        if self.search_method not in POPULATION_SEARCH_METHODS:
            self.progress_logger.end_iteration(self.current_optimization_iteration)
        
        return reward

    def _current_parameter_fields(self, parameters: List[float]) -> Dict[str, Any]:
        """Return CSV-ready scenario parameter fields for this candidate."""
        return {
            f"param_{param_name}": parameters[index]
            for index, param_name in enumerate(self._param_names)
            if index < len(parameters)
        }

    def _update_scenario_xml(self, parameters: List[float]):
        """Update the scenario XML file with new parameter values."""
        route_file_path = self.project_root / "dependencies" / "leaderboard" / "data" / f"{self.route_file}.xml"
        
        try:
            tree = ET.parse(route_file_path)
            root = tree.getroot()
            
            # Find the specific route
            route = None
            for r in root.findall(".//route"):
                if r.get("id") == str(self.route_id):
                    route = r
                    break
            
            if route is None:
                raise ValueError(f"Route {self.route_id} not found")
            
            # Update parameters using the parameter names we detected
            param_idx = 0
            for param_name in self._param_names:
                if param_idx < len(parameters):
                    # Find the parameter info
                    param_info = self._detected_parameters[param_name]
                    scenario_instance = param_info['scenario_instance']
                    
                    # Find the specific scenario instance
                    for scenario in route.findall(".//scenario"):
                        if scenario.get("name") == scenario_instance:
                            # Find the parameter element
                            param_element = scenario.find(param_name)
                            if param_element is not None:
                                param_element.set("value", str(parameters[param_idx]))
                                self.logger.debug(f"Updated {param_name} = {parameters[param_idx]} in {scenario_instance}")
                                break
                    param_idx += 1
            
            # Save the updated XML
            tree.write(route_file_path, encoding='unicode', xml_declaration=True)
            
        except Exception as e:
            self.logger.error(f"Error updating scenario XML: {e}")
            raise

    def _save_search_results(self):
        """Save comprehensive search results to multiple formats."""
        try:
            # Save detailed search history to CSV
            history_file = self.output_dir / "search_history.csv"
            
            if self.search_history_data['parameters']:
                with open(history_file, 'w', newline='') as f:
                    # Create header
                    header = ['iteration', 'method', 'reward', 'collision_flag', 'min_ttc', 'distance']
                    header.extend(self._param_names)
                    
                    writer = csv.writer(f)
                    writer.writerow(header)
                    
                    # Write data
                    for i in range(len(self.search_history_data['iterations'])):
                        row = [
                            self.search_history_data['iterations'][i],
                            self.search_history_data['methods'][i],
                            self.search_history_data['rewards'][i],
                            self.search_history_data['collision_flags'][i],
                            self.search_history_data['min_ttcs'][i],
                            self.search_history_data['distances'][i]
                        ]
                        row.extend(self.search_history_data['parameters'][i])
                        writer.writerow(row)
                
                self.logger.info(f"Search history saved to: {history_file}")
            
            # Save best solution to JSON
            best_solution_file = self.output_dir / "best_solution.json"
            
            # Convert best_solution to list if it's a numpy array
            best_solution_list = None
            if self.best_solution is not None:
                best_solution_list = self.best_solution.tolist() if hasattr(self.best_solution, 'tolist') else list(self.best_solution)
            
            best_solution_data = {
                'best_reward': float(self.best_reward) if np.isfinite(self.best_reward) else None,
                'best_parameters': dict(zip(self._param_names, best_solution_list)) if best_solution_list is not None else None,
                'search_method': self.current_search_method,
                'total_iterations': self.current_iteration,
                'collision_found': float(self.best_reward) == 0.0 if np.isfinite(self.best_reward) else False,
                'search_bounds': dict(zip(self._param_names, self._search_bounds)) if self._search_bounds else {},
                'timestamp': datetime.now().isoformat()
            }
            
            with open(best_solution_file, 'w') as f:
                json.dump(best_solution_data, f, indent=2)
            
            self.logger.info(f"Best solution saved to: {best_solution_file}")
            
            # Save experiment results (similar to original sim_runner)
            self.save_results_to_csv()
            
        except Exception as e:
            self.logger.error(f"Error saving search results: {e}")

    # Search method implementations
    def _bounds_arrays(self) -> Tuple[np.ndarray, np.ndarray]:
        if not self._search_bounds:
            raise ValueError("No search bounds available for optimization")
        lb = np.array([bound[0] for bound in self._search_bounds], dtype=float)
        ub = np.array([bound[1] for bound in self._search_bounds], dtype=float)
        return lb, ub

    def _sample_uniform_parameters(self) -> np.ndarray:
        lb, ub = self._bounds_arrays()
        return np.random.uniform(lb, ub)

    def _clip_parameters(self, parameters: np.ndarray) -> np.ndarray:
        lb, ub = self._bounds_arrays()
        return np.clip(parameters, lb, ub)

    def _rbf_surrogate_predict(
        self,
        train_x: np.ndarray,
        train_y: np.ndarray,
        candidates: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Small Gaussian-process-style RBF surrogate for dependency-free BO."""
        if len(train_x) < 2:
            mean = np.full(len(candidates), float(np.mean(train_y)))
            std = np.full(len(candidates), float(np.std(train_y) + 1.0))
            return mean, std

        x_scale = np.maximum(np.std(train_x, axis=0), 1e-6)
        x_train = train_x / x_scale
        x_candidates = candidates / x_scale
        y_mean = float(np.mean(train_y))
        y_centered = train_y - y_mean

        diff = x_train[:, None, :] - x_train[None, :, :]
        kernel = np.exp(-0.5 * np.sum(diff * diff, axis=2))
        kernel += np.eye(len(train_x)) * 1e-6

        candidate_diff = x_train[:, None, :] - x_candidates[None, :, :]
        cross_kernel = np.exp(-0.5 * np.sum(candidate_diff * candidate_diff, axis=2))

        try:
            alpha = np.linalg.solve(kernel, y_centered)
            solved_cross = np.linalg.solve(kernel, cross_kernel)
        except np.linalg.LinAlgError:
            alpha = np.linalg.lstsq(kernel, y_centered, rcond=None)[0]
            solved_cross = np.linalg.lstsq(kernel, cross_kernel, rcond=None)[0]

        mean = y_mean + cross_kernel.T @ alpha
        variance = np.maximum(1.0 - np.sum(cross_kernel * solved_cross, axis=0), 1e-9)
        return mean, np.sqrt(variance)

    @SearchMethodRegistry.register('random')
    @search_method_decorator('random')
    def search_random(self, iterations: Optional[int] = None) -> Tuple[List[float], float]:
        """
        Random search method - baseline approach.
        
        Args:
            iterations: Number of random samples to evaluate
            
        Returns:
            Tuple of (best_parameters, best_reward)
        """
        if iterations is None:
            iterations = self.num_iterations
            
        if not self._search_bounds:
            self.logger.info(
                "No fuzzable parameters detected; running route-only random smoke "
                f"for {iterations} iteration(s)."
            )
            
        self.logger.info(f"Starting random search with {iterations} iterations")
        
        # Start experiment progress logging
        self.progress_logger.start_experiment(iterations)
        
        for i in range(iterations):
            if self.should_exit:
                self.logger.info("Random search terminated by user")
                break
                
            # Generate random parameters within bounds. For route-only smoke
            # routes, bounds are empty and this intentionally evaluates the
            # unchanged route once per requested iteration.
            parameters = []
            for lower, upper in self._search_bounds:
                param_value = random.uniform(lower, upper)
                parameters.append(param_value)
            
            # Evaluate this parameter set
            reward = self._evaluate_scenario(parameters)
            
            # Early termination if collision found
            if reward == 0.0:
                self.logger.info("Collision found! Terminating search early.")
                break
        
        if self.best_solution is None:
            raise ValueError("No valid solution found during search")
        return self.best_solution, self.best_reward

    @SearchMethodRegistry.register('pso')
    @search_method_decorator('pso')
    def search_pso(self, 
                   iterations: Optional[int] = None,
                   pop_size: Optional[int] = None,
                   w: Optional[float] = None,
                   c1: Optional[float] = None,
                   c2: Optional[float] = None) -> Tuple[List[float], float]:
        """
        Particle Swarm Optimization search method.
        
        Args:
            iterations: Maximum number of iterations
            pop_size: Size of particle swarm
            w: Inertia weight
            c1: Cognitive parameter
            c2: Social parameter
            
        Returns:
            Tuple of (best_parameters, best_reward)
        """
        if not SKO_AVAILABLE or PSO is None:
            raise ImportError("PSO requires scikit-opt library. Install with: pip install scikit-opt")
            
        if iterations is None:
            iterations = self.num_iterations
        if pop_size is None:
            pop_size = self.pso_pop_size
        if w is None:
            w = self.pso_w
        if c1 is None:
            c1 = self.pso_c1
        if c2 is None:
            c2 = self.pso_c2
            
        if not self._search_bounds:
            raise ValueError("No search bounds available for optimization")
        
        # Calculate PSO max_iter before logging
        # PSO max_iter is inclusive, so subtract 1 to get the desired number of iterations
        # Special case: if user wants 1 iteration, set max_iter to 0 (will run iteration 0 only)
        pso_max_iter = max(0, iterations - 1)  # Allow 0 for single iteration case
            
        self.logger.info(f"Starting PSO search with {iterations} iterations, population size {pop_size}")
        self.logger.info(f"PSO parameters: w={w}, c1={c1}, c2={c2}")
        self.logger.info(f"PSO max_iter adjusted to {pso_max_iter} (user requested {iterations} iterations)")
        
        # Start experiment progress logging
        self.progress_logger.start_experiment(iterations)
        
        # Set population size for progress tracking
        self.population_size = pop_size
        self.current_optimization_iteration = 1
        self.current_population_index = 0
        
        # Start first iteration explicitly for PSO
        self.progress_logger.start_iteration(1)
        
        # Setup PSO
        n_dim = len(self._search_bounds)
        lb = [bound[0] for bound in self._search_bounds]
        ub = [bound[1] for bound in self._search_bounds]
        
        pso = PSO(func=self._evaluate_scenario, n_dim=n_dim, pop=pop_size, max_iter=pso_max_iter,
                  lb=lb, ub=ub, w=w, c1=c1, c2=c2)  # type: ignore
        
        # Run PSO
        pso.run()
        
        # End the final iteration
        if self.current_optimization_iteration > 0:
            self.progress_logger.end_iteration(self.current_optimization_iteration)
        
        if self.best_solution is None:
            raise ValueError("No valid solution found during Particle Swarm Optimization")
        return list(self.best_solution), float(self.best_reward)

    @SearchMethodRegistry.register('ga')
    @search_method_decorator('ga')
    def search_ga(self,
                  iterations: Optional[int] = None,
                  pop_size: Optional[int] = None,
                  prob_mut: Optional[float] = None) -> Tuple[List[float], float]:
        """
        Genetic Algorithm search method.
        
        Args:
            iterations: Maximum number of generations
            pop_size: Population size
            prob_mut: Mutation probability
            
        Returns:
            Tuple of (best_parameters, best_reward)
        """
        if not SKO_AVAILABLE or GA is None:
            raise ImportError("GA requires scikit-opt library. Install with: pip install scikit-opt")
            
        if iterations is None:
            iterations = self.num_iterations
        if pop_size is None:
            pop_size = self.ga_pop_size
        if prob_mut is None:
            prob_mut = self.ga_prob_mut
            
        if not self._search_bounds:
            raise ValueError("No search bounds available for optimization")
        
        # Calculate GA max_iter before logging
        # GA max_iter is inclusive, so subtract 1 to get the desired number of iterations
        # Special case: if user wants 1 iteration, set max_iter to 0 (will run iteration 0 only)
        ga_max_iter = max(0, iterations - 1)  # Allow 0 for single iteration case
            
        self.logger.info(f"Starting GA search with {iterations} generations, population size {pop_size}")
        self.logger.info(f"GA parameters: prob_mut={prob_mut}")
        self.logger.info(f"GA max_iter adjusted to {ga_max_iter} (user requested {iterations} iterations)")
        
        # Start experiment progress logging
        self.progress_logger.start_experiment(iterations)
        
        # Set population size for progress tracking
        self.population_size = pop_size
        self.current_optimization_iteration = 1
        self.current_population_index = 0
        
        # Start first iteration explicitly for GA
        self.progress_logger.start_iteration(1)
        
        # Setup GA
        n_dim = len(self._search_bounds)
        lb = [bound[0] for bound in self._search_bounds]
        ub = [bound[1] for bound in self._search_bounds]
        
        ga = GA(func=self._evaluate_scenario, n_dim=n_dim, size_pop=pop_size, max_iter=ga_max_iter,
                lb=lb, ub=ub, prob_mut=prob_mut, precision=1e-7)  # type: ignore
        
        # Run GA
        ga.run()
        
        # End the final iteration
        if self.current_optimization_iteration > 0:
            self.progress_logger.end_iteration(self.current_optimization_iteration)
        
        if self.best_solution is None:
            raise ValueError("No valid solution found during Genetic Algorithm")
        return list(self.best_solution), float(self.best_reward)

    @SearchMethodRegistry.register('de')
    @search_method_decorator('de')
    def search_de(
        self,
        iterations: Optional[int] = None,
        pop_size: Optional[int] = None,
        mutation: Optional[float] = None,
        recombination: Optional[float] = None,
    ) -> Tuple[List[float], float]:
        """Differential Evolution with exactly iterations * pop_size evaluations."""
        if iterations is None:
            iterations = self.num_iterations
        if pop_size is None:
            pop_size = self.de_pop_size
        if mutation is None:
            mutation = self.de_mutation
        if recombination is None:
            recombination = self.de_recombination
        if pop_size < 4:
            raise ValueError("Differential Evolution population size must be at least 4")

        lb, ub = self._bounds_arrays()
        n_dim = len(lb)
        self.logger.info(
            f"Starting Differential Evolution with {iterations} generations, population size {pop_size}"
        )
        self.logger.info(f"DE parameters: mutation={mutation}, recombination={recombination}")

        self.progress_logger.start_experiment(iterations)
        self.population_size = pop_size
        self.current_optimization_iteration = 1
        self.current_population_index = 0
        self.progress_logger.start_iteration(1)

        population = np.random.uniform(lb, ub, size=(pop_size, n_dim))
        scores = np.full(pop_size, np.inf)

        for generation in range(iterations):
            if self.should_exit:
                self.logger.info("Differential Evolution terminated by user")
                break

            for index in range(pop_size):
                if self.should_exit:
                    break

                if generation == 0:
                    candidate = population[index]
                else:
                    choices = [i for i in range(pop_size) if i != index]
                    a_idx, b_idx, c_idx = np.random.choice(choices, size=3, replace=False)
                    mutant = population[a_idx] + mutation * (population[b_idx] - population[c_idx])
                    mutant = np.clip(mutant, lb, ub)
                    crossover_mask = np.random.rand(n_dim) < recombination
                    crossover_mask[np.random.randint(0, n_dim)] = True
                    candidate = np.where(crossover_mask, mutant, population[index])

                reward = self._evaluate_scenario(candidate.tolist())
                if reward < scores[index]:
                    population[index] = candidate
                    scores[index] = reward

                if reward == 0.0:
                    self.logger.info("Collision found! Terminating search early.")
                    self.should_exit = True
                    break

        if self.current_optimization_iteration > 0:
            self.progress_logger.end_iteration(self.current_optimization_iteration)
        if self.best_solution is None:
            raise ValueError("No valid solution found during Differential Evolution")
        return list(self.best_solution), float(self.best_reward)

    @SearchMethodRegistry.register('sa')
    @search_method_decorator('sa')
    def search_sa(
        self,
        iterations: Optional[int] = None,
        initial_temperature: Optional[float] = None,
        cooling_rate: Optional[float] = None,
        step_scale: Optional[float] = None,
    ) -> Tuple[List[float], float]:
        """Simulated Annealing with one scenario evaluation per iteration."""
        if iterations is None:
            iterations = self.num_iterations
        if initial_temperature is None:
            initial_temperature = self.sa_initial_temperature
        if cooling_rate is None:
            cooling_rate = self.sa_cooling_rate
        if step_scale is None:
            step_scale = self.sa_step_scale

        lb, ub = self._bounds_arrays()
        span = np.maximum(ub - lb, 1e-9)
        current = self._sample_uniform_parameters()
        current_reward = None
        temperature = float(initial_temperature)

        self.logger.info(f"Starting Simulated Annealing with {iterations} iterations")
        self.logger.info(
            f"SA parameters: initial_temperature={initial_temperature}, cooling_rate={cooling_rate}, step_scale={step_scale}"
        )
        self.progress_logger.start_experiment(iterations)

        for step in range(iterations):
            if self.should_exit:
                self.logger.info("Simulated Annealing terminated by user")
                break

            if step == 0 or current_reward is None:
                candidate = current
            else:
                candidate = current + np.random.normal(0.0, span * step_scale)
                candidate = np.clip(candidate, lb, ub)

            reward = self._evaluate_scenario(candidate.tolist())
            if current_reward is None or reward <= current_reward:
                current = candidate
                current_reward = reward
            else:
                accept_prob = math.exp(-(reward - current_reward) / max(temperature, 1e-9))
                if random.random() < accept_prob:
                    current = candidate
                    current_reward = reward

            temperature *= cooling_rate
            if reward == 0.0:
                self.logger.info("Collision found! Terminating search early.")
                break

        if self.best_solution is None:
            raise ValueError("No valid solution found during Simulated Annealing")
        return list(self.best_solution), float(self.best_reward)

    @SearchMethodRegistry.register('bo')
    @search_method_decorator('bo')
    def search_bo(
        self,
        iterations: Optional[int] = None,
        initial_samples: Optional[int] = None,
        candidate_pool: Optional[int] = None,
        exploration: Optional[float] = None,
    ) -> Tuple[List[float], float]:
        """Bayesian Optimization using a lightweight RBF surrogate and UCB acquisition."""
        if iterations is None:
            iterations = self.num_iterations
        if initial_samples is None:
            initial_samples = self.bo_initial_samples
        if candidate_pool is None:
            candidate_pool = self.bo_candidate_pool
        if exploration is None:
            exploration = self.bo_exploration

        lb, ub = self._bounds_arrays()
        self.logger.info(f"Starting Bayesian Optimization with {iterations} evaluations")
        self.logger.info(
            f"BO parameters: initial_samples={initial_samples}, candidate_pool={candidate_pool}, exploration={exploration}"
        )
        self.progress_logger.start_experiment(iterations)

        observed_x: List[List[float]] = []
        observed_y: List[float] = []
        warmup = max(1, min(initial_samples, iterations))

        for step in range(iterations):
            if self.should_exit:
                self.logger.info("Bayesian Optimization terminated by user")
                break

            if len(observed_x) < warmup:
                candidate = self._sample_uniform_parameters()
            else:
                candidates = np.random.uniform(lb, ub, size=(candidate_pool, len(lb)))
                mean, std = self._rbf_surrogate_predict(
                    np.array(observed_x, dtype=float),
                    np.array(observed_y, dtype=float),
                    candidates,
                )
                acquisition = mean - float(exploration) * std
                candidate = candidates[int(np.argmin(acquisition))]

            reward = self._evaluate_scenario(candidate.tolist())
            finite_reward = float(reward)
            if math.isfinite(finite_reward):
                observed_x.append(candidate.tolist())
                observed_y.append(finite_reward)
            else:
                self.logger.warning("Skipping non-finite Bayesian Optimization observation: %s", reward)

            if reward == 0.0:
                self.logger.info("Collision found! Terminating search early.")
                break

        if self.best_solution is None:
            raise ValueError("No valid solution found during Bayesian Optimization")
        return list(self.best_solution), float(self.best_reward)

    def run_search(self) -> Tuple[List[float], float]:
        """
        Run the configured search method.
        
        Returns:
            Tuple of (best_parameters, best_reward)
        """
        if not self._detected_parameters and self.search_method != "random":
            raise ValueError("No parameters detected for fuzzing. Check the route XML file.")
        if not self._detected_parameters:
            self.logger.info(
                "No fuzzable parameters detected; treating route as a route-only "
                "simulation smoke."
            )
        
        self.logger.info(f"Starting fuzzing with method: {self.search_method}")
        self.logger.info(f"Route: {self.route_file}, Route ID: {self.route_id}")
        self.logger.info(f"Parameters: {list(self._detected_parameters.keys())}")
        self.logger.info(f"Search bounds: {self._search_bounds}")
        
        # Display route information
        display_route_info(self.route_file, self.route_id, self.project_root, self.logger)
        
        # Extract scenario parameters for CSV inclusion
        self.extract_scenario_parameters()
        
        # Clear existing logs
        self.clear_existing_logs()
        
        # Start input monitoring thread
        self.input_thread = threading.Thread(target=self._monitor_user_input, daemon=True)
        self.input_thread.start()
        
        # Start CARLA
        if not self.start_carla():
            raise RuntimeError("Failed to start CARLA")
        
        try:
            # Get the search method and execute it
            search_func = SearchMethodRegistry.get_method(self.search_method)
            result = search_func(self)
            
            return result
        finally:
            # Always cleanup
            self.cleanup()

    # CARLA management methods (from original CarlaExperimentRunner)
    def kill_carla_processes(self, force: bool = False):
        """Kill Carla and related processes."""
        signal_type = "-9" if force else "-TERM"
        processes = ["CarlaUE4", "leaderboard_evaluator.py", "scenario_runner"]
        
        for process in processes:
            try:
                cmd = ["pkill", signal_type, "-f", process]
                subprocess.run(cmd, capture_output=True, check=False)
            except Exception as e:
                self.logger.debug(f"Error killing {process}: {e}")
        
        # Additional cleanup for traffic manager processes
        try:
            # Kill any processes using CARLA ports
            for port in [2000, 2001, 2002, 8000, 8001, 8002]:
                cmd = ["fuser", "-k", f"{port}/tcp"]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except Exception as e:
            self.logger.debug(f"Error killing port processes: {e}")
                
        if force:
            time.sleep(5)
        else:
            time.sleep(3)
            
    def _restart_apollo_container(self):
        """Restart Apollo Docker container."""
        if self.agent != "apollo":
            return
            
        container_name = self._get_apollo_container_name()
        self.logger.info(f"Restarting Apollo Docker container: {container_name}")
        try:
            # Restart Apollo container
            cmd = f"docker ps -aqf 'name={container_name}' | xargs -r docker restart"
            result = subprocess.run(
                cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30
            )
            
            if result.returncode == 0:
                self.logger.info("Apollo container restarted successfully")
                time.sleep(2)  # Give container time to restart
            else:
                self.logger.warning(f"Apollo container restart failed: {result.stderr.decode()}")
                
        except subprocess.TimeoutExpired:
            self.logger.error("Apollo container restart timed out")
        except Exception as e:
            self.logger.error(f"Error restarting Apollo container: {e}")
            
    def _is_apollo_container_running(self) -> bool:
        """Check if Apollo Docker container is running."""
        if self.agent != "apollo":
            return True  # Not relevant for non-Apollo agents
            
        container_name = self._get_apollo_container_name()
        try:
            cmd = f"docker ps --filter 'name={container_name}' --filter 'status=running' --quiet"
            result = subprocess.run(
                cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=10
            )
            
            is_running = len(result.stdout.strip()) > 0
            if not is_running:
                self.logger.warning(f"Apollo container '{container_name}' is not running")
            return is_running
            
        except Exception as e:
            self.logger.error(f"Error checking Apollo container status: {e}")
            return False
            
    def is_carla_responsive(self) -> bool:
        """Check if Carla is running and responsive."""
        try:
            with socket.create_connection(("127.0.0.1", 2000), timeout=2.0):
                return True
        except OSError:
            pass

        if self.carla_process is not None and self.carla_process.poll() is not None:
            self.logger.warning(
                "CARLA launcher exited before port 2000 became responsive "
                f"(exit code: {self.carla_process.returncode})"
            )
            return False

        try:
            result = subprocess.run(["pgrep", "-f", "CarlaUE4"], 
                                 capture_output=True, check=False)
            if result.returncode == 0:
                self.logger.debug("CARLA process exists but port 2000 is not accepting connections")
            return False
        except Exception:
            return False

    def _runtime_logs_dir(self) -> Path:
        log_dir = self.output_dir / "runtime_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir

    def _simulation_run_dir(self, run_num: int) -> Path:
        run_dir = self.output_dir / "runs" / f"run_{run_num:04d}"
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _terminate_process_group(self, process: subprocess.Popen, grace_seconds: float = 5.0):
        """Terminate a process group started with start_new_session=True."""
        try:
            pgid = os.getpgid(process.pid)
        except ProcessLookupError:
            pgid = process.pid

        try:
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            return

        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            pass

        if not self._process_group_exists(pgid):
            return

        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            self.logger.warning("Timed-out simulation process group did not exit after SIGKILL")
        if self._process_group_exists(pgid):
            self.logger.warning("Simulation process group may still have live members after SIGKILL")

    def _process_group_exists(self, pgid: int) -> bool:
        try:
            os.killpg(pgid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
            
    def start_carla(self):
        """Start Carla simulator."""
        self.logger.info(f"Starting Carla simulator for {self.agent} agent...")
        
        # Kill any existing instances more thoroughly
        self.logger.info("Cleaning up any existing CARLA processes...")
        self.kill_carla_processes(force=True)
        self.carla_process = None
        
        # Apollo-specific container check
        if self.agent == "apollo":
            self.logger.info("Checking Apollo container status...")
            if not self._is_apollo_container_running():
                self.logger.warning("Apollo container not running, starting it...")
                self._restart_apollo_container()
        
        # Wait a bit more for cleanup
        time.sleep(3)
        
        # Prepare command
        # Change quality to low if you suffer from performance issues
        cmd = ["./CarlaUE4.sh", "-quality-level=Epic", "-world-port=2000", "-tm-port=8000"]
        if self.headless:
            cmd.append("-RenderOffScreen")
            
        try:
            carla_log_path = self._runtime_logs_dir() / f"carla_start_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
            self.logger.info(f"CARLA startup log: {carla_log_path}")

            # Start Carla
            with carla_log_path.open("ab") as carla_log:
                self.carla_process = subprocess.Popen(
                    cmd,
                    cwd=str(self.carla_path),
                    stdout=carla_log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            
            self.carla_running = True
            self.runs_since_restart = 0
            
            # Wait for a real simulator listener, not only a process name.
            initialization_timeout = 90 if self.agent == "apollo" else 60
            self.logger.info(f"Waiting for CARLA to become responsive (up to {initialization_timeout}s)...")
            deadline = time.monotonic() + initialization_timeout
            while time.monotonic() < deadline:
                if self.is_carla_responsive():
                    self.logger.info(f"CARLA started successfully for {self.agent} agent")
                    return True
                if self.carla_process is not None and self.carla_process.poll() is not None:
                    raise Exception(
                        "CARLA launcher exited before port 2000 opened "
                        f"(exit code: {self.carla_process.returncode}); see {carla_log_path}"
                    )
                time.sleep(2)

            raise Exception(f"CARLA failed to open port 2000; see {carla_log_path}")
            
        except Exception as e:
            if self.carla_process is not None:
                self._terminate_process_group(self.carla_process)
            self.carla_running = False
            self.logger.error(f"Failed to start Carla: {e}")
            return False
            
    def run_simulation_with_timeout(self, run_num: int) -> int:
        """Run a single simulation with timeout."""
        self.logger.info(f"Running simulation with route ID {self.route_id} "
                        f"from file {self.route_file} using {self.agent} agent (timeout: {self.timeout_seconds}s)...")
        
        # Check Apollo container status before simulation
        if self.agent == "apollo" and not self._is_apollo_container_running():
            self.logger.warning("Apollo container not running, attempting to restart...")
            self._restart_apollo_container()
            if not self._is_apollo_container_running():
                self.logger.error("Failed to start Apollo container, simulation may fail")
        
        # Prepare environment
        env = os.environ.copy()
        env["CURRENT_RUN_NUMBER"] = str(run_num)
        run_dir = self._simulation_run_dir(run_num)
        if getattr(self, "record_video", False):
            frame_dir = self._prepare_video_frame_dir(run_num)
            env["CAPCO_VIDEO_FRAME_DIR"] = str(frame_dir)
            env["CAPCO_VIDEO_SENSOR_ID"] = self._video_sensor_id()
            env["CAPCO_VIDEO_FRAME_STRIDE"] = str(self.video_frame_stride)
            env["CAPCO_VIDEO_MAX_FRAMES"] = str(max(1, self.timeout_seconds * self.video_fps))
        
        # Prepare command based on agent type
        if self.agent == "apollo":
            simulate_script = self.script_dir / "simulate_apollo.sh"
            env["CAPCO_APOLLO_AGENT_LOG"] = str(run_dir / "apollo_agent.log")
            apply_apollo_route_runtime_defaults(env, self.route_file)
            self.logger.info(f"Apollo agent log: {env['CAPCO_APOLLO_AGENT_LOG']}")
        else:  # Default to BA agent
            simulate_script = self.script_dir / "simulate_ba.sh"
        
        cmd = ["bash", str(simulate_script), str(self.route_id), self.route_file]
        stdout_path = run_dir / "simulation_stdout.log"
        stderr_path = run_dir / "simulation_stderr.log"
        self.logger.info(f"Simulation stdout log: {stdout_path}")
        self.logger.info(f"Simulation stderr log: {stderr_path}")
        
        try:
            with stdout_path.open("w", encoding="utf-8") as stdout_log, stderr_path.open("w", encoding="utf-8") as stderr_log:
                process = subprocess.Popen(
                    cmd,
                    cwd=str(self.script_dir),
                    env=env,
                    stdout=stdout_log,
                    stderr=stderr_log,
                    text=True,
                    start_new_session=True,
                )

                try:
                    returncode = process.wait(timeout=self.timeout_seconds)
                except subprocess.TimeoutExpired:
                    self.logger.error(f"Simulation TIMED OUT after {self.timeout_seconds} seconds!")
                    self._terminate_process_group(process)

                    # Apollo-specific timeout recovery
                    if self.agent == "apollo":
                        self.logger.info("Restarting Apollo container due to timeout...")
                        self._restart_apollo_container()

                    return 124
            
            if returncode == 0:
                self.logger.info("Simulation completed successfully.")
                return 0
            else:
                self.logger.error(f"Simulation failed with exit code {returncode}; see {stderr_path}")
                
                # Apollo-specific error recovery
                if self.agent == "apollo":
                    self.logger.info("Attempting Apollo container restart due to simulation failure...")
                    self._restart_apollo_container()
                
                return returncode
                
        except Exception as e:
            self.logger.error(f"Error running simulation: {e}")
            
            # Apollo-specific error recovery
            if self.agent == "apollo":
                self.logger.info("Restarting Apollo container due to unexpected error...")
                self._restart_apollo_container()
            
            return 1

    def _video_sensor_id(self) -> str:
        return "rgb-6-osg" if self.agent == "apollo" else "Left"

    def _prepare_video_frame_dir(self, run_num: int) -> Path:
        frame_dir = self.output_dir / "video_frames" / f"run_{run_num:04d}"
        if frame_dir.exists():
            shutil.rmtree(frame_dir, ignore_errors=True)
        frame_dir.mkdir(parents=True, exist_ok=True)
        return frame_dir

    def _create_simulation_video(self) -> Optional[Path]:
        if not getattr(self, "record_video", False):
            return None

        frames_root = self.output_dir / "video_frames"
        if not frames_root.exists():
            self.logger.info("No video frames captured; skipping simulation video generation.")
            return None

        frames = sorted(
            path for path in frames_root.glob("run_*/frame_*.png")
            if path.is_file()
        )
        if not frames:
            self.logger.info("No video frames captured; skipping simulation video generation.")
            if not self._preserve_video_frames_on_failure():
                shutil.rmtree(frames_root, ignore_errors=True)
            return None

        ffmpeg_path = shutil.which("ffmpeg")
        if not ffmpeg_path:
            self.logger.warning("ffmpeg is not available; simulation video will not be generated.")
            if not self._preserve_video_frames_on_failure():
                shutil.rmtree(frames_root, ignore_errors=True)
            return None

        videos_dir = self.output_dir / "videos"
        videos_dir.mkdir(parents=True, exist_ok=True)
        encoded_any = False

        for run_dir in sorted(path for path in frames_root.glob("run_*") if path.is_dir()):
            run_frames = sorted(path for path in run_dir.glob("frame_*.png") if path.is_file())
            if not run_frames:
                continue
            output_path = videos_dir / f"{run_dir.name}.mp4"
            if self._encode_video_from_frames(ffmpeg_path, run_frames, output_path, run_dir / "_encode"):
                encoded_any = True

        combined_output = self.output_dir / "simulation.mp4"
        combined_ok = self._encode_video_from_frames(
            ffmpeg_path,
            frames,
            combined_output,
            frames_root / "_encode_combined",
        )

        if not combined_ok and not encoded_any:
            if not self._preserve_video_frames_on_failure():
                shutil.rmtree(frames_root, ignore_errors=True)
            return None

        shutil.rmtree(frames_root, ignore_errors=True)
        return combined_output if combined_ok else None

    def _encode_video_from_frames(
        self,
        ffmpeg_path: str,
        frames: List[Path],
        output_path: Path,
        staging_dir: Path,
    ) -> bool:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        staging_dir.mkdir(parents=True, exist_ok=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_output_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

        try:
            for index, frame in enumerate(frames):
                link_path = staging_dir / f"frame_{index:06d}.png"
                try:
                    os.symlink(frame.resolve(), link_path)
                except OSError:
                    shutil.copy2(frame, link_path)

            cmd = [
                ffmpeg_path,
                "-y",
                "-hide_banner",
                "-loglevel", "error",
                "-framerate", str(self.video_fps),
                "-i", str(staging_dir / "frame_%06d.png"),
                "-an",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(tmp_output_path),
            ]
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                self.logger.warning("ffmpeg failed to create simulation video %s: %s", output_path, result.stderr.strip())
                if tmp_output_path.exists():
                    tmp_output_path.unlink()
                return False

            tmp_output_path.replace(output_path)
            self.logger.info(f"Simulation video saved to: {output_path}")
            return True
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)

    def _preserve_video_frames_on_failure(self) -> bool:
        return os.environ.get("CAPCO_PRESERVE_VIDEO_FRAMES_ON_FAILURE", "").lower() in {"1", "true", "yes"}

    def _empty_epoch_result(self, run_num: int) -> Dict:
        """Return an invalid result shape with consistent keys."""
        result = {
            'run_number': run_num,
            'collision_flag': None,
            'min_ttc': None,
            'distance': None,
            'ego_x': None, 'ego_y': None, 'ego_velocity': None, 'ego_yaw': None,
            'npc_x': None, 'npc_y': None, 'npc_velocity': None, 'npc_yaw': None,
            'leaderboard_success': None,
            'leaderboard_entry_status': None,
            'leaderboard_status': None,
            'leaderboard_route_score': None,
            'leaderboard_failure_reason': None,
            'simulation_exit_code': None,
            'valid_result': False,
            'invalid_reason': None,
        }
        result.update(self._scenario_metadata_fields())
        return result

    def _scenario_metadata_fields(self) -> Dict[str, Any]:
        """Return static scenario metadata without candidate parameter fields."""
        return {
            key: value
            for key, value in getattr(self, "scenario_parameters", {}).items()
            if not key.startswith("param_")
        }

    def _is_valid_simulation_result(self, result: Dict, run_status: int) -> bool:
        """Return whether a run produced usable simulator metrics."""
        if run_status != 0:
            return False
        if result.get('leaderboard_success') is False:
            return False
        if self._is_route_only_leaderboard_success(result):
            return True
        return any(
            result.get(key) is not None
            for key in ('collision_flag', 'min_ttc', 'distance')
        )

    def _is_route_only_leaderboard_success(self, result: Dict) -> bool:
        """Return whether Leaderboard proved a no-scenario route-only run passed."""
        route_only = (
            not getattr(self, "_detected_parameters", {})
            and not getattr(self, "_search_bounds", [])
        )
        if not route_only:
            return False

        entry_status = result.get('leaderboard_entry_status')
        return (
            result.get('leaderboard_success') is True
            and entry_status in (None, "Finished")
        )

    def _invalid_result_reason(self, result: Dict, run_status: int) -> str:
        if run_status != 0:
            return f"simulation exited with code {run_status}"
        if result.get('leaderboard_success') is False:
            status = result.get('leaderboard_status') or "unknown"
            return f"leaderboard route failed with status {status}"
        if self._is_route_only_leaderboard_success(result):
            return "valid route-only leaderboard result"
        return "missing epoch metrics"

    def _read_leaderboard_result(self) -> Dict[str, Any]:
        """Read the leaderboard checkpoint and summarize route validity."""
        results_file = self.project_root / "dependencies" / "leaderboard" / "results.json"
        if not results_file.exists():
            return {}

        try:
            with open(results_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            self.logger.warning(f"Unable to read leaderboard results from {results_file}: {e}")
            return {
                'leaderboard_success': False,
                'leaderboard_entry_status': None,
                'leaderboard_status': 'Invalid leaderboard results',
                'leaderboard_route_score': None,
                'leaderboard_failure_reason': str(e),
            }

        checkpoint = data.get("_checkpoint", {})
        records = checkpoint.get("records") or []
        record = records[-1] if records else {}
        global_record = checkpoint.get("global_record") or {}
        scores = record.get("scores") or {}
        global_scores = global_record.get("scores_mean") or {}
        infractions = record.get("infractions") or {}

        status = record.get("status") or global_record.get("status")
        route_score = scores.get("score_route", global_scores.get("score_route"))
        failure_reasons = []
        for entries in infractions.values():
            if isinstance(entries, list):
                failure_reasons.extend(str(entry) for entry in entries)

        valid_statuses = {"Completed", "Perfect"}
        leaderboard_success = status in valid_statuses if status else None

        return {
            'leaderboard_success': leaderboard_success,
            'leaderboard_entry_status': data.get("entry_status"),
            'leaderboard_status': status,
            'leaderboard_route_score': route_score,
            'leaderboard_failure_reason': "; ".join(failure_reasons) if failure_reasons else None,
        }

    def _apply_leaderboard_validity(self, result: Dict, leaderboard_result: Dict[str, Any]) -> Dict:
        """Mark simulation metrics invalid when the leaderboard route failed."""
        if not leaderboard_result:
            return result

        result.update(leaderboard_result)
        if leaderboard_result.get('leaderboard_success') is False:
            self.logger.warning(
                "Leaderboard route failed; marking epoch metrics invalid. "
                f"Status: {leaderboard_result.get('leaderboard_status')}"
            )
            result.update({
                'collision_flag': None,
                'min_ttc': None,
                'distance': None,
                'ego_x': None, 'ego_y': None, 'ego_velocity': None, 'ego_yaw': None,
                'npc_x': None, 'npc_y': None, 'npc_velocity': None, 'npc_yaw': None,
            })
        elif self._is_route_only_leaderboard_success(result):
            result['collision_flag'] = False

        return result

    def process_epoch_result(self, run_num: int) -> Dict:
        """Process epoch_result.json and extract key experiment data."""
        epoch_file = self.script_dir / "epoch_result.json"
        leaderboard_result = self._read_leaderboard_result()
        
        if not epoch_file.exists():
            self.logger.warning(f"No epoch_result.json found for run {run_num}")
            return self._apply_leaderboard_validity(self._empty_epoch_result(run_num), leaderboard_result)
        
        try:
            with open(epoch_file, 'r') as f:
                data = json.load(f)
            
            # Extract basic data
            result = {
                'run_number': run_num,
                'collision_flag': data.get('collision_flag', None),
                'min_ttc': data.get('min_ttc', None),
                'distance': data.get('distance', None),
                'ego_x': None, 'ego_y': None, 'ego_velocity': None, 'ego_yaw': None,
                'npc_x': None, 'npc_y': None, 'npc_velocity': None, 'npc_yaw': None,
                'leaderboard_success': None,
                'leaderboard_entry_status': None,
                'leaderboard_status': None,
                'leaderboard_route_score': None,
                'leaderboard_failure_reason': None,
                'simulation_exit_code': None,
                'valid_result': False,
                'invalid_reason': None,
            }
            
            # Add static scenario metadata. Candidate parameters are attached
            # by _evaluate_scenario so failed rows cannot inherit stale XML values.
            result.update(self._scenario_metadata_fields())
            result = self._apply_leaderboard_validity(result, leaderboard_result)
            
            # Extract collision status if available
            collision_status = data.get('collision_status', {})
            if collision_status and result.get('leaderboard_success') is not False:
                ego_data = collision_status.get('EGO', [])
                npc_data = collision_status.get('NPC', [])
                
                if len(ego_data) >= 4:
                    result.update({
                        'ego_x': ego_data[0],
                        'ego_y': ego_data[1], 
                        'ego_velocity': ego_data[2],
                        'ego_yaw': ego_data[3]
                    })
                
                if len(npc_data) >= 4:
                    result.update({
                        'npc_x': npc_data[0],
                        'npc_y': npc_data[1],
                        'npc_velocity': npc_data[2],
                        'npc_yaw': npc_data[3]
                    })
            
            # Print results to console
            self.logger.info("=" * 50)
            self.logger.info(f"RUN {run_num} RESULTS:")
            self.logger.info("=" * 50)
            self.logger.info(f"Collision occurred: {result['collision_flag']}")
            self.logger.info(f"Minimum TTC: {result['min_ttc']}")
            self.logger.info(f"Distance: {result['distance']}")
            
            if result['collision_flag']:
                self.logger.info("Collision Details:")
                self.logger.info(f"  EGO - Position: ({result['ego_x']:.2f}, {result['ego_y']:.2f}), "
                               f"Velocity: {result['ego_velocity']:.2f}, Yaw: {result['ego_yaw']:.2f}°")
                self.logger.info(f"  NPC - Position: ({result['npc_x']:.2f}, {result['npc_y']:.2f}), "
                               f"Velocity: {result['npc_velocity']:.2f}, Yaw: {result['npc_yaw']:.2f}°")
            else:
                self.logger.info("No collision detected")
            
            self.logger.info("=" * 50)
            
            return result
            
        except json.JSONDecodeError as e:
            self.logger.error(f"Error parsing epoch_result.json for run {run_num}: {e}")
            return self._apply_leaderboard_validity(self._empty_epoch_result(run_num), leaderboard_result)
        except Exception as e:
            self.logger.error(f"Unexpected error processing epoch_result.json for run {run_num}: {e}")
            return self._apply_leaderboard_validity(self._empty_epoch_result(run_num), leaderboard_result)

    def save_results_to_csv(self):
        """Save all experiment results to a CSV file including scenario parameters."""
        if not self.experiment_results:
            self.logger.warning("No experiment results to save")
            return
        
        csv_file = self.output_dir / "experiment_results.csv"
        
        try:
            with open(csv_file, 'w', newline='') as f:
                # Define base CSV columns
                base_fieldnames = [
                    'run_number', 'collision_flag', 'min_ttc', 'distance',
                    'ego_x', 'ego_y', 'ego_velocity', 'ego_yaw',
                    'npc_x', 'npc_y', 'npc_velocity', 'npc_yaw',
                    'leaderboard_success', 'leaderboard_entry_status',
                    'leaderboard_status', 'leaderboard_route_score',
                    'leaderboard_failure_reason', 'simulation_exit_code',
                    'valid_result', 'invalid_reason'
                ]
                
                # Add scenario and candidate parameter columns dynamically.
                scenario_fieldnames = []
                for key in ['scenario_name', 'scenario_type']:
                    if key in self.scenario_parameters or any(key in result for result in self.experiment_results):
                        scenario_fieldnames.append(key)

                ordered_param_fields = [
                    f"param_{param_name}"
                    for param_name in getattr(self, "_param_names", [])
                ]
                result_param_fields = sorted(
                    key
                    for result in self.experiment_results
                    for key in result
                    if key.startswith("param_")
                )
                scenario_param_fields = sorted(
                    key
                    for key in self.scenario_parameters
                    if key.startswith("param_")
                )
                for key in ordered_param_fields + scenario_param_fields + result_param_fields:
                    if key not in scenario_fieldnames:
                        scenario_fieldnames.append(key)

                for key in sorted(self.scenario_parameters.keys()):
                    if key not in ['scenario_name', 'scenario_type'] and not key.startswith("param_"):
                        scenario_fieldnames.append(key)
                
                # Combine all fieldnames
                fieldnames = base_fieldnames + scenario_fieldnames
                
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                
                for result in self.experiment_results:
                    writer.writerow({key: result.get(key) for key in fieldnames})
            
            self.logger.info(f"Experiment results saved to: {csv_file}")
            
            # Print summary statistics including scenario info
            total_runs = len(self.experiment_results)
            valid_runs = sum(1 for r in self.experiment_results if r.get('valid_result') is True)
            collisions = sum(1 for r in self.experiment_results if r['collision_flag'] is True)
            collision_rate = (collisions / valid_runs * 100) if valid_runs > 0 else 0
            successful_runs = sum(
                1
                for r in self.experiment_results
                if r.get('valid_result') is True and r.get('collision_flag') is not True
            )
            
            self.logger.info("=" * 60)
            self.logger.info("EXPERIMENT SUMMARY:")
            self.logger.info("=" * 60)
            if self.scenario_parameters:
                self.logger.info(f"Scenario: {self.scenario_parameters.get('scenario_name', 'Unknown')}")
                self.logger.info(f"Scenario Type: {self.scenario_parameters.get('scenario_type', 'Unknown')}")
            self.logger.info(f"Total runs: {total_runs}")
            self.logger.info(f"Valid runs: {valid_runs}")
            self.logger.info(f"Collisions: {collisions}")
            self.logger.info(f"Collision rate: {collision_rate:.1f}%")
            self.logger.info(f"Successful runs: {successful_runs}")
            self.logger.info("=" * 60)
            
        except Exception as e:
            self.logger.error(f"Error saving results to CSV: {e}")
                     
    def clear_existing_logs(self):
        """Clear existing log files to prevent mixing with previous experiments."""
        self.logger.info("Clearing existing log files...")
        self._clear_runtime_result_files()
        
        # Clear other output files if needed
        patterns = ["SPEC_*", "*.npy", "*.csv", "*.npz"]
        for pattern in patterns:
            for file_path in self.script_dir.glob(pattern):
                try:
                    file_path.unlink()
                except Exception as e:
                    self.logger.debug(f"Could not remove {file_path}: {e}")

    def _runtime_result_files(self) -> List[Path]:
        """Return runtime files that must not leak across simulation runs."""
        files = []

        script_dir = getattr(self, "script_dir", None)
        if script_dir is not None:
            files.append(Path(script_dir) / "epoch_result.json")

        project_root = getattr(self, "project_root", None)
        if project_root is not None:
            files.append(
                Path(project_root)
                / "dependencies"
                / "leaderboard"
                / "results.json"
            )

        return files

    def _clear_runtime_result_files(self):
        """Clear per-run result files before processing a new simulation run."""
        for file_path in self._runtime_result_files():
            if file_path.exists():
                try:
                    file_path.unlink()
                    self.logger.debug(f"Removed stale runtime result file: {file_path}")
                except Exception as e:
                    self.logger.debug(f"Could not remove {file_path}: {e}")

    def extract_scenario_parameters(self):
        """Extract scenario parameters from the route XML for consistent CSV columns."""
        from utils.xml_utils import parse_route_scenarios
        
        scenarios_info = parse_route_scenarios(self.route_file, self.route_id, self.project_root, self.logger)
        
        # Flatten all scenario parameters into a single dict
        all_params = {}
        for scenario_name, info in scenarios_info.items():
            scenario_type = info['type']
            parameters = info['parameters']
            
            # Add scenario type and name
            all_params['scenario_name'] = scenario_name
            all_params['scenario_type'] = scenario_type
            
            # Add all parameters with prefixes to avoid conflicts
            if isinstance(parameters, dict):
                for param_name, param_value in parameters.items():
                    all_params[f'param_{param_name}'] = param_value
            
            # For now, we'll use the first non-Data_Collect scenario
            # In future, this could be enhanced to handle multiple scenarios
            break
        
        self.scenario_parameters = all_params
        return all_params
        
    def cleanup(self):
        """Cleanup all processes and restore terminal."""
        self.logger.info("Cleaning up processes...")
        self.kill_carla_processes(force=True)
        
        # Apollo-specific cleanup
        if self.agent == "apollo":
            self.logger.info("Performing Apollo-specific cleanup...")
            # Note: We don't stop the Apollo container as it may be used by other processes
            # Just ensure it's in a clean state
            
        self._restore_terminal()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Scenario Fuzzing Framework for CARLA",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Random search with Behavior Agent
  python sim_runner.py 1 --method random --iterations 20
  
  # PSO search with Apollo agent
  python sim_runner.py 1 --method pso --iterations 50 --agent apollo
  
  # GA search with custom parameters
  python sim_runner.py 2 --method ga --iterations 30 --headless
  
  # Apollo agent with custom route file
  python sim_runner.py 3 --route-file routes_custom --method pso --agent apollo
        """
    )
    
    parser.add_argument("route_id", type=str, help="ID of the route to fuzz")
    parser.add_argument("--method", type=str, default="random", 
                       choices=['random', 'pso', 'ga', 'de', 'sa', 'bo'],
                       help="Search method to use (default: random)")
    parser.add_argument("--iterations", type=int, default=10,
                       help="Number of iterations/generations (default: 10)")
    parser.add_argument("--route-file", type=str, default=None,
                       help=(
                           "Name of the route file. Defaults to default for Behavior Agent "
                           "and capco_route1_short_no_scenarios for Apollo."
                       ))
    parser.add_argument("--timeout", type=int, default=300,
                       help="Max seconds to wait for a simulation to complete (default: 300)")
    parser.add_argument("--headless", action="store_true",
                       help="Run Carla without a window")
    parser.add_argument("--seed", type=int, default=42,
                       help="Random seed for reproducibility (default: 42)")
    parser.add_argument("--restart-gap", type=int, default=5,
                       help="Number of runs before restarting Carla (default: 5)")
    parser.add_argument("--reward-function", type=str, default="ttc",
                       help="Reward function to use for optimization. "
                            "Available: collision, distance, safety_margin, ttc, ttc_div_dist, weighted_multi, custom (default: ttc)")
    parser.add_argument("--reward-config-json", type=str, default=None,
                       help="JSON object with reward-function numeric parameters.")
    parser.add_argument("--custom-reward-formula", type=str, default=None,
                       help="Arithmetic formula used when --reward-function custom is selected.")
    parser.add_argument("--agent", type=str, default="ba", choices=['ba', 'apollo'],
                       help="Agent type to use: 'ba' for Behavior Agent, 'apollo' for Apollo (default: ba)")
    parser.add_argument("--output-dir", type=str, default=None,
                       help="Optional output directory. Defaults to output/fuzzing_<route>_<id>_<method>_<timestamp>.")
    parser.add_argument("--no-video", action="store_true",
                       help="Disable per-experiment simulation.mp4 capture.")
    parser.add_argument("--video-frame-stride", type=int, default=5,
                       help="Capture one video frame per N CARLA camera frames (default: 5).")
    parser.add_argument("--video-fps", type=int, default=10,
                       help="Frame rate for generated simulation.mp4 (default: 10).")
    
    # PSO parameters
    parser.add_argument("--pso-pop-size", type=int, default=20,
                       help="PSO population size (default: 20)")
    parser.add_argument("--pso-w", type=float, default=0.8,
                       help="PSO inertia weight (default: 0.8)")
    parser.add_argument("--pso-c1", type=float, default=0.5,
                       help="PSO cognitive parameter (default: 0.5)")
    parser.add_argument("--pso-c2", type=float, default=0.5,
                       help="PSO social parameter (default: 0.5)")
    
    # GA parameters
    parser.add_argument("--ga-pop-size", type=int, default=50,
                       help="GA population size (default: 50)")
    parser.add_argument("--ga-prob-mut", type=float, default=0.1,
                       help="GA mutation probability (default: 0.1)")

    # Differential Evolution parameters
    parser.add_argument("--de-pop-size", type=int, default=20,
                       help="Differential Evolution population size (default: 20)")
    parser.add_argument("--de-mutation", type=float, default=0.8,
                       help="Differential Evolution mutation factor (default: 0.8)")
    parser.add_argument("--de-recombination", type=float, default=0.7,
                       help="Differential Evolution crossover rate (default: 0.7)")

    # Simulated Annealing parameters
    parser.add_argument("--sa-initial-temperature", type=float, default=5.0,
                       help="Simulated Annealing initial temperature (default: 5.0)")
    parser.add_argument("--sa-cooling-rate", type=float, default=0.85,
                       help="Simulated Annealing geometric cooling rate (default: 0.85)")
    parser.add_argument("--sa-step-scale", type=float, default=0.2,
                       help="Simulated Annealing proposal step scale (default: 0.2)")

    # Bayesian Optimization parameters
    parser.add_argument("--bo-initial-samples", type=int, default=3,
                       help="Bayesian Optimization random warm-up evaluations (default: 3)")
    parser.add_argument("--bo-candidate-pool", type=int, default=64,
                       help="Bayesian Optimization candidate pool size (default: 64)")
    parser.add_argument("--bo-exploration", type=float, default=1.0,
                       help="Bayesian Optimization exploration weight (default: 1.0)")
    
    args = parser.parse_args()
    args.route_file = resolve_default_route_file(args.agent, args.route_file)
    
    # Validate arguments
    if args.iterations <= 0:
        print("Error: iterations must be positive")
        sys.exit(1)
        
    if args.timeout <= 0:
        print("Error: timeout must be positive")
        sys.exit(1)
    
    # Check SKO availability for PSO/GA
    if args.method in ['pso', 'ga'] and not SKO_AVAILABLE:
        print(f"Error: {args.method} requires scikit-opt library.")
        print("Install with: pip install scikit-opt")
        sys.exit(1)
    
    reward_config = {}
    if args.reward_config_json:
        try:
            parsed_reward_config = json.loads(args.reward_config_json)
            if not isinstance(parsed_reward_config, dict):
                raise ValueError("reward config must be a JSON object")
            reward_config = parsed_reward_config
        except ValueError as e:
            print(f"Error: invalid --reward-config-json: {e}")
            sys.exit(1)

    # Validate reward function
    try:
        if args.reward_function == "custom":
            validate_custom_reward_formula(args.custom_reward_formula or "")
        else:
            RewardRegistry.get_function(args.reward_function)
    except ValueError as e:
        available_functions = RewardRegistry.list_functions() + ["custom"]
        print(f"Error: {e}")
        print(f"Available reward functions: {available_functions}")
        sys.exit(1)
    
    # Create and run fuzzer
    fuzzer = ScenarioFuzzer(
        route_id=args.route_id,
        search_method=args.method,
        num_iterations=args.iterations,
        route_file=args.route_file,
        timeout_seconds=args.timeout,
        headless=args.headless,
        random_seed=args.seed,
        restart_gap=args.restart_gap,
        reward_function=args.reward_function,
        agent=args.agent,
        output_directory=args.output_dir,
        record_video=not args.no_video,
        video_frame_stride=args.video_frame_stride,
        video_fps=args.video_fps,
        # PSO parameters
        pso_pop_size=getattr(args, 'pso_pop_size', 20),
        pso_w=getattr(args, 'pso_w', 0.8),
        pso_c1=getattr(args, 'pso_c1', 0.5),
        pso_c2=getattr(args, 'pso_c2', 0.5),
        # GA parameters
        ga_pop_size=getattr(args, 'ga_pop_size', 50),
        ga_prob_mut=getattr(args, 'ga_prob_mut', 0.1),
        # DE parameters
        de_pop_size=getattr(args, 'de_pop_size', 20),
        de_mutation=getattr(args, 'de_mutation', 0.8),
        de_recombination=getattr(args, 'de_recombination', 0.7),
        # SA parameters
        sa_initial_temperature=getattr(args, 'sa_initial_temperature', 5.0),
        sa_cooling_rate=getattr(args, 'sa_cooling_rate', 0.85),
        sa_step_scale=getattr(args, 'sa_step_scale', 0.2),
        # BO parameters
        bo_initial_samples=getattr(args, 'bo_initial_samples', 3),
        bo_candidate_pool=getattr(args, 'bo_candidate_pool', 64),
        bo_exploration=getattr(args, 'bo_exploration', 1.0),
        reward_config=reward_config,
        custom_reward_formula=args.custom_reward_formula,
    )
    
    try:
        best_params, best_reward = fuzzer.run_search()
        
        print(f"\n🎯 FUZZING COMPLETED!")
        print(f"Method: {args.method}")
        print(f"Best reward: {best_reward:.3f}")
        best_parameters = dict(zip(fuzzer._param_names, best_params)) if best_params is not None else 'None'
        print(f"Best parameters: {best_parameters}")
        print(f"Collision found: {'Yes' if best_reward == 0.0 else 'No'}")
        print(f"Results saved to: {fuzzer.output_dir}")
        
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        fuzzer.cleanup()
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        fuzzer.cleanup()
        sys.exit(1)


if __name__ == "__main__":
    main()
