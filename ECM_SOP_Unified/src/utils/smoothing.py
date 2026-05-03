from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from src.ecm_model.second_order_ecm import ECMState
from src.utils.math_utils import clamp


class RollingMedianExponentialSmoother:
    def __init__(self, window: int, alpha: float) -> None:
        self.window = max(1, int(window))
        self.alpha = float(alpha)
        self.values: deque[float] = deque(maxlen=self.window)
        self.last_output: float | None = None

    def update(
        self,
        raw_value: float,
        lower_bound: float | None = None,
        upper_bound: float | None = None,
        max_step: float | None = None,
    ) -> float:
        value = float(raw_value)
        self.values.append(value)
        median_value = float(np.median(np.array(self.values, dtype=float)))
        if self.last_output is None:
            candidate = median_value
        else:
            candidate = self.alpha * median_value + (1.0 - self.alpha) * self.last_output

        if max_step is not None and self.last_output is not None:
            candidate = clamp(candidate, self.last_output - max_step, self.last_output + max_step)
        if lower_bound is not None:
            candidate = max(candidate, float(lower_bound))
        if upper_bound is not None:
            candidate = min(candidate, float(upper_bound))

        self.last_output = float(candidate)
        return self.last_output


@dataclass
class StateSmootherOutput:
    state: ECMState
    raw_soc: float
    raw_v1_v: float
    raw_v2_v: float


class EngineeringStateSmoother:
    def __init__(
        self,
        capacity_ah: float,
        coulombic_efficiency: float,
        soc_window: int,
        soc_alpha: float,
        soc_base_max_step: float,
        soc_current_gain: float,
        polarization_window: int,
        polarization_alpha: float,
        polarization_max_step_v: float,
    ) -> None:
        self.capacity_ah = float(capacity_ah)
        self.coulombic_efficiency = float(coulombic_efficiency)
        self.soc_base_max_step = float(soc_base_max_step)
        self.soc_current_gain = float(soc_current_gain)
        self.polarization_max_step_v = float(polarization_max_step_v)
        self.soc_window = max(1, int(soc_window))
        self.soc_alpha = float(soc_alpha)
        self.soc_history: deque[float] = deque(maxlen=self.soc_window)
        self.last_soc_output: float | None = None
        self.polarization_window = max(1, int(polarization_window))
        self.polarization_alpha = float(polarization_alpha)
        self.v1_history: deque[float] = deque(maxlen=self.polarization_window)
        self.v2_history: deque[float] = deque(maxlen=self.polarization_window)
        self.last_v1_output: float | None = None
        self.last_v2_output: float | None = None

    def _spike_guard(
        self,
        raw_value: float,
        history: deque[float],
        last_output: float | None,
        band: float,
        alpha: float,
    ) -> float:
        history.append(float(raw_value))
        median_value = float(np.median(np.array(history, dtype=float)))
        if last_output is None or abs(float(raw_value) - median_value) <= band:
            return float(raw_value)
        clipped_value = clamp(float(raw_value), median_value - band, median_value + band)
        return float(alpha * clipped_value + (1.0 - alpha) * last_output)

    def update(self, raw_state: ECMState, current_a: float, dt_s: float) -> StateSmootherOutput:
        coulomb_step = (
            self.coulombic_efficiency * abs(float(current_a)) * max(float(dt_s), 0.0) / max(self.capacity_ah * 3600.0, 1e-12)
        )
        soc_spike_band = self.soc_base_max_step + self.soc_current_gain * coulomb_step
        smoothed_soc = clamp(
            self._spike_guard(
                raw_value=float(raw_state.soc),
                history=self.soc_history,
                last_output=self.last_soc_output,
                band=soc_spike_band,
                alpha=self.soc_alpha,
            ),
            0.0,
            1.0,
        )
        self.last_soc_output = float(smoothed_soc)
        smoothed_v1 = self._spike_guard(
            raw_value=float(raw_state.v1_v),
            history=self.v1_history,
            last_output=self.last_v1_output,
            band=self.polarization_max_step_v,
            alpha=self.polarization_alpha,
        )
        smoothed_v2 = self._spike_guard(
            raw_value=float(raw_state.v2_v),
            history=self.v2_history,
            last_output=self.last_v2_output,
            band=self.polarization_max_step_v,
            alpha=self.polarization_alpha,
        )
        self.last_v1_output = float(smoothed_v1)
        self.last_v2_output = float(smoothed_v2)
        return StateSmootherOutput(
            state=ECMState(soc=smoothed_soc, v1_v=smoothed_v1, v2_v=smoothed_v2),
            raw_soc=float(raw_state.soc),
            raw_v1_v=float(raw_state.v1_v),
            raw_v2_v=float(raw_state.v2_v),
        )


@dataclass
class SOPSmoothingOutput:
    discharge_current_a: float
    charge_current_a: float
    discharge_power_w: float
    charge_power_w: float
    raw_discharge_current_a: float
    raw_charge_current_a: float


class SafeSOPTrajectorySmoother:
    def __init__(
        self,
        window: int,
        alpha: float,
        base_max_step_a: float,
        max_step_per_second_a: float,
    ) -> None:
        self.window = max(1, int(window))
        self.alpha = float(alpha)
        self.base_max_step_a = float(base_max_step_a)
        self.max_step_per_second_a = float(max_step_per_second_a)
        self.last_discharge_current_a: float | None = None
        self.last_charge_magnitude_a: float | None = None

    def update(
        self,
        discharge_current_a: float,
        charge_current_a: float,
        ocv_v: float,
        dt_s: float,
    ) -> SOPSmoothingOutput:
        max_step = self.base_max_step_a + self.max_step_per_second_a * max(float(dt_s), 0.0)
        raw_discharge = max(0.0, float(discharge_current_a))
        raw_charge_mag = abs(float(charge_current_a))
        if self.last_discharge_current_a is None:
            smoothed_discharge = raw_discharge
        elif raw_discharge <= self.last_discharge_current_a:
            smoothed_discharge = raw_discharge
        else:
            smoothed_discharge = min(raw_discharge, self.last_discharge_current_a + max_step)

        if self.last_charge_magnitude_a is None:
            smoothed_charge_mag = raw_charge_mag
        elif raw_charge_mag <= self.last_charge_magnitude_a:
            smoothed_charge_mag = raw_charge_mag
        else:
            smoothed_charge_mag = min(raw_charge_mag, self.last_charge_magnitude_a + max_step)

        self.last_discharge_current_a = float(smoothed_discharge)
        self.last_charge_magnitude_a = float(smoothed_charge_mag)
        smoothed_charge = -smoothed_charge_mag

        return SOPSmoothingOutput(
            discharge_current_a=smoothed_discharge,
            charge_current_a=smoothed_charge,
            discharge_power_w=float(ocv_v * smoothed_discharge),
            charge_power_w=float(ocv_v * smoothed_charge),
            raw_discharge_current_a=raw_discharge,
            raw_charge_current_a=float(charge_current_a),
        )


def total_variation(values: np.ndarray) -> float:
    array = np.asarray(values, dtype=float)
    if len(array) <= 1:
        return 0.0
    return float(np.abs(np.diff(array)).sum())
