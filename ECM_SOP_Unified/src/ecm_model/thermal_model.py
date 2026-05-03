from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class LumpedThermalModel:
    thermal_capacity_j_per_k: float
    thermal_resistance_k_per_w: float

    @property
    def time_constant_s(self) -> float:
        return self.thermal_capacity_j_per_k * self.thermal_resistance_k_per_w

    def step(self, temperature_k: float, current_a: float, resistance_ohm: float, ambient_k: float, dt_s: float) -> float:
        joule_heating_w = (current_a**2) * max(resistance_ohm, 0.0)
        cooling_w = (temperature_k - ambient_k) / max(self.thermal_resistance_k_per_w, 1e-12)
        delta_t = dt_s * (joule_heating_w - cooling_w) / max(self.thermal_capacity_j_per_k, 1e-12)
        return float(temperature_k + delta_t)

    def temperature_after_constant_current(
        self,
        initial_temperature_k: float,
        current_a: float,
        resistance_ohm: float,
        ambient_k: float,
        duration_s: float,
    ) -> float:
        resistance = max(resistance_ohm, 0.0)
        decay = math.exp(-duration_s / max(self.time_constant_s, 1e-12))
        steady_temperature_k = ambient_k + (current_a**2) * resistance * self.thermal_resistance_k_per_w
        return float(steady_temperature_k + (initial_temperature_k - steady_temperature_k) * decay)

    def temperature_derivative_wrt_current_magnitude(
        self,
        current_magnitude_a: float,
        resistance_ohm: float,
        duration_s: float,
    ) -> float:
        resistance = max(resistance_ohm, 0.0)
        decay = math.exp(-duration_s / max(self.time_constant_s, 1e-12))
        return float(2.0 * current_magnitude_a * resistance * self.thermal_resistance_k_per_w * (1.0 - decay))

    def max_constant_current_magnitude(
        self,
        initial_temperature_k: float,
        ambient_k: float,
        resistance_ohm: float,
        duration_s: float,
        max_temperature_k: float,
    ) -> float:
        resistance = max(resistance_ohm, 0.0)
        decay = math.exp(-duration_s / max(self.time_constant_s, 1e-12))
        heating_gain = resistance * self.thermal_resistance_k_per_w * (1.0 - decay)
        numerator = max_temperature_k - ambient_k - (initial_temperature_k - ambient_k) * decay
        if numerator <= 0.0:
            return 0.0
        if heating_gain <= 1e-12:
            return math.inf
        return float(math.sqrt(numerator / heating_gain))
