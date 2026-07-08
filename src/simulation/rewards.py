"""
Reward Functions for Scenario Fuzzing

This module provides a flexible framework for defining reward functions used in
scenario-based fuzzing. All reward functions should be designed for minimization
(lower values are better).

Usage:
    from rewards import RewardRegistry
    
    # Get available reward functions
    available = RewardRegistry.list_functions()
    
    # Get a specific reward function
    reward_func = RewardRegistry.get_function('ttc')
    
    # Calculate reward
    reward = reward_func(result_data)

Adding New Reward Functions:
    @RewardRegistry.register('your_function_name')
    def your_reward_function(result: Dict) -> float:
        # Your implementation here
        # Return lower values for better scenarios
        pass
"""

from typing import Dict, Callable, List, Any, Set
import ast
import math
import logging

logger = logging.getLogger(__name__)

CUSTOM_REWARD_VARIABLES: Set[str] = {
    "collision_flag",
    "min_ttc",
    "distance",
    "ego_velocity",
    "npc_velocity",
    "simulation_exit_code",
    "valid_result",
    "run_number",
}

_ALLOWED_FUNCTIONS = {
    "abs": abs,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "log": math.log,
    "exp": math.exp,
    "clamp": lambda value, lower, upper: max(lower, min(upper, value)),
}

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.Mod,
    ast.UAdd,
    ast.USub,
)


class _FormulaValidator(ast.NodeVisitor):
    def __init__(self):
        self.node_count = 0

    def generic_visit(self, node):
        self.node_count += 1
        if self.node_count > 100:
            raise ValueError("Custom reward formula is too complex")
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise ValueError(f"Unsupported expression element: {type(node).__name__}")
        super().generic_visit(node)

    def visit_Name(self, node: ast.Name):
        if node.id not in CUSTOM_REWARD_VARIABLES and node.id not in _ALLOWED_FUNCTIONS:
            raise ValueError(f"Unknown reward variable or function: {node.id}")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCTIONS:
            raise ValueError("Only allowlisted functions can be called")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in reward formulas")
        arg_count = len(node.args)
        if node.func.id in {"abs", "sqrt", "log", "exp"} and arg_count != 1:
            raise ValueError(f"{node.func.id}() expects exactly one argument")
        if node.func.id in {"min", "max"} and arg_count < 1:
            raise ValueError(f"{node.func.id}() expects at least one argument")
        if node.func.id == "clamp" and arg_count != 3:
            raise ValueError("clamp() expects exactly three arguments")
        self.generic_visit(node)


def validate_custom_reward_formula(formula: str) -> ast.Expression:
    """Validate and parse a user reward formula without executing it."""
    if not formula or not formula.strip():
        raise ValueError("Custom reward formula is required")
    if len(formula) > 500:
        raise ValueError("Custom reward formula is too long")

    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Invalid custom reward formula: {e.msg}") from e

    _FormulaValidator().visit(tree)
    _validate_static_formula_operations(tree)
    return tree


def _contains_reward_variable(node: ast.AST) -> bool:
    return any(isinstance(child, ast.Name) and child.id in CUSTOM_REWARD_VARIABLES for child in ast.walk(node))


def _constant_value(node: ast.AST) -> float:
    return _eval_formula_node(node, {})


def _validate_static_formula_operations(tree: ast.Expression) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, (ast.Div, ast.Mod)) and not _contains_reward_variable(node.right):
                if _constant_value(node.right) == 0:
                    raise ValueError("Custom reward formula divides or modulo by zero")
            if isinstance(node.op, ast.Pow) and not _contains_reward_variable(node.right):
                if abs(_constant_value(node.right)) > 10:
                    raise ValueError("Custom reward exponent is too large")
        elif isinstance(node, ast.Call) and not _contains_reward_variable(node):
            try:
                value = _constant_value(node)
            except Exception as e:
                raise ValueError(f"Invalid constant reward expression: {e}") from e
            if not math.isfinite(value):
                raise ValueError("Custom reward formula produced a non-finite constant")


def _numeric_variable_value(result: Dict[str, Any], name: str) -> float:
    value = result.get(name, 0.0)
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if value is None:
        return 0.0
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(numeric):
        return 0.0
    return numeric


