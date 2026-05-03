from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from src.utils.math_utils import clamp, safe_exp_decay


@dataclass
class ECMParameters:
    r0_ohm: float
    r1_ohm: float
    r2_ohm: float
    c1_f: float
    c2_f: float
    capacity_ah: float
    coulombic_efficiency: float = 1.0


@dataclass
class ECMState:
    soc: float
    v1_v: float = 0.0
    v2_v: float = 0.0

    def as_vector(self) -> np.ndarray:
        return np.array([self.soc, self.v1_v, self.v2_v], dtype=float)

    @classmethod
    def from_vector(cls, vector: np.ndarray) -> "ECMState":
        return cls(soc=float(vector[0]), v1_v=float(vector[1]), v2_v=float(vector[2]))


class SecondOrderECM:
    def __init__(self, params: ECMParameters) -> None:
        self.params = params

    @property
    def tau1_s(self) -> float:
        return self.params.r1_ohm * self.params.c1_f

    @property
    def tau2_s(self) -> float:
        return self.params.r2_ohm * self.params.c2_f

    def terminal_voltage(
        self,
        state: ECMState,
        current_a: float,
        ocv_v: float,
        r0_override_ohm: float | None = None,
    ) -> float:
        r0_ohm = self.params.r0_ohm if r0_override_ohm is None else float(r0_override_ohm)
        return float(ocv_v - current_a * r0_ohm - state.v1_v - state.v2_v)

    def horizon_steps(self, dt_s: float, horizon_s: float) -> int:
        return max(1, int(math.ceil(horizon_s / max(dt_s, 1e-12))))

    def horizon_duration(self, dt_s: float, horizon_s: float) -> float:
        return self.horizon_steps(dt_s, horizon_s) * dt_s

    def state_after_constant_current(self, state: ECMState, current_a: float, dt_s: float, horizon_s: float) -> ECMState:
        duration_s = self.horizon_duration(dt_s, horizon_s)
        alpha1 = safe_exp_decay(duration_s, self.tau1_s)
        alpha2 = safe_exp_decay(duration_s, self.tau2_s)
        soc_next = clamp(
            state.soc - self.params.coulombic_efficiency * duration_s * current_a / (self.params.capacity_ah * 3600.0),
            0.0,
            1.0,
        )
        v1_next = alpha1 * state.v1_v + self.params.r1_ohm * (1.0 - alpha1) * current_a
        v2_next = alpha2 * state.v2_v + self.params.r2_ohm * (1.0 - alpha2) * current_a
        return ECMState(soc=soc_next, v1_v=float(v1_next), v2_v=float(v2_next))

    def effective_resistance(
        self,
        ocv_slope_v_per_soc: float,
        dt_s: float,
        horizon_s: float,
        r0_override_ohm: float | None = None,
    ) -> float:
        duration_s = self.horizon_duration(dt_s, horizon_s)
        alpha1 = safe_exp_decay(duration_s, self.tau1_s)
        alpha2 = safe_exp_decay(duration_s, self.tau2_s)
        soc_gain = self.params.coulombic_efficiency * duration_s / (self.params.capacity_ah * 3600.0)
        r0_ohm = self.params.r0_ohm if r0_override_ohm is None else float(r0_override_ohm)
        return float(
            r0_ohm
            + self.params.r1_ohm * (1.0 - alpha1)
            + self.params.r2_ohm * (1.0 - alpha2)
            + ocv_slope_v_per_soc * soc_gain
        )

    def terminal_voltage_derivative_wrt_current(
        self,
        ocv_slope_v_per_soc: float,
        dt_s: float,
        horizon_s: float,
        r0_override_ohm: float | None = None,
    ) -> float:
        return float(-self.effective_resistance(ocv_slope_v_per_soc, dt_s, horizon_s, r0_override_ohm=r0_override_ohm))

    def step(self, state: ECMState, current_a: float, dt_s: float) -> ECMState:
        alpha1 = safe_exp_decay(dt_s, self.tau1_s)
        alpha2 = safe_exp_decay(dt_s, self.tau2_s)
        soc_next = clamp(
            state.soc - self.params.coulombic_efficiency * dt_s * current_a / (self.params.capacity_ah * 3600.0),
            0.0,
            1.0,
        )
        v1_next = alpha1 * state.v1_v + self.params.r1_ohm * (1.0 - alpha1) * current_a
        v2_next = alpha2 * state.v2_v + self.params.r2_ohm * (1.0 - alpha2) * current_a
        return ECMState(soc=soc_next, v1_v=float(v1_next), v2_v=float(v2_next))

    def state_transition_matrix(self, dt_s: float) -> np.ndarray:
        return np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, safe_exp_decay(dt_s, self.tau1_s), 0.0],
                [0.0, 0.0, safe_exp_decay(dt_s, self.tau2_s)],
            ],
            dtype=float,
        )

    def control_vector(self, dt_s: float) -> np.ndarray:
        alpha1 = safe_exp_decay(dt_s, self.tau1_s)
        alpha2 = safe_exp_decay(dt_s, self.tau2_s)
        return np.array(
            [
                -self.params.coulombic_efficiency * dt_s / (self.params.capacity_ah * 3600.0),
                self.params.r1_ohm * (1.0 - alpha1),
                self.params.r2_ohm * (1.0 - alpha2),
            ],
            dtype=float,
        )
