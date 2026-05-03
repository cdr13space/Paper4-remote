from __future__ import annotations

import numpy as np

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM


class ECMEKF:
    def __init__(
        self,
        model: SecondOrderECM,
        ocv_lookup: OCVLookupTable,
        initial_state: ECMState,
        initial_covariance: np.ndarray,
        process_noise: np.ndarray,
        measurement_noise_var: float,
    ) -> None:
        self.model = model
        self.ocv_lookup = ocv_lookup
        self.state = initial_state
        self.covariance = np.array(initial_covariance, dtype=float)
        self.process_noise = np.array(process_noise, dtype=float)
        self.measurement_noise_var = float(measurement_noise_var)

    def _clip_state(self) -> None:
        self.state.soc = float(np.clip(self.state.soc, 0.0, 1.0))

    def predict(self, current_a: float, dt_s: float) -> ECMState:
        transition = self.model.state_transition_matrix(dt_s)
        control = self.model.control_vector(dt_s)
        next_vector = transition @ self.state.as_vector() + control * current_a
        self.state = ECMState.from_vector(next_vector)
        self._clip_state()
        self.covariance = transition @ self.covariance @ transition.T + self.process_noise
        return self.state

    def update(self, measured_voltage_v: float, current_a: float, temperature_k: float = 298.15) -> ECMState:
        state_vector = self.state.as_vector()
        docv_dsoc = self.ocv_lookup.slope(self.state.soc, temperature_k)
        measurement_jacobian = np.array([[docv_dsoc, -1.0, -1.0]], dtype=float)
        ocv_v = self.ocv_lookup.voltage(self.state.soc, temperature_k)
        predicted_voltage = self.model.terminal_voltage(self.state, current_a, ocv_v)
        innovation = float(measured_voltage_v - predicted_voltage)

        residual_cov = measurement_jacobian @ self.covariance @ measurement_jacobian.T + self.measurement_noise_var
        kalman_gain = self.covariance @ measurement_jacobian.T / residual_cov[0, 0]
        updated_vector = state_vector + kalman_gain[:, 0] * innovation
        updated_covariance = (np.eye(3) - kalman_gain @ measurement_jacobian) @ self.covariance

        self.state = ECMState.from_vector(updated_vector)
        self.covariance = updated_covariance
        self._clip_state()
        return self.state

    def update_soc_measurement(self, measured_soc: float, measurement_noise_var: float) -> ECMState:
        state_vector = self.state.as_vector()
        measurement_jacobian = np.array([[1.0, 0.0, 0.0]], dtype=float)
        innovation = float(measured_soc - self.state.soc)
        residual_cov = measurement_jacobian @ self.covariance @ measurement_jacobian.T + float(measurement_noise_var)
        kalman_gain = self.covariance @ measurement_jacobian.T / residual_cov[0, 0]
        updated_vector = state_vector + kalman_gain[:, 0] * innovation
        updated_covariance = (np.eye(3) - kalman_gain @ measurement_jacobian) @ self.covariance

        self.state = ECMState.from_vector(updated_vector)
        self.covariance = updated_covariance
        self._clip_state()
        return self.state
