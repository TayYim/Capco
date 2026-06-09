"""Minimal model helpers expected by the scenario_runner COAX scenarios."""

import numpy as np


def process_obs_norm(obs):
    """Return a float32 observation array with non-finite values removed."""
    return np.nan_to_num(np.asarray(obs, dtype=np.float32), copy=False)


def get_CNN_model(num_classes: int):
    """Create a small torch module matching the expected classifier interface."""
    try:
        import torch
        from torch import nn
    except ImportError as exc:
        raise RuntimeError("torch is required for COAX model creation") from exc

    class _FallbackCNN(nn.Module):
        def __init__(self, classes: int):
            super().__init__()
            self.classes = classes

        def forward(self, x):
            batch = x.shape[0] if hasattr(x, "shape") and len(x.shape) > 0 else 1
            return torch.zeros((batch, self.classes), dtype=torch.float32, device=x.device)

    return _FallbackCNN(num_classes)
