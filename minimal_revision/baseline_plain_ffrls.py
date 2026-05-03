from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
ECM_ROOT = ROOT_DIR / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from src.identification.rls_arx import RLSARXResult, fit_rls_arx

from .sop_voltage_current_limited import compute_sop_voltage_current_limited


def _rls_theta(profile: pd.DataFrame, config: dict):
    rls_cfg = config.get("rls", {})
    voltage = profile["voltage_meas_v"].to_numpy(dtype=float)
    current = profile["current_meas_a"].to_numpy(dtype=float)
    initial_theta = np.array(
        [0.0, 0.0, voltage[0], -float(rls_cfg.get("initial_R0_ohm", 0.001)), 0.0, 0.0],
        dtype=float,
    )
    return fit_rls_arx(
        voltage,
        current,
        forgetting_factor=float(rls_cfg.get("forgetting_factor", 0.999)),
        initial_theta=initial_theta,
        initial_covariance_scale=float(rls_cfg.get("initial_covariance_scale", 1.0)),
    )


def _rls_theta_vff(profile: pd.DataFrame, config: dict) -> tuple[RLSARXResult, np.ndarray]:
    rls_cfg = config.get("rls", {})
    vff_cfg = config.get("vff_rls", {})
    voltage = profile["voltage_meas_v"].to_numpy(dtype=float)
    current = profile["current_meas_a"].to_numpy(dtype=float)
    n_samples = len(voltage)
    initial_theta = np.array(
        [0.0, 0.0, voltage[0], -float(rls_cfg.get("initial_R0_ohm", 0.001)), 0.0, 0.0],
        dtype=float,
    )
    lambda_max = float(vff_cfg.get("lambda_max", max(float(rls_cfg.get("forgetting_factor", 0.999)), 0.9995)))
    lambda_min = float(vff_cfg.get("lambda_min", 0.995))
    sensitivity = float(vff_cfg.get("sensitivity", 0.25))
    variance_forgetting = float(vff_cfg.get("variance_forgetting", 0.995))
    lambda_min = float(np.clip(lambda_min, 0.90, lambda_max))
    lambda_max = float(np.clip(lambda_max, lambda_min, 0.99999))

    theta = np.zeros((n_samples, 6), dtype=float)
    covariance = np.zeros((n_samples, 6, 6), dtype=float)
    predicted = np.full(n_samples, np.nan, dtype=float)
    innovation = np.full(n_samples, np.nan, dtype=float)
    lambda_history = np.full(n_samples, lambda_max, dtype=float)

    theta[0] = initial_theta
    covariance_matrix = np.eye(6, dtype=float) * float(rls_cfg.get("initial_covariance_scale", 1.0))
    covariance[0] = covariance_matrix
    innovation_var = max(float(profile["voltage_noise_std_v"].iloc[0]) ** 2, 1.0e-8)

    for k in range(1, n_samples):
        theta[k] = theta[k - 1]
        covariance[k] = covariance_matrix
        if k < 2:
            continue

        phi = np.array([voltage[k - 1], voltage[k - 2], 1.0, current[k], current[k - 1], current[k - 2]], dtype=float)
        if not np.isfinite(phi).all() or not np.isfinite(voltage[k]):
            continue

        predicted[k] = float(phi @ theta[k - 1])
        innovation[k] = float(voltage[k] - predicted[k])
        normalized_error = innovation[k] ** 2 / max(innovation_var, 1.0e-12)
        lambda_k = lambda_min + (lambda_max - lambda_min) * np.exp(-sensitivity * max(normalized_error - 1.0, 0.0))
        lambda_k = float(np.clip(lambda_k, lambda_min, lambda_max))
        lambda_history[k] = lambda_k

        gain_denominator = lambda_k + phi @ covariance_matrix @ phi
        gain = covariance_matrix @ phi / gain_denominator
        covariance_matrix = (covariance_matrix - np.outer(gain, phi) @ covariance_matrix) / lambda_k
        theta[k] = theta[k - 1] + gain * innovation[k]
        covariance[k] = covariance_matrix
        innovation_var = variance_forgetting * innovation_var + (1.0 - variance_forgetting) * innovation[k] ** 2

    return RLSARXResult(theta=theta, covariance=covariance, predicted_voltage=predicted, innovation=innovation), lambda_history


def _gamma(profile: pd.DataFrame, config: dict) -> float:
    dt_s = float(np.nanmedian(profile["dt_s"].to_numpy(dtype=float)))
    capacity_as = float(config["battery"]["capacity_Ah"]) * 3600.0
    return dt_s / capacity_as


