from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
ECM_ROOT = ROOT_DIR / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from src.identification.uncertainty import estimate_r0_uncertainty

from .baseline_plain_ffrls import _gamma, _rls_theta, _sop, run_plain_ffrls


MODE_LABELS = {
    "plain_ffrls": "Plain FF-RLS",
    "gate_only": "PE gate only",
    "without_correction": "w/o correction",
    "without_pe_gate": "w/o PE gate",
    "full_proposed": "Proposed",
}


def _rolling_noise_corrected_current_std(profile: pd.DataFrame, window: int = 240) -> np.ndarray:
    measured_var = (
        profile["current_meas_a"]
        .rolling(window=window, min_periods=max(10, window // 8))
        .var()
        .fillna(0.0)
        .to_numpy(dtype=float)
    )
    sigma_i2 = float(profile["current_noise_std_a"].iloc[0]) ** 2
    return np.sqrt(np.maximum(measured_var - sigma_i2, 0.0))


def _noise_corrected_lambda_min(profile: pd.DataFrame, forgetting_factor: float) -> np.ndarray:
    voltage = profile["voltage_meas_v"].to_numpy(dtype=float)
    current = profile["current_meas_a"].to_numpy(dtype=float)
    sigma_u2 = float(profile["voltage_noise_std_v"].iloc[0]) ** 2
    sigma_i2 = float(profile["current_noise_std_a"].iloc[0]) ** 2
    noise_cov = np.diag([sigma_u2, sigma_u2, sigma_i2, sigma_i2, sigma_i2])

    lam_min = np.full(len(profile), np.nan, dtype=float)
    mean = np.zeros(5, dtype=float)
    covariance = np.eye(5, dtype=float) * 1.0e-12
    initialized = False
    for k in range(2, len(profile)):
        x = np.array([voltage[k - 1], voltage[k - 2], current[k], current[k - 1], current[k - 2]], dtype=float)
        if not np.isfinite(x).all():
            continue
        if not initialized:
            mean = x.copy()
            initialized = True
            continue

        mean = forgetting_factor * mean + (1.0 - forgetting_factor) * x
        xc = x - mean
        covariance = forgetting_factor * covariance + (1.0 - forgetting_factor) * np.outer(xc, xc)

        signal_cov = 0.5 * (covariance + covariance.T) - noise_cov
        diag = np.diag(signal_cov)
        if np.any(diag <= 1.0e-12):
            lam_min[k] = -1.0
            continue
        scale = np.sqrt(diag)
        corr = signal_cov / np.outer(scale, scale)
        corr = np.clip(0.5 * (corr + corr.T), -1.0, 1.0)
        lam_min[k] = float(np.linalg.eigvalsh(corr)[0])
    return lam_min


def _eiv_gain_norm(rls_covariance: np.ndarray, sigma_n: np.ndarray, forgetting_factor: float) -> np.ndarray:
    values = np.full(len(rls_covariance), np.nan, dtype=float)
    for k, covariance in enumerate(rls_covariance):
        if np.isfinite(covariance).all():
            values[k] = float(np.linalg.norm((1.0 - forgetting_factor) * covariance @ sigma_n, ord=2))
    return values


def _ocv_fwl_delta(profile: pd.DataFrame, theta: np.ndarray, config: dict, forgetting_factor: float) -> np.ndarray:
    rls_cfg = config.get("rls", {})
    gamma = _gamma(profile, config)
    slope = profile["ocv_slope_v_per_soc"].to_numpy(dtype=float)
    local_delta = -gamma * slope

    voltage = profile["voltage_meas_v"].to_numpy(dtype=float)
    current = profile["current_meas_a"].to_numpy(dtype=float)
    ocv = profile["ocv_v"].to_numpy(dtype=float)
    delta = local_delta.copy()
    min_den = float(rls_cfg.get("fwl_current_residual_var_min_a2", 1.0))
    max_abs = float(rls_cfg.get("ocv_delta_abs_max_ohm", 5.0e-4))

    gram = np.eye(5, dtype=float) * 1.0e-9
    cross_current = np.zeros(5, dtype=float)
    numerator = 0.0
    denominator = 0.0
    for k in range(2, len(profile)):
        x_minus = np.array([voltage[k - 1], voltage[k - 2], 1.0, current[k - 1], current[k - 2]], dtype=float)
        if not (np.isfinite(x_minus).all() and np.isfinite(current[k]) and np.isfinite(ocv[k])):
            continue

        gram = forgetting_factor * gram + (1.0 - forgetting_factor) * np.outer(x_minus, x_minus)
        cross_current = forgetting_factor * cross_current + (1.0 - forgetting_factor) * x_minus * current[k]
        try:
            projection = np.linalg.solve(gram + 1.0e-9 * np.eye(5), cross_current)
        except np.linalg.LinAlgError:
            continue
        residual_current = float(current[k] - x_minus @ projection)

        a1 = theta[k, 0]
        a2 = theta[k, 1]
        if not (np.isfinite(a1) and np.isfinite(a2) and np.isfinite(ocv[k - 1]) and np.isfinite(ocv[k - 2])):
            continue
        ocv_residual = float(ocv[k] - a1 * ocv[k - 1] - a2 * ocv[k - 2])
        numerator = forgetting_factor * numerator + (1.0 - forgetting_factor) * residual_current * ocv_residual
        denominator = forgetting_factor * denominator + (1.0 - forgetting_factor) * residual_current**2
        if denominator > min_den:
            candidate = numerator / denominator
            if np.isfinite(candidate) and abs(candidate) <= max_abs:
                delta[k] = candidate
    return delta


def run_proposed_method(profile: pd.DataFrame, config: dict, method_mode: str = "full_proposed") -> pd.DataFrame:
    if method_mode == "plain_ffrls":
        return run_plain_ffrls(profile, config)

    rls_cfg = config.get("rls", {})
    lam = float(rls_cfg.get("forgetting_factor", 0.999))
    alpha_r = float(rls_cfg.get("alpha_R", 0.005))
    r_min = float(rls_cfg.get("R_min", 1.0e-5))
    r_max = float(rls_cfg.get("R_max", 2.0e-2))
    update_min = float(rls_cfg.get("R_update_min_ohm", r_min))
    update_max = float(rls_cfg.get("R_update_max_ohm", r_max))
    z_alpha = float(rls_cfg.get("z_alpha", 1.96))

    rls = _rls_theta(profile, config)
    ro_raw = -rls.theta[:, 3]
    correction_enabled = method_mode not in {"without_correction", "gate_only"}
    pe_gate_enabled = method_mode != "without_pe_gate"
    ci_enabled = method_mode != "gate_only"

    ro_corr = ro_raw.copy()
    sigma_u2 = float(profile["voltage_noise_std_v"].iloc[0]) ** 2
    sigma_i2 = float(profile["current_noise_std_a"].iloc[0]) ** 2
    sigma_n = np.diag([sigma_u2, sigma_u2, 0.0, sigma_i2, sigma_i2, sigma_i2])
    eiv_norm = _eiv_gain_norm(rls.covariance, sigma_n, lam)
    small_gain_ok = eiv_norm <= float(rls_cfg.get("eiv_gain_norm_max", 1.0e-2))
    fwl_delta = np.zeros(len(ro_raw), dtype=float)
    eiv_delta = np.zeros(len(ro_raw), dtype=float)
    if correction_enabled:
        fwl_delta = _ocv_fwl_delta(profile, rls.theta, config, lam)
        e4 = np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0])
        eiv_delta = np.array(
            [-(1.0 - lam) * float(e4 @ rls.covariance[k] @ sigma_n @ rls.theta[k]) for k in range(len(ro_raw))]
        )
        eiv_delta = np.where(small_gain_ok, eiv_delta, 0.0)
        ro_corr = ro_raw + fwl_delta + eiv_delta

    unc = estimate_r0_uncertainty(rls.theta, rls.covariance, rls.innovation, forgetting_factor=lam, z_score=z_alpha)
    r0_std = unc["r0_std_ohm"].to_numpy(dtype=float)
    ocv_floor = float(rls_cfg.get("ocv_correction_std_floor_ohm", 2.0e-5)) if correction_enabled else 0.0
    r0_std = np.sqrt(np.maximum(r0_std, 0.0) ** 2 + ocv_floor**2)
    lower = ro_corr - z_alpha * r0_std if ci_enabled else np.full(len(ro_corr), np.nan)
    upper = ro_corr + z_alpha * r0_std if ci_enabled else np.full(len(ro_corr), np.nan)

    pe_std = _rolling_noise_corrected_current_std(profile)
    lambda_min = _noise_corrected_lambda_min(profile, lam)
    pe_ok = (pe_std >= float(rls_cfg.get("pe_current_signal_std_min_a", 1.0))) & (
        lambda_min >= float(rls_cfg.get("pe_lambda_min_threshold", 1.0e-4))
    )
    ci_width = upper - lower
    if ci_enabled:
        ci_ok = np.isfinite(lower) & np.isfinite(upper) & (ci_width <= float(rls_cfg.get("ci_width_max_ohm", 5.0e-3)))
    else:
        ci_ok = np.ones(len(ro_corr), dtype=bool)
    physical_ok = np.isfinite(ro_corr) & (ro_corr >= update_min) & (ro_corr <= update_max) & ci_ok
    gate_ok = pe_ok & small_gain_ok
    stable = physical_ok & (gate_ok if pe_gate_enabled else True)

    ro_smooth = np.full(len(ro_corr), np.nan, dtype=float)
    std_smooth = np.full(len(ro_corr), np.nan, dtype=float)
    low_smooth = np.full(len(ro_corr), np.nan, dtype=float)
    high_smooth = np.full(len(ro_corr), np.nan, dtype=float)
    current_ro = float(rls_cfg.get("initial_R0_ohm", 5.0e-4))
    current_var = float(rls_cfg.get("initial_R0_std_ohm", 2.0e-4)) ** 2
    process_var = float(rls_cfg.get("smoother_process_std_ohm", 2.0e-6)) ** 2
    for k in range(len(ro_corr)):
        if stable[k] or not pe_gate_enabled:
            if np.isfinite(ro_corr[k]) and update_min <= ro_corr[k] <= update_max:
                obs_var = float(r0_std[k]) ** 2 if np.isfinite(r0_std[k]) else current_var
                current_ro = alpha_r * ro_corr[k] + (1.0 - alpha_r) * current_ro
                current_var = alpha_r**2 * obs_var + (1.0 - alpha_r) ** 2 * current_var + process_var
        ro_smooth[k] = current_ro
        if ci_enabled and np.isfinite(current_var):
            smooth_std = np.sqrt(max(current_var, 0.0))
            std_smooth[k] = smooth_std
            low_smooth[k] = current_ro - z_alpha * smooth_std
            high_smooth[k] = current_ro + z_alpha * smooth_std

    ro_for_sop = np.where(np.isfinite(ro_smooth), ro_smooth, ro_corr)
    low_for_sop = np.where(np.isfinite(low_smooth), low_smooth, lower)
    high_for_sop = np.where(np.isfinite(high_smooth), high_smooth, upper)
    if ci_enabled:
        low_for_sop = np.maximum(low_for_sop, r_min)
        sop = _sop(profile, ro_for_sop, config, ro_lower=low_for_sop, ro_upper=high_for_sop)
    else:
        sop = _sop(profile, ro_for_sop, config)
    true_sop = _sop(profile, profile["true_Ro_ohm"], config)

    if ci_enabled:
        ro_coverage = (profile["true_Ro_ohm"].to_numpy(dtype=float) >= low_for_sop) & (
            profile["true_Ro_ohm"].to_numpy(dtype=float) <= high_for_sop
        )
        sop_coverage = (true_sop["P_dis_nom_w"] >= sop["P_dis_lower_w"]) & (true_sop["P_dis_nom_w"] <= sop["P_dis_upper_w"])
    else:
        ro_coverage = np.full(len(profile), False, dtype=bool)
        sop_coverage = pd.Series(np.full(len(profile), False, dtype=bool))
    cons_sop = sop["P_dis_cons_w"].to_numpy(dtype=float) if "P_dis_cons_w" in sop else np.full(len(profile), np.nan)
    aggr_sop = sop["P_dis_aggr_w"].to_numpy(dtype=float) if "P_dis_aggr_w" in sop else np.full(len(profile), np.nan)
    return pd.DataFrame(
        {
            "method": MODE_LABELS[method_mode],
            "method_mode": method_mode,
            "profile_name": profile["profile_name"].to_numpy(),
            "noise_case": profile["noise_case"].to_numpy(),
            "noise_label": profile["noise_label"].to_numpy(),
            "time_s": profile["time_s"].to_numpy(dtype=float),
            "soc": profile["soc"].to_numpy(dtype=float),
            "current_a": profile["current_meas_a"].to_numpy(dtype=float),
            "voltage_v": profile["voltage_meas_v"].to_numpy(dtype=float),
            "true_Ro_ohm": profile["true_Ro_ohm"].to_numpy(dtype=float),
            "raw_Ro_ohm": ro_raw,
            "delta_ocv_ohm": fwl_delta,
            "delta_eiv_ohm": eiv_delta,
            "delta_total_ohm": fwl_delta + eiv_delta,
            "estimated_Ro_ohm": ro_for_sop,
            "Ro_std_ohm": std_smooth,
            "Ro_CI_lower_ohm": low_for_sop,
            "Ro_CI_upper_ohm": high_for_sop,
            "nominal_SOP_discharge_w": sop["P_dis_nom_w"].to_numpy(dtype=float),
            "nominal_SOP_charge_w": sop["P_ch_nom_w"].to_numpy(dtype=float),
            "conservative_SOP_discharge_w": cons_sop,
            "aggressive_SOP_discharge_w": aggr_sop,
            "true_SOP_discharge_w": true_sop["P_dis_nom_w"].to_numpy(dtype=float),
            "stable_mask": stable,
            "coverage_mask": ro_coverage.astype(bool),
            "sop_coverage_mask": sop_coverage.to_numpy(dtype=bool),
            "valid_mask": np.isfinite(ro_for_sop),
            "is_current_limited_discharge": sop["is_current_limited_discharge_nom"].to_numpy(dtype=bool),
            "pe_current_signal_std_a": pe_std,
            "pe_lambda_min": lambda_min,
            "eiv_gain_norm": eiv_norm,
            "small_gain_mask": small_gain_ok,
        }
    )


