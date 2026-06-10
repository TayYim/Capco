import math
import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "simulation"))

from rewards import (  # noqa: E402
    CUSTOM_REWARD_VARIABLES,
    compile_custom_reward_formula,
    evaluate_custom_reward_formula,
    validate_custom_reward_formula,
    weighted_multi_objective_reward,
)


def test_custom_reward_formula_uses_allowlisted_experiment_variables():
    result = {
        "collision_flag": False,
        "min_ttc": 2.0,
        "distance": 10.0,
        "ego_velocity": 4.0,
        "valid_result": True,
    }

    reward = evaluate_custom_reward_formula(
        "min_ttc + distance * 0.1 - collision_flag * 10 + abs(ego_velocity - 5)",
        result,
    )

    assert reward == 4.0
    assert {"collision_flag", "min_ttc", "distance", "ego_velocity"}.issubset(
        CUSTOM_REWARD_VARIABLES
    )


@pytest.mark.parametrize(
    "formula",
    [
        "__import__('os').system('echo unsafe')",
        "open('/tmp/unsafe', 'w')",
        "math.sqrt(distance)",
        "distance.__class__",
        "distance / 0",
        "sqrt(-1)",
        "min()",
        "exp(1000)",
    ],
)
def test_custom_reward_formula_rejects_unsafe_expressions(formula):
    with pytest.raises(ValueError):
        validate_custom_reward_formula(formula)


def test_custom_reward_formula_rejects_non_finite_results():
    reward_fn = compile_custom_reward_formula("distance / (collision_flag - 1)")

    with pytest.raises(ValueError):
        reward_fn({"distance": 1.0, "collision_flag": True})


def test_weighted_multi_objective_reward_is_finite_with_partial_metrics():
    reward = weighted_multi_objective_reward({"collision_flag": False, "ego_velocity": 10.0})

    assert math.isfinite(reward)
