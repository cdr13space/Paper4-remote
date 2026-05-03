from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


PROFILE_COLUMNS = {
    "time_s": "time_s",
    "dt_s": "dt_s",
    "current_true_a": "I_true_a",
    "voltage_true_v": "U_true_v",
    "soc": "SOC",
    "ocv_v": "ocv_v",
    "u1_v": "v1_v",
    "u2_v": "v2_v",
    "true_Ro_ohm": "Ro_true_ohm",
    "R1_ohm": "R1_true_ohm",
    "R2_ohm": "R2_true_ohm",
    "C1_f": "C1_true_f",
    "C2_f": "C2_true_f",
    "ocv_slope_v_per_soc": "s_z_v_per_soc",
}


def load_udds_profile(path: str | Path) -> pd.DataFrame:
    raw = pd.read_csv(path)
    data = pd.DataFrame({name: raw[column] for name, column in PROFILE_COLUMNS.items() if column in raw.columns})
    data["profile_name"] = "UDDS"
    return data.dropna(subset=["time_s", "current_true_a", "voltage_true_v", "soc", "true_Ro_ohm"]).reset_index(drop=True)


def _interp_by_soc(base: pd.DataFrame, column: str, soc: np.ndarray) -> np.ndarray:
    lookup = base[["soc", column]].dropna().sort_values("soc")
    grouped = lookup.groupby("soc", as_index=False)[column].median(numeric_only=True)
    return np.interp(soc, grouped["soc"].to_numpy(), grouped[column].to_numpy())


def make_low_excitation_profile(base_profile: pd.DataFrame, config: dict | None = None) -> pd.DataFrame:
    """Build a low-variance current profile with comparable SOC coverage."""
    cfg = config or {}
    battery = cfg.get("battery", {})
    capacity_ah = float(battery.get("capacity_Ah", 150.0))
    dt_s = float(cfg.get("profile", {}).get("low_excitation_dt_s", 1.0))
    n = int(cfg.get("profile", {}).get("low_excitation_samples", 42000))
    time_s = np.arange(n, dtype=float) * dt_s

    # Quasi-constant low C-rate discharge with long gentle segments and sparse pulses.
    base_current = float(cfg.get("profile", {}).get("low_excitation_mean_current_a", 12.0))
    ripple = float(cfg.get("profile", {}).get("low_excitation_ripple_a", 1.2)) * np.sin(2.0 * np.pi * time_s / 1800.0)
    current = base_current + ripple
    for start in range(2400, n, 7200):
        stop = min(start + 900, n)
        current[start:stop] = 0.0
    for start in range(5400, n, 9000):
        stop = min(start + 300, n)
        current[start:stop] += 5.0
    current = np.clip(current, 0.0, None)

    soc = np.empty(n, dtype=float)
    soc[0] = float(cfg.get("profile", {}).get("low_excitation_initial_soc", 0.95))
    for k in range(1, n):
        soc[k] = max(0.0, soc[k - 1] - current[k - 1] * dt_s / (capacity_ah * 3600.0))

    r0 = _interp_by_soc(base_profile, "true_Ro_ohm", soc)
    r1 = _interp_by_soc(base_profile, "R1_ohm", soc)
    r2 = _interp_by_soc(base_profile, "R2_ohm", soc)
    c1 = _interp_by_soc(base_profile, "C1_f", soc)
    c2 = _interp_by_soc(base_profile, "C2_f", soc)
    ocv = _interp_by_soc(base_profile, "ocv_v", soc)
    slope = _interp_by_soc(base_profile, "ocv_slope_v_per_soc", soc)

    u1 = np.zeros(n, dtype=float)
    u2 = np.zeros(n, dtype=float)
    for k in range(1, n):
        alpha1 = np.exp(-dt_s / max(r1[k - 1] * c1[k - 1], 1.0e-12))
        alpha2 = np.exp(-dt_s / max(r2[k - 1] * c2[k - 1], 1.0e-12))
        u1[k] = alpha1 * u1[k - 1] + (1.0 - alpha1) * r1[k - 1] * current[k - 1]
        u2[k] = alpha2 * u2[k - 1] + (1.0 - alpha2) * r2[k - 1] * current[k - 1]
    voltage = ocv - r0 * current - u1 - u2

    return pd.DataFrame(
        {
            "profile_name": "Low-excitation",
            "time_s": time_s,
            "dt_s": dt_s,
            "current_true_a": current,
            "voltage_true_v": voltage,
            "soc": soc,
            "ocv_v": ocv,
            "u1_v": u1,
            "u2_v": u2,
            "true_Ro_ohm": r0,
            "R1_ohm": r1,
            "R2_ohm": r2,
            "C1_f": c1,
            "C2_f": c2,
            "ocv_slope_v_per_soc": slope,
        }
    )