def _eval_formula_node(node: ast.AST, variables: Dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_formula_node(node.body, variables)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return 1.0 if node.value else 0.0
        if not isinstance(node.value, (int, float)):
            raise ValueError("Only numeric constants are allowed in reward formulas")
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in variables:
            return variables[node.id]
        raise ValueError(f"Formula function {node.id} cannot be used as a value")
    if isinstance(node, ast.UnaryOp):
        operand = _eval_formula_node(node.operand, variables)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
        raise ValueError("Unsupported unary operator")
    if isinstance(node, ast.BinOp):
        left = _eval_formula_node(node.left, variables)
        right = _eval_formula_node(node.right, variables)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ValueError("Custom reward formula divided by zero")
            return left / right
        if isinstance(node.op, ast.Pow):
            if abs(right) > 10:
                raise ValueError("Custom reward exponent is too large")
            return left ** right
        if isinstance(node.op, ast.Mod):
            if right == 0:
                raise ValueError("Custom reward formula modulo by zero")
            return left % right
        raise ValueError("Unsupported binary operator")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCTIONS:
            raise ValueError("Only allowlisted functions can be called")
        args = [_eval_formula_node(arg, variables) for arg in node.args]
        return float(_ALLOWED_FUNCTIONS[node.func.id](*args))
    raise ValueError(f"Unsupported expression element: {type(node).__name__}")


def compile_custom_reward_formula(formula: str) -> Callable[[Dict[str, Any]], float]:
    """Compile a validated arithmetic reward formula into a callable."""
    tree = validate_custom_reward_formula(formula)

    def reward_fn(result: Dict[str, Any]) -> float:
        variables = {
            name: _numeric_variable_value(result, name)
            for name in CUSTOM_REWARD_VARIABLES
        }
        value = _eval_formula_node(tree, variables)
        if not math.isfinite(value):
            raise ValueError("Custom reward formula produced a non-finite value")
        return float(value)

    return reward_fn


def evaluate_custom_reward_formula(formula: str, result: Dict[str, Any]) -> float:
    """Evaluate a validated custom reward formula for a result row."""
    return compile_custom_reward_formula(formula)(result)


class RewardRegistry:
    """Registry for reward functions with automatic discovery and validation."""
    
    _functions: Dict[str, Callable[[Dict], float]] = {}
    
    @classmethod
    def register(cls, name: str):
        """Decorator to register a reward function."""
        def decorator(func: Callable[[Dict], float]):
            if name in cls._functions:
                logger.warning(f"Overwriting existing reward function: {name}")
            cls._functions[name] = func
            logger.debug(f"Registered reward function: {name}")
            return func
        return decorator
    
    @classmethod
    def get_function(cls, name: str) -> Callable[[Dict], float]:
        """Get a reward function by name."""
        if name not in cls._functions:
            available = cls.list_functions()
            raise ValueError(f"Unknown reward function: '{name}'. Available: {available}")
        return cls._functions[name]
    
    @classmethod
    def list_functions(cls) -> List[str]:
        """List all available reward function names."""
        return sorted(cls._functions.keys())
    
    @classmethod
    def validate_function(cls, name: str, test_data: Dict) -> bool:
        """Validate that a reward function works with test data."""
        try:
            func = cls.get_function(name)
            result = func(test_data)
            return isinstance(result, (int, float)) and not math.isnan(result)
        except Exception as e:
            logger.error(f"Reward function '{name}' failed validation: {e}")
            return False


# ============================================================================
# Core Reward Functions
# ============================================================================

@RewardRegistry.register('ttc')
def time_to_collision_reward(result: Dict) -> float:
    """
    Time-to-collision based reward (default behavior).
    
    Returns:
        0.0 if collision occurs (best possible)
        min_ttc if no collision (lower TTC = better)
        1000.0 for invalid results (penalty)
    """
    collision_flag = result.get('collision_flag', False)
    min_ttc = result.get('min_ttc', None)
    
    if collision_flag:
        return 0.0  # Best possible - collision found
    elif min_ttc is not None and min_ttc > 0:
        return min_ttc  # Lower TTC is better
    else:
        return 1000.0  # Penalty for invalid results


@RewardRegistry.register('collision')
def collision_only_reward(result: Dict) -> float:
    """
    Binary collision reward - only cares about collision occurrence.
    
    Returns:
        0.0 if collision occurs
        1.0 if no collision
    """
    collision_flag = result.get('collision_flag', False)
    return 0.0 if collision_flag else 1.0


@RewardRegistry.register('distance')
def distance_reward(result: Dict) -> float:
    """
    Distance-based reward - prioritizes closer encounters.
    
    Returns:
        0.0 if collision occurs
        distance value if no collision (lower = better)
        1000.0 for invalid results
    """
    collision_flag = result.get('collision_flag', False)
    distance = result.get('distance', None)
    
    if collision_flag:
        return 0.0  # Best possible
    elif distance is not None and distance > 0:
        return distance  # Lower distance is better
    else:
        return 1000.0  # Penalty


@RewardRegistry.register('ttc_div_dist')
def ttc_distance_ratio_reward(result: Dict) -> float:
    """
    Combined TTC and distance reward using ratio.
    
    Balances both time-to-collision and distance for more nuanced evaluation.
    
    Returns:
        0.0 if collision occurs
        ttc/distance ratio if both available (lower = better)
        Individual metric if only one available
        1000.0 for invalid results
    """
    collision_flag = result.get('collision_flag', False)
    min_ttc = result.get('min_ttc', None)
    distance = result.get('distance', None)
    
    if collision_flag:
        return 0.0  # Best possible
    
    # Use ratio if both metrics available
    if min_ttc is not None and distance is not None and min_ttc > 0 and distance > 0:
        return min_ttc / distance  # Lower ratio = better (close + fast approach)
    
    # Fall back to individual metrics
    elif min_ttc is not None and min_ttc > 0:
        return min_ttc
    elif distance is not None and distance > 0:
        return distance
    else:
        return 1000.0  # Penalty


# ============================================================================
# Advanced Reward Functions
# ============================================================================

@RewardRegistry.register('weighted_multi')
def weighted_multi_objective_reward(result: Dict) -> float:
    """
    Multi-objective reward combining multiple factors with weights.
    
    Combines TTC, distance, and velocity considerations.
    """
    collision_flag = result.get('collision_flag', False)
    
    if collision_flag:
        return 0.0  # Best possible
    
    min_ttc = result.get('min_ttc', None)
    distance = result.get('distance', None)
    ego_velocity = result.get('ego_velocity', None)
    reward_config = result.get("reward_config") or {}
    ttc_weight = float(reward_config.get("ttc_weight", 0.5))
    distance_weight = float(reward_config.get("distance_weight", 0.3))
    velocity_weight = float(reward_config.get("velocity_weight", 0.2))
    
    components = []
    
    if min_ttc is not None and min_ttc > 0:
        components.append(min_ttc * ttc_weight)
    
    if distance is not None and distance > 0:
        components.append(distance * distance_weight)
    
    if ego_velocity is not None and ego_velocity > 0:
        components.append((1.0 / (ego_velocity + 1.0)) * velocity_weight)
    
    if not components:
        return 1000.0
    return sum(components)


@RewardRegistry.register('safety_margin')
def safety_margin_reward(result: Dict) -> float:
    """
    Safety margin based reward considering both spatial and temporal safety.
    
    Uses a safety metric that combines distance and time considerations.
    """
    collision_flag = result.get('collision_flag', False)
    
    if collision_flag:
        return 0.0  # Best possible
    
    min_ttc = result.get('min_ttc', None)
    distance = result.get('distance', None)
    
    # Safety margin calculation
    if min_ttc is not None and distance is not None and min_ttc > 0 and distance > 0:
        # Safety margin as minimum of normalized TTC and distance
        # Normalize by typical values: TTC ~5s, distance ~50m
        normalized_ttc = min_ttc / 5.0
        normalized_distance = distance / 50.0
        safety_margin = min(normalized_ttc, normalized_distance)
        return 1.0 / (safety_margin + 0.1)  # Lower safety margin = higher risk = lower reward
    
    # Fall back to available metrics
    elif min_ttc is not None and min_ttc > 0:
        return min_ttc
    elif distance is not None and distance > 0:
        return distance
    else:
        return 1000.0  # Penalty


# ============================================================================
# Utility Functions
# ============================================================================

def validate_all_functions():
    """Validate all registered reward functions with test data."""
    test_data = {
        'collision_flag': False,
        'min_ttc': 2.5,
        'distance': 15.0,
        'ego_velocity': 10.0,
        'npc_velocity': 8.0,
        'run_number': 1
    }
    
    print("Validating reward functions:")
    for name in RewardRegistry.list_functions():
        is_valid = RewardRegistry.validate_function(name, test_data)
        status = "✅" if is_valid else "❌"
        print(f"  {status} {name}")
    
    return all(RewardRegistry.validate_function(name, test_data) 
              for name in RewardRegistry.list_functions())


def get_function_descriptions() -> Dict[str, str]:
    """Get descriptions of all available reward functions."""
    descriptions = {}
    for name in RewardRegistry.list_functions():
        func = RewardRegistry.get_function(name)
        # Extract first line of docstring as description
        if func.__doc__:
            description = func.__doc__.strip().split('\n')[0]
            descriptions[name] = description
        else:
            descriptions[name] = "No description available"
    return descriptions


if __name__ == "__main__":
    # Demo and validation
    print("Available Reward Functions:")
    descriptions = get_function_descriptions()
    for name, desc in descriptions.items():
        print(f"  {name}: {desc}")
    
    print(f"\nValidation Results:")
    validate_all_functions()