def _sop(profile: pd.DataFrame, ro_nom, config: dict, ro_lower=None, ro_upper=None) -> pd.DataFrame:
    battery = config["battery"]
    return compute_sop_voltage_current_limited(
        soc=profile["soc"],
        U1=profile["u1_v"],
        U2=profile["u2_v"],
        Ro_nom=ro_nom,
        Ro_lower=ro_lower,
        Ro_upper=ro_upper,
        R1=profile["R1_ohm"],
        R2=profile["R2_ohm"],
        C1=profile["C1_f"],
        C2=profile["C2_f"],
        ocv=profile["ocv_v"],
        ocv_slope=profile["ocv_slope_v_per_soc"],
        horizon_N=float(config.get("sop", {}).get("horizon_s", 10.0)),
        gamma=_gamma(profile, config),
        V_min=float(battery["V_min"]),
        V_max=float(battery["V_max"]),
        I_dis_max=float(battery["I_dis_max"]),
        I_ch_max=float(battery["I_ch_max"]),
    )


def run_plain_ffrls(profile: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Run the minimal plain FF-RLS baseline without correction, gating, or CI."""
    rls = _rls_theta(profile, config)
    ro_hat = -rls.theta[:, 3]
    sop = _sop(profile, ro_hat, config)
    true_sop = _sop(profile, profile["true_Ro_ohm"], config)
    valid_mask = np.isfinite(ro_hat)
    result = pd.DataFrame(
        {
            "method": "Plain FF-RLS",
            "method_mode": "plain_ffrls",
            "profile_name": profile["profile_name"].to_numpy(),
            "noise_case": profile["noise_case"].to_numpy(),
            "noise_label": profile["noise_label"].to_numpy(),
            "time_s": profile["time_s"].to_numpy(dtype=float),
            "soc": profile["soc"].to_numpy(dtype=float),
            "current_a": profile["current_meas_a"].to_numpy(dtype=float),
            "voltage_v": profile["voltage_meas_v"].to_numpy(dtype=float),
            "true_Ro_ohm": profile["true_Ro_ohm"].to_numpy(dtype=float),
            "estimated_Ro_ohm": ro_hat,
            "Ro_std_ohm": np.nan,
            "Ro_CI_lower_ohm": np.nan,
            "Ro_CI_upper_ohm": np.nan,
            "nominal_SOP_discharge_w": sop["P_dis_nom_w"].to_numpy(dtype=float),
            "nominal_SOP_charge_w": sop["P_ch_nom_w"].to_numpy(dtype=float),
            "conservative_SOP_discharge_w": np.nan,
            "aggressive_SOP_discharge_w": np.nan,
            "true_SOP_discharge_w": true_sop["P_dis_nom_w"].to_numpy(dtype=float),
            "stable_mask": np.nan,
            "coverage_mask": np.nan,
            "sop_coverage_mask": np.nan,
            "valid_mask": valid_mask,
            "is_current_limited_discharge": sop["is_current_limited_discharge_nom"].to_numpy(dtype=bool),
        }
    )
    return result


def run_plain_vffrls(profile: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Run an innovation-triggered variable-forgetting-factor RLS baseline."""
    rls, lambda_history = _rls_theta_vff(profile, config)
    ro_hat = -rls.theta[:, 3]
    sop = _sop(profile, ro_hat, config)
    true_sop = _sop(profile, profile["true_Ro_ohm"], config)
    valid_mask = np.isfinite(ro_hat)
    return pd.DataFrame(
        {
            "method": "Plain VFF-RLS",
            "method_mode": "plain_vffrls",
            "profile_name": profile["profile_name"].to_numpy(),
            "noise_case": profile["noise_case"].to_numpy(),
            "noise_label": profile["noise_label"].to_numpy(),
            "time_s": profile["time_s"].to_numpy(dtype=float),
            "soc": profile["soc"].to_numpy(dtype=float),
            "current_a": profile["current_meas_a"].to_numpy(dtype=float),
            "voltage_v": profile["voltage_meas_v"].to_numpy(dtype=float),
            "true_Ro_ohm": profile["true_Ro_ohm"].to_numpy(dtype=float),
            "estimated_Ro_ohm": ro_hat,
            "lambda_k": lambda_history,
            "Ro_std_ohm": np.nan,
            "Ro_CI_lower_ohm": np.nan,
            "Ro_CI_upper_ohm": np.nan,
            "nominal_SOP_discharge_w": sop["P_dis_nom_w"].to_numpy(dtype=float),
            "nominal_SOP_charge_w": sop["P_ch_nom_w"].to_numpy(dtype=float),
            "conservative_SOP_discharge_w": np.nan,
            "aggressive_SOP_discharge_w": np.nan,
            "true_SOP_discharge_w": true_sop["P_dis_nom_w"].to_numpy(dtype=float),
            "stable_mask": np.nan,
            "coverage_mask": np.nan,
            "sop_coverage_mask": np.nan,
            "valid_mask": valid_mask,
            "is_current_limited_discharge": sop["is_current_limited_discharge_nom"].to_numpy(dtype=bool),
        }
    )
