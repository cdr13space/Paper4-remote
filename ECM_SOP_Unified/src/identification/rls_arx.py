from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class RLSARXResult:
    theta: np.ndarray
    covariance: np.ndarray
    predicted_voltage: np.ndarray
    innovation: np.ndarray

    def to_frame(self) -> pd.DataFrame:
        columns = ["a1", "a2", "offset", "b1", "b2", "b3"]
        df = pd.DataFrame(self.theta, columns=columns)
        df["predicted_voltage_v"] = self.predicted_voltage
        df["innovation_v"] = self.innovation
        return df


def fit_rls_arx(
    voltage_v: np.ndarray,
    current_a: np.ndarray,
    forgetting_factor: float = 0.999,
    initial_theta: np.ndarray | None = None,
    initial_covariance_scale: float = 1.0,
) -> RLSARXResult:
    voltage = np.asarray(voltage_v, dtype=float)
    current = np.asarray(current_a, dtype=float)
    n_samples = len(voltage)
    if n_samples != len(current):
        raise ValueError("Voltage and current arrays must have the same length.")
    if n_samples == 0:
        raise ValueError("No samples were provided to the RLS-ARX estimator.")

    theta = np.zeros((n_samples, 6), dtype=float)
    covariance = np.zeros((n_samples, 6, 6), dtype=float)
    predicted = np.full(n_samples, np.nan, dtype=float)
    innovation = np.full(n_samples, np.nan, dtype=float)

    if initial_theta is None:
        initial_theta = np.array([0.0, 0.0, voltage[0], -0.001, 0.0, 0.0], dtype=float)

    theta[0] = initial_theta
    covariance_matrix = np.eye(6, dtype=float) * initial_covariance_scale
    covariance[0] = covariance_matrix

    for k in range(1, n_samples):
        theta[k] = theta[k - 1]
        covariance[k] = covariance_matrix
        if k < 2:
            continue

        phi = np.array([voltage[k - 1], voltage[k - 2], 1.0, current[k], current[k - 1], current[k - 2]], dtype=float)
        predicted[k] = float(phi @ theta[k - 1])
        innovation[k] = float(voltage[k] - predicted[k])

        gain_denominator = forgetting_factor + phi @ covariance_matrix @ phi
        gain = covariance_matrix @ phi / gain_denominator
        covariance_matrix = (covariance_matrix - np.outer(gain, phi) @ covariance_matrix) / forgetting_factor
        theta[k] = theta[k - 1] + gain * innovation[k]
        covariance[k] = covariance_matrix

    return RLSARXResult(theta=theta, covariance=covariance, predicted_voltage=predicted, innovation=innovation)
