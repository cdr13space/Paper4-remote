from __future__ import annotations


class AdaptiveNoiseTuner:
    def __init__(self, base_measurement_noise_var: float, gain: float = 1.0) -> None:
        self.base_measurement_noise_var = float(base_measurement_noise_var)
        self.gain = float(gain)

    def measurement_noise_var(self, r0_std_ohm: float | None) -> float:
        if r0_std_ohm is None:
            return self.base_measurement_noise_var
        return self.base_measurement_noise_var * (1.0 + self.gain * max(float(r0_std_ohm), 0.0))
