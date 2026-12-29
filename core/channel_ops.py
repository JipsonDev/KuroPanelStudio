"""Per-pixel reductions over the colour axis.

NumPy reduces a three-element last axis with one inner loop per pixel, some
thirty times slower than combining the three planes. Results are identical.
"""
from __future__ import annotations

import numpy as np


def _combine(operation, values: np.ndarray) -> np.ndarray:
    result = values[..., 0]
    for channel in range(1, values.shape[-1]):
        result = operation(result, values[..., channel])
    return result


def channels_max(values: np.ndarray) -> np.ndarray:
    return _combine(np.maximum, values)


def channels_min(values: np.ndarray) -> np.ndarray:
    return _combine(np.minimum, values)


def channels_norm(values: np.ndarray) -> np.ndarray:
    """Same as ``np.linalg.norm(values, axis=2)``."""
    return np.sqrt(_combine(np.add, values * values))
