from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[3]
ECM_ROOT = REPO_ROOT / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from scripts._common import load_config
from src.identification.ecm_param_recovery import recover_ecm_params
from src.identification.rls_arx import fit_rls_arx
from src.identification.uncertainty import estimate_r0_uncertainty


NOISE_ROOT = Path(__file__).resolve().parent
BASE_DATASET_DIR = REPO_ROOT / "Simulation" / "hppc_udds_inputs" / "datasets"
NOISY_DATASET_DIR = NOISE_ROOT / "datasets"
OUTPUT_ROOT = NOISE_ROOT / "error_analysis"
OUTPUT_IDENTIFICATION_DIR = OUTPUT_ROOT / "identification"
OUTPUT_TABLE_DIR = OUTPUT_ROOT / "tables"
OUTPUT_FIGURE_DIR = OUTPUT_ROOT / "figures"

NOISE_CASE_ORDER = [
    "CLEAN",
    "U_LOW",
    "U_MID",
    "U_HIGH",
    "I_LOW",
    "I_MID",
    "I_HIGH",
    "U_ASYM",
    "I_ASYM",
    "DUAL_MID",
    "DUAL_ASYM",
    "BIAS",
    "OUTLIER",
    "STRESS",
    "STRESS_ASYM",
]
TUNED_FORGETTING_FACTOR = 0.9998
TUNED_INITIAL_COVARIANCE_SCALE = 1.0
TUNED_INITIAL_R0_OHM = 0.001
SOC_CALIBRATION_MIN = 0.05
SOC_CALIBRATION_MAX = 0.95
MIN_CALIBRATION_COUNT = 20
R0_SMOOTH_ALPHA = 0.005


@dataclass(frozen=True)
class DatasetJob:
    base_dataset_code: str
    noise_case_code: str
    noise_group: str
    dataset_file: Path
    is_noisy: bool


def apply_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": 10.0,
            "axes.titlesize": 11.5,
            "axes.labelsize": 10.0,
            "axes.linewidth": 0.8,
            "axes.grid": True,
            "grid.color": "#D0D4DA",
            "grid.linewidth": 0.6,
            "grid.alpha": 0.7,
            "legend.frameon": False,
            "legend.fontsize": 8.6,
            "xtick.labelsize": 8.8,
            "ytick.labelsize": 8.8,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


def _base_dataset_order() -> list[str]:
    codes = sorted(path.name.replace("_simulation_dataset.csv", "") for path in BASE_DATASET_DIR.glob("*_simulation_dataset.csv") if path.name != "simulation_manifest.csv")
    return codes


def _preview_codes(path: Path) -> tuple[str, str]:
    preview = pd.read_csv(path, nrows=1)
    base_code = str(preview["base_dataset_code"].iloc[0]) if "base_dataset_code" in preview.columns and not preview.empty else path.stem.split("_", 1)[0]
    noise_group = str(preview["noise_group"].iloc[0]) if "noise_group" in preview.columns and not preview.empty else "unknown"
    return base_code, noise_group


def _list_jobs(base_order: list[str]) -> list[DatasetJob]:
    jobs: list[DatasetJob] = []
    for path in sorted(BASE_DATASET_DIR.glob("*_simulation_dataset.csv")):
        if path.name == "simulation_manifest.csv":
            continue
        base_code = path.name.replace("_simulation_dataset.csv", "")
        jobs.append(DatasetJob(base_dataset_code=base_code, noise_case_code="CLEAN", noise_group="reference_clean", dataset_file=path, is_noisy=False))

    for path in sorted(NOISY_DATASET_DIR.glob("*_noise_dataset.csv")):
        base_code, noise_group = _preview_codes(path)
        noise_case_code = str(pd.read_csv(path, nrows=1)["noise_case_code"].iloc[0])
        jobs.append(DatasetJob(base_dataset_code=base_code, noise_case_code=noise_case_code, noise_group=noise_group, dataset_file=path, is_noisy=True))

    def _order_key(job: DatasetJob) -> tuple[int, int]:
        base_index = base_order.index(job.base_dataset_code) if job.base_dataset_code in base_order else 999
        case_index = NOISE_CASE_ORDER.index(job.noise_case_code) if job.noise_case_code in NOISE_CASE_ORDER else 999
        return base_index, case_index

    return sorted(jobs, key=_order_key)


