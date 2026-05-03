from __future__ import annotations

import math

import numpy as np


def clamp(value: float, lower: float, upper: float) -> float:
    return float(min(max(value, lower), upper))


def safe_exp_decay(dt: float, tau: float, eps: float = 1e-12) -> float:
    return float(math.exp(-dt / max(tau, eps)))


def symmetric_positive_semidefinite(matrix: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    matrix = 0.5 * (matrix + matrix.T)
    eigenvalues, eigenvectors = np.linalg.eigh(matrix)
    eigenvalues = np.clip(eigenvalues, eps, None)
    return eigenvectors @ np.diag(eigenvalues) @ eigenvectors.T
