from __future__ import annotations

import numpy as np

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM
from src.utils.math_utils import symmetric_positive_semidefinite


class ECMUKF:
    def __init__(
        self,
        model: SecondOrderECM,
        ocv_lookup: OCVLookupTable,
        initial_state: ECMState,
        initial_covariance: np.ndarray,
        process_noise: np.ndarray,
        measurement_noise_var: float,
        alpha: float = 1e-2,
        beta: float = 2.0,
        kappa: float = 0.0,
    ) -> None:
        self.model = model
        self.ocv_lookup = ocv_lookup
        self.state = initial_state
        self.covariance = np.array(initial_covariance, dtype=float)
        self.process_noise = np.array(process_noise, dtype=float)
        self.measurement_noise_var = float(measurement_noise_var)
        self.n = 3
        self.alpha = alpha
        self.beta = beta
        self.kappa = kappa
        self.lambda_ = alpha**2 * (self.n + kappa) - self.n
        self.mean_weights, self.cov_weights = self._weights()
        self.predicted_sigma_points = np.zeros((2 * self.n + 1, self.n), dtype=float)

    def _weights(self) -> tuple[np.ndarray, np.ndarray]:
        mean_weights = np.full(2 * self.n + 1, 1.0 / (2.0 * (self.n + self.lambda_)))
        cov_weights = mean_weights.copy()
        mean_weights[0] = self.lambda_ / (self.n + self.lambda_)
        cov_weights[0] = mean_weights[0] + (1.0 - self.alpha**2 + self.beta)
        return mean_weights, cov_weights

    def _sigma_points(self) -> np.ndarray:
        mean = self.state.as_vector()
        covariance = symmetric_positive_semidefinite(self.covariance)
        chol = np.linalg.cholesky((self.n + self.lambda_) * covariance)
        sigma_points = [mean]
        for idx in range(self.n):
            sigma_points.append(mean + chol[:, idx])
            sigma_points.append(mean - chol[:, idx])
        return np.array(sigma_points)

    def predict(self, current_a: float, dt_s: float) -> ECMState:
        sigma_points = self._sigma_points()
        propagated = []
        for sigma in sigma_points:
            propagated.append(self.model.step(ECMState.from_vector(sigma), current_a, dt_s).as_vector())
        self.predicted_sigma_points = np.array(propagated)
        mean = np.sum(self.predicted_sigma_points * self.mean_weights[:, None], axis=0)
        covariance = np.zeros((self.n, self.n), dtype=float)
        for idx, sigma in enumerate(self.predicted_sigma_points):
            diff = sigma - mean
            covariance += self.cov_weights[idx] * np.outer(diff, diff)
        self.state = ECMState.from_vector(mean)
        self.covariance = covariance + self.process_noise
        return self.state

    def update(self, measured_voltage_v: float, current_a: float, temperature_k: float = 298.15) -> ECMState:
        predicted_measurements = np.zeros(len(self.predicted_sigma_points), dtype=float)
        state_mean = self.state.as_vector()
        for idx, sigma in enumerate(self.predicted_sigma_points):
            sigma_state = ECMState.from_vector(sigma)
            ocv_v = self.ocv_lookup.voltage(sigma_state.soc, temperature_k)
            predicted_measurements[idx] = self.model.terminal_voltage(sigma_state, current_a, ocv_v)

        y_mean = float(np.sum(predicted_measurements * self.mean_weights))
        s_yy = self.measurement_noise_var
        p_xy = np.zeros((self.n, 1), dtype=float)
        for idx, sigma in enumerate(self.predicted_sigma_points):
            y_diff = predicted_measurements[idx] - y_mean
            x_diff = (sigma - state_mean)[:, None]
            s_yy += self.cov_weights[idx] * y_diff * y_diff
            p_xy += self.cov_weights[idx] * x_diff * y_diff

        kalman_gain = p_xy / s_yy
        updated_mean = state_mean + kalman_gain[:, 0] * (measured_voltage_v - y_mean)
        updated_cov = self.covariance - kalman_gain @ np.array([[s_yy]]) @ kalman_gain.T
        self.state = ECMState.from_vector(updated_mean)
        self.covariance = updated_cov
        return self.state