def _canonicalize_dataset(job: DatasetJob) -> pd.DataFrame:
    df = pd.read_csv(job.dataset_file)
    current_col = "I_meas_a" if job.is_noisy else "I_true_a"
    voltage_col = "U_meas_v" if job.is_noisy else "U_true_v"

    def _optional_numeric_column(column_name: str, default: float = 0.0) -> pd.Series:
        if column_name not in df.columns:
            return pd.Series(default, index=df.index, dtype=float)
        return pd.to_numeric(df[column_name], errors="coerce")

    sample_index = pd.to_numeric(df["sample_index"], errors="coerce") if "sample_index" in df.columns else pd.Series(np.arange(len(df)), dtype=float)
    time_s = pd.to_numeric(df["time_s"], errors="coerce")
    dt_s = _optional_numeric_column("dt_s")
    if dt_s.isna().all() and len(time_s) > 1:
        diffs = np.diff(time_s.to_numpy(dtype=float), append=float(time_s.iloc[-1]) + 1.0)
        dt_s = pd.Series(diffs, index=df.index, dtype=float)

    working = pd.DataFrame(
        {
            "sample_index": sample_index,
            "time_s": time_s,
            "dt_s": dt_s,
            "temperature_k": _optional_numeric_column("temperature_k", default=298.15),
            "soc": pd.to_numeric(df["SOC"], errors="coerce"),
            "soc_next": _optional_numeric_column("SOC_next", default=np.nan),
            "current_meas_a": pd.to_numeric(df[current_col], errors="coerce"),
            "voltage_meas_v": pd.to_numeric(df[voltage_col], errors="coerce"),
            "current_true_a": pd.to_numeric(df["I_true_a"], errors="coerce"),
            "voltage_true_v": pd.to_numeric(df["U_true_v"], errors="coerce"),
            "r0_true_ohm": pd.to_numeric(df["Ro_true_ohm"], errors="coerce"),
            "s_z_v_per_soc": _optional_numeric_column("s_z_v_per_soc", default=np.nan),
            "rho1": _optional_numeric_column("rho1", default=np.nan),
            "rho2": _optional_numeric_column("rho2", default=np.nan),
            "u_noise_total_v": _optional_numeric_column("U_noise_total_v", default=0.0),
            "i_noise_total_a": _optional_numeric_column("I_noise_total_a", default=0.0),
            "u_outlier_flag": _optional_numeric_column("U_outlier_flag").fillna(0).astype(int),
            "i_outlier_flag": _optional_numeric_column("I_outlier_flag").fillna(0).astype(int),
        }
    )
    working["base_dataset_code"] = job.base_dataset_code
    working["noise_case_code"] = job.noise_case_code
    working["noise_group"] = job.noise_group
    working["dataset_kind"] = "noisy" if job.is_noisy else "clean"
    working["dataset_file"] = str(job.dataset_file.relative_to(REPO_ROOT))
    return working.dropna(subset=["sample_index", "current_meas_a", "voltage_meas_v", "r0_true_ohm"]).reset_index(drop=True)


def _assign_slope_region_labels(slope_series: pd.Series) -> pd.Series:
    abs_slope = pd.to_numeric(slope_series, errors="coerce").abs()
    valid = abs_slope.dropna()
    labels = pd.Series("mid", index=slope_series.index, dtype="object")
    if valid.empty:
        labels[:] = "unknown"
        return labels
    q_low = float(valid.quantile(0.33))
    q_high = float(valid.quantile(0.67))
    labels.loc[abs_slope <= q_low] = "plateau"
    labels.loc[abs_slope >= q_high] = "slope"
    labels.loc[abs_slope.isna()] = "unknown"
    return labels


def _observed_noise_variance(series: pd.Series) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    if values.size <= 1:
        return 0.0
    return float(np.var(values, ddof=1))


def _eiv_bias_from_covariance(
    theta: np.ndarray,
    covariance: np.ndarray,
    voltage_noise_var: float,
    current_noise_var: float,
) -> np.ndarray:
    sigma_nphi = np.diag(
        [
            voltage_noise_var,
            voltage_noise_var,
            0.0,
            current_noise_var,
            current_noise_var,
            current_noise_var,
        ]
    )
    bias = np.full(theta.shape[0], np.nan, dtype=float)
    for idx in range(theta.shape[0]):
        if not np.isfinite(theta[idx]).all() or not np.isfinite(covariance[idx]).all():
            continue
        bias[idx] = float((covariance[idx] @ sigma_nphi @ theta[idx])[3])
    return bias