def compute_metrics(result: pd.DataFrame, method_name: str | None = None, config: dict | None = None) -> dict[str, object]:
    cfg = (config or {}).get("evaluation", {})
    soc_min = float(cfg.get("soc_min", 0.05))
    soc_max = float(cfg.get("soc_max", 0.95))
    eval_mask = result["soc"].between(soc_min, soc_max, inclusive="both") & result["valid_mask"].fillna(False).astype(bool)
    if not eval_mask.any():
        eval_mask = result["valid_mask"].fillna(False).astype(bool)

    ro_err = result.loc[eval_mask, "estimated_Ro_ohm"] - result.loc[eval_mask, "true_Ro_ohm"]
    is_plain = str(result["method_mode"].iloc[0]) == "plain_ffrls"
    stable_ratio = None
    coverage = None
    median_width = None
    if not is_plain and "stable_mask" in result:
        stable_ratio = 100.0 * result.loc[eval_mask, "stable_mask"].fillna(False).astype(bool).mean()
    has_ro_ci = (
        not is_plain
        and {"Ro_CI_lower_ohm", "Ro_CI_upper_ohm"}.issubset(result.columns)
        and np.isfinite(result.loc[eval_mask, "Ro_CI_lower_ohm"]).any()
        and np.isfinite(result.loc[eval_mask, "Ro_CI_upper_ohm"]).any()
    )
    if has_ro_ci and "coverage_mask" in result:
        coverage = 100.0 * result.loc[eval_mask, "coverage_mask"].fillna(False).astype(bool).mean()
    if has_ro_ci:
        width_values = result.loc[eval_mask, "Ro_CI_upper_ohm"] - result.loc[eval_mask, "Ro_CI_lower_ohm"]
        if np.isfinite(width_values).any():
            median_width = 1000.0 * float(np.nanmedian(width_values))
    return {
        "Profile": result["profile_name"].iloc[0],
        "Case": result["noise_label"].iloc[0],
        "Method": method_name or result["method"].iloc[0],
        "Ro MAE (mOhm)": 1000.0 * float(np.nanmean(np.abs(ro_err))),
        "Ro RMSE (mOhm)": 1000.0 * float(np.sqrt(np.nanmean(ro_err**2))),
        "Stable ratio (%)": stable_ratio,
        "Ro 95% coverage (%)": coverage,
        "Median Ro CI width (mOhm)": median_width,
        "eval_count": int(eval_mask.sum()),
    }
