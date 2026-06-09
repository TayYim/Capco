"""Small configuration containers for SPEC and COAX scenario integrations."""

from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class SPECConfig:
    lx: float = 10.0
    ly: float = 60.0
    n_rad: int = 4
    n_ring: int = 3
    ttr_segments: Tuple[float, ...] = (0.0, 1.0, 2.0, 3.0, 5.0, 10.0, float("inf"))


@dataclass
class COAXConfig:
    gap_control: int = 8
    steering_sample_range: Tuple[float, float] = (-0.3, 0.3)
    acceleration_sample_range: Tuple[float, float] = (-1.0, 1.0)
    max_try: int = 20
    npc_num: Tuple[int, ...] = (1, 2, 3, 4, 5)