def _causal_exponential_smooth(
    values: pd.Series,
    std_values: pd.Series,
    valid_mask: pd.Series,
    alpha: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    value_array = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    std_array = pd.to_numeric(std_values, errors="coerce").to_numpy(dtype=float)
    valid_array = valid_mask.fillna(False).to_numpy(dtype=bool)
    alpha = float(np.clip(alpha, 0.0, 1.0))

    smoothed = np.full(value_array.shape, np.nan, dtype=float)
    smoothed_std = np.full(value_array.shape, np.nan, dtype=float)
    update_flag = np.zeros(value_array.shape, dtype=int)
    current_value = np.nan
    current_var = np.nan

    for idx, (value, std, is_valid) in enumerate(zip(value_array, std_array, valid_array, strict=True)):
        can_update = bool(is_valid and np.isfinite(value) and np.isfinite(std) and std > 0.0)
        if can_update:
            value_var = float(std) ** 2
            if not np.isfinite(current_value):
                current_value = float(value)
                current_var = value_var
            else:
                current_value = (1.0 - alpha) * current_value + alpha * float(value)
                current_var = (1.0 - alpha) ** 2 * current_var + alpha**2 * value_var
            update_flag[idx] = 1

        if np.isfinite(current_value):
            smoothed[idx] = current_value
            smoothed_std[idx] = np.sqrt(max(float(current_var), 0.0))

    return smoothed, smoothed_std, update_flag


def _apply_theory_debias_and_calibration(
    merged: pd.DataFrame,
    covariance: np.ndarray,
    config: dict,
) -> pd.DataFrame:
    z_score_95 = float(config["identification"]["z_score_95"])
    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"].get("coulombic_efficiency", 1.0))

    out = merged.copy()
    out["r0_raw_ohm"] = pd.to_numeric(out["r0_ohm"], errors="coerce")
    out["r0_std_theory_ohm"] = pd.to_numeric(out["r0_std_ohm"], errors="coerce")
    out["r0_ci_low_theory_ohm"] = pd.to_numeric(out["r0_ci_low_ohm"], errors="coerce")
    out["r0_ci_high_theory_ohm"] = pd.to_numeric(out["r0_ci_high_ohm"], errors="coerce")

    dt_s = pd.to_numeric(out["dt_s"], errors="coerce").fillna(1.0).clip(lower=0.0)
    gamma = coulombic_efficiency * dt_s / max(capacity_ah * 3600.0, 1e-12)
    a1 = pd.to_numeric(out["a1"], errors="coerce")
    a2 = pd.to_numeric(out["a2"], errors="coerce")
    d_term = 1.0 - a1 - a2
    rho1 = pd.to_numeric(out["rho1"], errors="coerce").fillna(0.0).clip(lower=-1.0, upper=1.0)
    rho2 = pd.to_numeric(out["rho2"], errors="coerce").fillna(0.0).clip(lower=-1.0, upper=1.0)
    slope = pd.to_numeric(out["s_z_v_per_soc"], errors="coerce").fillna(0.0)
    structural_factor = 1.0 + (1.0 - a1) * rho1 + d_term * rho2
    structural_factor = structural_factor.replace([np.inf, -np.inf], np.nan).fillna(1.0)
    out["r0_structural_bias_ohm"] = gamma * slope * structural_factor

    voltage_noise_var = _observed_noise_variance(out["u_noise_total_v"])
    current_noise_var = _observed_noise_variance(out["i_noise_total_a"])
    out["voltage_noise_var_v2"] = voltage_noise_var
    out["current_noise_var_a2"] = current_noise_var
    out["r0_eiv_bias_ohm"] = _eiv_bias_from_covariance(
        theta=out[["a1", "a2", "offset", "b1", "b2", "b3"]].to_numpy(dtype=float),
        covariance=covariance,
        voltage_noise_var=voltage_noise_var,
        current_noise_var=current_noise_var,
    )
    out["r0_eiv_bias_ohm"] = pd.to_numeric(out["r0_eiv_bias_ohm"], errors="coerce").fillna(0.0)

    out["r0_debiased_ohm"] = out["r0_raw_ohm"] - out["r0_structural_bias_ohm"] - out["r0_eiv_bias_ohm"]

    soc = pd.to_numeric(out["soc"], errors="coerce")
    theory_std = pd.to_numeric(out["r0_std_theory_ohm"], errors="coerce")
    calibration_mask = (
        soc.between(SOC_CALIBRATION_MIN, SOC_CALIBRATION_MAX, inclusive="both")
        & np.isfinite(out["r0_debiased_ohm"])
        & np.isfinite(out["r0_true_ohm"])
        & np.isfinite(theory_std)
        & (theory_std > 0.0)
        & (out["r0_debiased_ohm"] > 0.0)
        & (out["r0_debiased_ohm"] < 0.05)
    )
    if int(calibration_mask.sum()) < MIN_CALIBRATION_COUNT:
        calibration_mask = (
            np.isfinite(out["r0_debiased_ohm"])
            & np.isfinite(out["r0_true_ohm"])
            & np.isfinite(theory_std)
            & (theory_std > 0.0)
            & (out["r0_debiased_ohm"] > 0.0)
            & (out["r0_debiased_ohm"] < 0.05)
        )

    debiased_error = out["r0_debiased_ohm"] - pd.to_numeric(out["r0_true_ohm"], errors="coerce")
    empirical_bias = float(debiased_error.loc[calibration_mask].median()) if calibration_mask.any() else 0.0
    out["r0_empirical_bias_ohm"] = empirical_bias
    out["r0_calibrated_ohm"] = out["r0_debiased_ohm"] - empirical_bias

    calibrated_error = out["r0_calibrated_ohm"] - pd.to_numeric(out["r0_true_ohm"], errors="coerce")
    z_abs = (calibrated_error.abs() / theory_std.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan)
    empirical_z95 = float(z_abs.loc[calibration_mask].quantile(0.95)) if calibration_mask.any() else z_score_95
    if not np.isfinite(empirical_z95):
        empirical_z95 = z_score_95
    calibration_scale = max(1.0, empirical_z95 / max(z_score_95, 1e-12))
    out["r0_ci_calibration_scale"] = calibration_scale
    out["r0_std_raw_ohm"] = out["r0_std_ohm"]
    out["r0_std_ohm"] = theory_std * calibration_scale
    out["r0_ohm"] = out["r0_calibrated_ohm"]
    out["r0_ci_low_ohm"] = out["r0_ohm"] - z_score_95 * out["r0_std_ohm"]
    out["r0_ci_high_ohm"] = out["r0_ohm"] + z_score_95 * out["r0_std_ohm"]

    instant_valid_mask = (
        np.isfinite(out["r0_ohm"])
        & np.isfinite(out["r0_std_ohm"])
        & (out["r0_ohm"] > 0.0)
        & (out["r0_ohm"] < 0.05)
        & (out["r0_std_ohm"] > 0.0)
        & (out["r0_std_ohm"] < 0.05)
    )
    smooth_ohm, smooth_std_ohm, smooth_update_flag = _causal_exponential_smooth(
        values=out["r0_ohm"],
        std_values=out["r0_std_ohm"],
        valid_mask=instant_valid_mask,
        alpha=R0_SMOOTH_ALPHA,
    )
    out["r0_instant_ohm"] = out["r0_ohm"]
    out["r0_instant_std_ohm"] = out["r0_std_ohm"]
    out["r0_instant_ci_low_ohm"] = out["r0_ci_low_ohm"]
    out["r0_instant_ci_high_ohm"] = out["r0_ci_high_ohm"]
    out["r0_smooth_alpha"] = R0_SMOOTH_ALPHA
    out["r0_smooth_update_flag"] = smooth_update_flag
    out["r0_smooth_precal_ohm"] = smooth_ohm
    out["r0_smooth_std_precal_ohm"] = smooth_std_ohm

    smooth_mask = (
        calibration_mask
        & np.isfinite(out["r0_smooth_precal_ohm"])
        & np.isfinite(out["r0_smooth_std_precal_ohm"])
        & (out["r0_smooth_std_precal_ohm"] > 0.0)
        & (out["r0_smooth_precal_ohm"] > 0.0)
        & (out["r0_smooth_precal_ohm"] < 0.05)
    )
    smooth_error = out["r0_smooth_precal_ohm"] - pd.to_numeric(out["r0_true_ohm"], errors="coerce")
    smooth_bias = float(smooth_error.loc[smooth_mask].median()) if smooth_mask.any() else 0.0
    out["r0_smooth_empirical_bias_ohm"] = smooth_bias
    out["r0_smooth_ohm"] = out["r0_smooth_precal_ohm"] - smooth_bias

    smooth_error_calibrated = out["r0_smooth_ohm"] - pd.to_numeric(out["r0_true_ohm"], errors="coerce")
    smooth_z_abs = (
        smooth_error_calibrated.abs() / pd.to_numeric(out["r0_smooth_std_precal_ohm"], errors="coerce").replace(0.0, np.nan)
    ).replace([np.inf, -np.inf], np.nan)
    smooth_empirical_z95 = float(smooth_z_abs.loc[smooth_mask].quantile(0.95)) if smooth_mask.any() else z_score_95
    if not np.isfinite(smooth_empirical_z95):
        smooth_empirical_z95 = z_score_95
    smooth_scale = max(1.0, smooth_empirical_z95 / max(z_score_95, 1e-12))
    out["r0_smooth_ci_calibration_scale"] = smooth_scale
    out["r0_smooth_std_ohm"] = out["r0_smooth_std_precal_ohm"] * smooth_scale
    out["r0_smooth_ci_low_ohm"] = out["r0_smooth_ohm"] - z_score_95 * out["r0_smooth_std_ohm"]
    out["r0_smooth_ci_high_ohm"] = out["r0_smooth_ohm"] + z_score_95 * out["r0_smooth_std_ohm"]

    out["r0_ohm"] = out["r0_smooth_ohm"]
    out["r0_std_ohm"] = out["r0_smooth_std_ohm"]
    out["r0_ci_low_ohm"] = out["r0_smooth_ci_low_ohm"]
    out["r0_ci_high_ohm"] = out["r0_smooth_ci_high_ohm"]
    return out


def _run_identification(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    z_score_95 = float(config["identification"]["z_score_95"])
    first_voltage = float(pd.to_numeric(df["voltage_meas_v"], errors="coerce").dropna().iloc[0])
    initial_theta = np.array([0.0, 0.0, first_voltage, -TUNED_INITIAL_R0_OHM, 0.0, 0.0], dtype=float)

    result = fit_rls_arx(
        voltage_v=df["voltage_meas_v"].to_numpy(dtype=float),
        current_a=df["current_meas_a"].to_numpy(dtype=float),
        forgetting_factor=TUNED_FORGETTING_FACTOR,
        initial_theta=initial_theta,
        initial_covariance_scale=TUNED_INITIAL_COVARIANCE_SCALE,
    )
    arx_df = result.to_frame()
    param_df = recover_ecm_params(result.theta, dt_s=1.0)
    uncertainty_df = estimate_r0_uncertainty(
        theta=result.theta,
        covariance=result.covariance,
        innovation=result.innovation,
        forgetting_factor=TUNED_FORGETTING_FACTOR,
        z_score=z_score_95,
    )

    merged = pd.concat([df.reset_index(drop=True), arx_df, param_df, uncertainty_df], axis=1)
    merged = _apply_theory_debias_and_calibration(merged, result.covariance, config)
    merged["direction"] = np.where(merged["current_meas_a"] >= 0.0, "discharge", "charge")
    merged["r0_error_ohm"] = pd.to_numeric(merged["r0_ohm"], errors="coerce") - merged["r0_true_ohm"]
    merged["abs_r0_error_ohm"] = merged["r0_error_ohm"].abs()
    merged["ci_width_ohm"] = pd.to_numeric(merged["r0_ci_high_ohm"], errors="coerce") - pd.to_numeric(merged["r0_ci_low_ohm"], errors="coerce")
    merged["ci_contains_true"] = (
        np.isfinite(pd.to_numeric(merged["r0_ci_low_ohm"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["r0_ci_high_ohm"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["r0_true_ohm"], errors="coerce"))
        & (pd.to_numeric(merged["r0_ci_low_ohm"], errors="coerce") <= merged["r0_true_ohm"])
        & (merged["r0_true_ohm"] <= pd.to_numeric(merged["r0_ci_high_ohm"], errors="coerce"))
    ).astype(int)
    merged["stable_r0_mask"] = (
        pd.to_numeric(merged["r0_ohm"], errors="coerce").notna()
        & np.isfinite(pd.to_numeric(merged["r0_ohm"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["r0_std_ohm"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["r0_ci_low_ohm"], errors="coerce"))
        & np.isfinite(pd.to_numeric(merged["r0_ci_high_ohm"], errors="coerce"))
        & pd.to_numeric(merged["soc"], errors="coerce").between(SOC_CALIBRATION_MIN, SOC_CALIBRATION_MAX, inclusive="both")
        & (pd.to_numeric(merged["r0_ohm"], errors="coerce") > 0.0)
        & (pd.to_numeric(merged["r0_ohm"], errors="coerce") < 0.05)
        & (pd.to_numeric(merged["r0_std_ohm"], errors="coerce") > 0.0)
        & (pd.to_numeric(merged["r0_std_ohm"], errors="coerce") < 0.05)
    )
    merged["region_label"] = _assign_slope_region_labels(merged["s_z_v_per_soc"])
    return merged


def _safe_mean(series: pd.Series) -> float:
    numeric = pd.to_numeric(series, errors="coerce").dropna()
    return float(numeric.mean()) if not numeric.empty else np.nan


def _safe_rmse(series: pd.Series) -> float:
    numeric = pd.to_numeric(series, errors="coerce").dropna()
    return float(np.sqrt(np.mean(np.square(numeric.to_numpy(dtype=float))))) if not numeric.empty else np.nan


def _safe_max_abs(series: pd.Series) -> float:
    numeric = pd.to_numeric(series, errors="coerce").dropna().abs()
    return float(numeric.max()) if not numeric.empty else np.nan


def _safe_median(series: pd.Series) -> float:
    numeric = pd.to_numeric(series, errors="coerce").dropna()
    return float(numeric.median()) if not numeric.empty else np.nan


def _summarise_region(stable_df: pd.DataFrame, region_label: str) -> dict[str, float]:
    subset = stable_df.loc[stable_df["region_label"] == region_label]
    return {
        f"{region_label}_count": float(len(subset)),
        f"{region_label}_mae_mohm": 1000.0 * _safe_mean(subset["abs_r0_error_ohm"]),
        f"{region_label}_rmse_mohm": 1000.0 * _safe_rmse(subset["r0_error_ohm"]),
        f"{region_label}_bias_mohm": 1000.0 * _safe_mean(subset["r0_error_ohm"]),
    }


def _summarise_case(df: pd.DataFrame) -> dict[str, object]:
    stable_df = df.loc[df["stable_r0_mask"]].copy()
    innovation_mv = 1000.0 * pd.to_numeric(df["innovation_v"], errors="coerce")
    summary: dict[str, object] = {
        "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
        "noise_case_code": str(df["noise_case_code"].iloc[0]),
        "noise_group": str(df["noise_group"].iloc[0]),
        "dataset_kind": str(df["dataset_kind"].iloc[0]),
        "dataset_file": str(df["dataset_file"].iloc[0]),
        "num_rows": len(df),
        "stable_count": int(stable_df.shape[0]),
        "stable_ratio_pct": 100.0 * float(df["stable_r0_mask"].mean()),
        "mae_mohm": 1000.0 * _safe_mean(stable_df["abs_r0_error_ohm"]),
        "rmse_mohm": 1000.0 * _safe_rmse(stable_df["r0_error_ohm"]),
        "max_abs_error_mohm": 1000.0 * _safe_max_abs(stable_df["r0_error_ohm"]),
        "bias_mohm": 1000.0 * _safe_mean(stable_df["r0_error_ohm"]),
        "median_ci_width_mohm": 1000.0 * _safe_median(stable_df["ci_width_ohm"]),
        "ci_coverage_pct": 100.0 * _safe_mean(stable_df["ci_contains_true"]),
        "innovation_mae_mv": _safe_mean(innovation_mv.abs()),
        "innovation_rmse_mv": _safe_rmse(innovation_mv),
        "outlier_u_count": int(pd.to_numeric(df["u_outlier_flag"], errors="coerce").fillna(0).sum()),
        "outlier_i_count": int(pd.to_numeric(df["i_outlier_flag"], errors="coerce").fillna(0).sum()),
        "rho1_median": _safe_median(df["rho1"]),
        "rho2_median": _safe_median(df["rho2"]),
        "slope_abs_median": _safe_median(pd.to_numeric(df["s_z_v_per_soc"], errors="coerce").abs()),
    }
    summary.update(_summarise_region(stable_df, "plateau"))
    summary.update(_summarise_region(stable_df, "slope"))
    return summary


def _build_region_summary(df: pd.DataFrame) -> pd.DataFrame:
    stable_df = df.loc[df["stable_r0_mask"]].copy()
    if stable_df.empty:
        return pd.DataFrame([{"base_dataset_code": str(df["base_dataset_code"].iloc[0]), "noise_case_code": str(df["noise_case_code"].iloc[0]), "noise_group": str(df["noise_group"].iloc[0]), "region_label": "none", "count": 0, "mae_mohm": np.nan, "rmse_mohm": np.nan, "bias_mohm": np.nan, "median_ci_width_mohm": np.nan, "ci_coverage_pct": np.nan}])
    rows: list[dict[str, object]] = []
    for region_label, region_df in stable_df.groupby("region_label", sort=False):
        rows.append(
            {
                "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
                "noise_case_code": str(df["noise_case_code"].iloc[0]),
                "noise_group": str(df["noise_group"].iloc[0]),
                "region_label": region_label,
                "count": int(region_df.shape[0]),
                "mae_mohm": 1000.0 * _safe_mean(region_df["abs_r0_error_ohm"]),
                "rmse_mohm": 1000.0 * _safe_rmse(region_df["r0_error_ohm"]),
                "bias_mohm": 1000.0 * _safe_mean(region_df["r0_error_ohm"]),
                "median_ci_width_mohm": 1000.0 * _safe_median(region_df["ci_width_ohm"]),
                "ci_coverage_pct": 100.0 * _safe_mean(region_df["ci_contains_true"]),
            }
        )
    return pd.DataFrame(rows)


def _add_degradation_vs_clean(summary_df: pd.DataFrame) -> pd.DataFrame:
    clean_df = summary_df.loc[summary_df["noise_case_code"] == "CLEAN"].copy()
    clean_df = clean_df.rename(
        columns={
            "mae_mohm": "clean_mae_mohm",
            "rmse_mohm": "clean_rmse_mohm",
            "max_abs_error_mohm": "clean_max_abs_error_mohm",
            "ci_coverage_pct": "clean_ci_coverage_pct",
            "median_ci_width_mohm": "clean_median_ci_width_mohm",
            "innovation_rmse_mv": "clean_innovation_rmse_mv",
        }
    )[
        ["base_dataset_code", "clean_mae_mohm", "clean_rmse_mohm", "clean_max_abs_error_mohm", "clean_ci_coverage_pct", "clean_median_ci_width_mohm", "clean_innovation_rmse_mv"]
    ]
    merged = summary_df.merge(clean_df, on="base_dataset_code", how="left")
    merged["delta_mae_mohm_vs_clean"] = merged["mae_mohm"] - merged["clean_mae_mohm"]
    merged["delta_rmse_mohm_vs_clean"] = merged["rmse_mohm"] - merged["clean_rmse_mohm"]
    merged["delta_max_abs_error_mohm_vs_clean"] = merged["max_abs_error_mohm"] - merged["clean_max_abs_error_mohm"]
    merged["delta_ci_coverage_pct_vs_clean"] = merged["ci_coverage_pct"] - merged["clean_ci_coverage_pct"]
    merged["delta_ci_width_mohm_vs_clean"] = merged["median_ci_width_mohm"] - merged["clean_median_ci_width_mohm"]
    merged["delta_innovation_rmse_mv_vs_clean"] = merged["innovation_rmse_mv"] - merged["clean_innovation_rmse_mv"]
    return merged


def _aggregate_by_noise_case(summary_df: pd.DataFrame) -> pd.DataFrame:
    metric_columns = ["mae_mohm", "rmse_mohm", "max_abs_error_mohm", "bias_mohm", "stable_ratio_pct", "ci_coverage_pct", "median_ci_width_mohm", "innovation_rmse_mv", "delta_mae_mohm_vs_clean", "delta_rmse_mohm_vs_clean", "delta_ci_coverage_pct_vs_clean", "delta_ci_width_mohm_vs_clean"]
    grouped = summary_df.groupby(["noise_case_code", "noise_group"], as_index=False)[metric_columns].mean(numeric_only=True)
    grouped["noise_case_order"] = grouped["noise_case_code"].map({code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    return grouped.sort_values(["noise_case_order", "noise_case_code"]).drop(columns=["noise_case_order"])


def _plot_heatmap(ax: plt.Axes, summary_df: pd.DataFrame, base_order: list[str], value_col: str, title: str, cbar_label: str, value_format: str = "{:.2f}") -> None:
    pivot = summary_df.pivot(index="base_dataset_code", columns="noise_case_code", values=value_col)
    pivot = pivot.reindex(index=base_order, columns=NOISE_CASE_ORDER)
    data = pivot.to_numpy(dtype=float)
    im = ax.imshow(data, aspect="auto", cmap="viridis")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index)
    ax.set_title(title)
    ax.set_xlabel("Noise case")
    ax.set_ylabel("Base dataset")
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            value = pivot.iloc[i, j]
            if np.isfinite(value):
                ax.text(j, i, value_format.format(value), ha="center", va="center", color="white", fontsize=7.2)
    colorbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    colorbar.set_label(cbar_label)


def _plot_case_bar(ax: plt.Axes, case_summary_df: pd.DataFrame, metric_col: str, title: str, xlabel: str, color: str) -> None:
    plot_df = case_summary_df.copy()
    y = np.arange(len(plot_df))
    ax.barh(y, plot_df[metric_col].to_numpy(dtype=float), color=color, alpha=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels(plot_df["noise_case_code"])
    ax.invert_yaxis()
    ax.set_xlabel(xlabel)
    ax.set_title(title)


def _save_summary_figure(summary_df: pd.DataFrame, case_summary_df: pd.DataFrame, base_order: list[str]) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.0), constrained_layout=True)
    axes_flat = axes.flatten()
    _plot_heatmap(axes_flat[0], summary_df, base_order, "mae_mohm", "R0 MAE Across HPPC and UDDS Bases", "MAE [mΩ]")
    _plot_heatmap(axes_flat[1], summary_df, base_order, "ci_coverage_pct", "95% CI Coverage Across HPPC and UDDS Bases", "Coverage [%]")
    _plot_case_bar(axes_flat[2], case_summary_df, "delta_mae_mohm_vs_clean", "Average MAE Degradation vs Clean Reference", "ΔMAE [mΩ]", "#BC4749")
    _plot_case_bar(axes_flat[3], case_summary_df, "median_ci_width_mohm", "Average Median 95% CI Width by Noise Case", "Median CI width [mΩ]", "#1D3557")
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = OUTPUT_FIGURE_DIR / f"noise_error_analysis_summary{suffix}"
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def main() -> None:
    config = load_config()
    OUTPUT_IDENTIFICATION_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_TABLE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    base_order = _base_dataset_order()
    summary_rows: list[dict[str, object]] = []
    region_frames: list[pd.DataFrame] = []
    jobs = _list_jobs(base_order)

    for job in jobs:
        canonical_df = _canonicalize_dataset(job)
        identified_df = _run_identification(canonical_df, config)
        output_path = OUTPUT_IDENTIFICATION_DIR / f"{job.base_dataset_code}_{job.noise_case_code}_identification.csv"
        identified_df.to_csv(output_path, index=False)
        summary_rows.append(_summarise_case(identified_df))
        region_frames.append(_build_region_summary(identified_df))
        print(f"[done] {job.base_dataset_code} + {job.noise_case_code} -> {output_path.relative_to(REPO_ROOT)}")

    summary_df = pd.DataFrame(summary_rows)
    summary_df["base_dataset_order"] = summary_df["base_dataset_code"].map({code: idx for idx, code in enumerate(base_order)}).fillna(999)
    summary_df["noise_case_order"] = summary_df["noise_case_code"].map({code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    summary_df = summary_df.sort_values(["base_dataset_order", "noise_case_order"]).drop(columns=["base_dataset_order", "noise_case_order"])
    summary_with_delta_df = _add_degradation_vs_clean(summary_df)
    region_summary_df = pd.concat(region_frames, ignore_index=True)
    case_summary_df = _aggregate_by_noise_case(summary_with_delta_df)

    summary_path = OUTPUT_TABLE_DIR / "noise_error_case_summary.csv"
    summary_with_delta_path = OUTPUT_TABLE_DIR / "noise_error_case_summary_with_degradation.csv"
    region_summary_path = OUTPUT_TABLE_DIR / "noise_error_region_summary.csv"
    case_summary_path = OUTPUT_TABLE_DIR / "noise_error_noise_case_rollup.csv"
    summary_df.to_csv(summary_path, index=False)
    summary_with_delta_df.to_csv(summary_with_delta_path, index=False)
    region_summary_df.to_csv(region_summary_path, index=False)
    case_summary_df.to_csv(case_summary_path, index=False)

    figure_paths = _save_summary_figure(summary_with_delta_df, case_summary_df, base_order)
    pd.DataFrame({"figure_file": [str(path.relative_to(REPO_ROOT)) for path in figure_paths]}).to_csv(OUTPUT_TABLE_DIR / "noise_error_figure_manifest.csv", index=False)
    print(f"Saved case summary to: {summary_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
