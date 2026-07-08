import sys
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def test_utils_package_does_not_require_yaml_for_common_import():
    from src.utils.common import get_segmented_value

    assert get_segmented_value(7, [0, 5, 10]) == 5


def test_db_helper_provides_optional_null_database():
    from src.utils.db_helper import DBHelper

    db = DBHelper().get_db()
    collection = db["aba_hsr"]

    assert collection.count_documents({}) == 0
    assert collection.insert_one({"ok": True}).inserted_id is not None


def test_spec_and_coax_configs_expose_expected_defaults():
    from src.configs.environment_configurations import COAXConfig, SPECConfig

    spec = SPECConfig(lx=10)
    coax = COAXConfig(gap_control=10, steering_sample_range=(-1.0, 1.0))

    assert spec.lx == 10
    assert spec.n_rad > 0
    assert spec.n_ring > 0
    assert spec.ttr_segments
    assert coax.gap_control == 10
    assert coax.steering_sample_range == (-1.0, 1.0)
    assert coax.npc_num


def test_coax_model_helpers_are_importable():
    from src.coax.models.model import get_CNN_model, process_obs_norm

    obs = np.zeros((11, 9))
    normalized = process_obs_norm(obs)
    model = get_CNN_model(3)

    assert normalized.shape == obs.shape
    assert hasattr(model, "forward")
