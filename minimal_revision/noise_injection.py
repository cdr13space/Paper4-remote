from __future__ import annotations

import numpy as np
import pandas as pd


CASE_LABELS = {
    "clean": "Clean",
    "u_high": "U-high",
    "i_high": "I-high",
    "dual_noise": "Dual-noise",
}


def inject_noise(profile: pd.DataFrame, case_name: str, config: dict, seed: int = 7) -> pd.DataFrame:
    if case_name not in CASE_LABELS:
        raise ValueError(f"Unknown noise case: {case_name}")
    battery = config.get("battery", {})
    noise = config.get("noise", {})
    capacity_ah = float(battery.get("capacity_Ah", 150.0))
    c_rate_max = float(battery.get("C_rate_max", 5.0))
    i_full_scale = c_rate_max * capacity_ah
    sigma_u = 0.0
    sigma_i = 0.0
    if case_name in {"u_high", "dual_noise"}:
        sigma_u = float(noise.get("voltage_high_std_V", 0.010))
    if case_name in {"i_high", "dual_noise"}:
        sigma_i = float(noise.get("current_high_ratio_full_scale", 0.005)) * i_full_scale

    rng = np.random.default_rng(seed)
    noisy = profile.copy()
    noisy["noise_case"] = case_name
    noisy["noise_label"] = CASE_LABELS[case_name]
    noisy["voltage_meas_v"] = noisy["voltage_true_v"].to_numpy(dtype=float) + rng.normal(0.0, sigma_u, len(noisy))
    noisy["current_meas_a"] = noisy["current_true_a"].to_numpy(dtype=float) + rng.normal(0.0, sigma_i, len(noisy))
    noisy["voltage_noise_std_v"] = sigma_u
    noisy["current_noise_std_a"] = sigma_i
    noisy["current_full_scale_a"] = i_full_scale
    return noisy

