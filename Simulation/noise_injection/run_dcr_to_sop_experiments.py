from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
ECM_ROOT = REPO_ROOT / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from scripts._common import load_config


NOISE_ROOT = Path(__file__).resolve().parent
BASE_DATASET_DIR = REPO_ROOT / "Simulation" / "experiment_checklist" / "datasets"
NOISY_DATASET_DIR = NOISE_ROOT / "datasets"
POINTWISE_DIR = NOISE_ROOT / "error_analysis" / "bias_decomposition" / "pointwise"
OUTPUT_ROOT = NOISE_ROOT / "error_analysis" / "bias_decomposition" / "sop_analysis"
OUTPUT_TABLE_DIR = OUTPUT_ROOT / "tables"
OUTPUT_FIGURE_DIR = OUTPUT_ROOT / "figures"

BASE_DATASET_ORDER = ["baseline", "B1", "B2", "B3", "B4"]
NOISE_CASE_ORDER = [
    "CLEAN",
    "U_LOW",
    "U_MID",
    "U_HIGH",
    "I_LOW",
    "I_MID",
    "I_HIGH",
    "BIAS",
    "OUTLIER",
    "DUAL_MID",
    "STRESS",
]
ACTIVE_SOP_THRESHOLD_A = 1.0
SOP_CURRENT_CAP_A = 400.0
CALIBRATION_SCALE_GRID = np.linspace(0.5, 15.0, 59)
B1_CASES = [f"B1_{noise_code}" for noise_code in NOISE_CASE_ORDER]


@dataclass(frozen=True)
class CaseMetadata:
    case_name: str
    base_dataset_code: str
    noise_case_code: str
    pointwise_file: Path
    source_dataset_file: Path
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
            "legend.fontsize": 8.4,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


def _safe_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _safe_mean(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(numeric.mean()) if not numeric.empty else np.nan


def _safe_median(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(numeric.median()) if not numeric.empty else np.nan


def _safe_rmse(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(np.sqrt(np.mean(np.square(numeric.to_numpy(dtype=float))))) if not numeric.empty else np.nan


def _safe_max_abs(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna().abs()
    return float(numeric.max()) if not numeric.empty else np.nan


def _parse_case_name(case_name: str) -> tuple[str, str]:
    for noise_code in sorted(NOISE_CASE_ORDER, key=len, reverse=True):
        suffix = f"_{noise_code}"
        if case_name.endswith(suffix):
            return case_name[: -len(suffix)], noise_code
    raise ValueError(f"Unable to parse case name: {case_name}")


def _list_cases() -> list[CaseMetadata]:
    cases: list[CaseMetadata] = []
    for pointwise_file in sorted(POINTWISE_DIR.glob("*_bias_decomposition.csv")):
        case_name = pointwise_file.stem.replace("_bias_decomposition", "")
        base_code, noise_code = _parse_case_name(case_name)
        is_noisy = noise_code != "CLEAN"
        source_dataset_file = (
            NOISY_DATASET_DIR / f"{case_name}_noise_dataset.csv"
            if is_noisy
            else BASE_DATASET_DIR / f"{base_code}_simulation_dataset.csv"
        )
        cases.append(
            CaseMetadata(
                case_name=case_name,
                base_dataset_code=base_code,
                noise_case_code=noise_code,
                pointwise_file=pointwise_file,
                source_dataset_file=source_dataset_file,
                is_noisy=is_noisy,
            )
        )

    def _order_key(item: CaseMetadata) -> tuple[int, int]:
        base_idx = BASE_DATASET_ORDER.index(item.base_dataset_code) if item.base_dataset_code in BASE_DATASET_ORDER else 999
        noise_idx = NOISE_CASE_ORDER.index(item.noise_case_code) if item.noise_case_code in NOISE_CASE_ORDER else 999
        return base_idx, noise_idx

    return sorted(cases, key=_order_key)


def _load_case_frame(meta: CaseMetadata) -> pd.DataFrame:
    pointwise_df = pd.read_csv(meta.pointwise_file)
    source_df = pd.read_csv(meta.source_dataset_file)
    merge_columns = [
        "sample_index",
        "OCV_discharge_v",
        "U1_true_v",
        "U2_true_v",
        "Ro_true_ohm",
        "R1_true_ohm",
        "R2_true_ohm",
        "C1_true_f",
        "C2_true_f",
    ]
    merged = pointwise_df.merge(
        source_df[merge_columns],
        on="sample_index",
        how="left",
        suffixes=("", "_source"),
        validate="one_to_one",
    )
    missing_columns = [column for column in merge_columns if column != "sample_index" and column not in merged.columns]
    if missing_columns:
        raise KeyError(f"Missing merged columns for {meta.case_name}: {missing_columns}")
    merged["case_name"] = meta.case_name
    merged["source_dataset_file"] = str(meta.source_dataset_file.relative_to(REPO_ROOT))
    return merged


def _vectorized_discharge_limit_current(
    df: pd.DataFrame,
    *,
    r0_values_ohm: pd.Series | np.ndarray,
    horizon_s: float,
    voltage_min_v: float,
    capacity_ah: float,
    coulombic_efficiency: float,
) -> tuple[np.ndarray, np.ndarray]:
    r0 = np.asarray(pd.to_numeric(r0_values_ohm, errors="coerce"), dtype=float)
    r1 = _safe_numeric(df["R1_true_ohm"]).to_numpy(dtype=float)
    r2 = _safe_numeric(df["R2_true_ohm"]).to_numpy(dtype=float)
    c1 = _safe_numeric(df["C1_true_f"]).to_numpy(dtype=float)
    c2 = _safe_numeric(df["C2_true_f"]).to_numpy(dtype=float)
    ocv = _safe_numeric(df["OCV_discharge_v"]).to_numpy(dtype=float)
    v1 = _safe_numeric(df["U1_true_v"]).to_numpy(dtype=float)
    v2 = _safe_numeric(df["U2_true_v"]).to_numpy(dtype=float)
    slope = _safe_numeric(df["s_z_v_per_soc"]).to_numpy(dtype=float)

    tau1 = np.maximum(r1 * c1, 1e-12)
    tau2 = np.maximum(r2 * c2, 1e-12)
    alpha1 = np.exp(-horizon_s / tau1)
    alpha2 = np.exp(-horizon_s / tau2)
    soc_gain = coulombic_efficiency * horizon_s / (capacity_ah * 3600.0)

    numerator = ocv - alpha1 * v1 - alpha2 * v2 - voltage_min_v
    effective_resistance = r0 + r1 * (1.0 - alpha1) + r2 * (1.0 - alpha2) + slope * soc_gain
    current = numerator / effective_resistance
    invalid = (~np.isfinite(current)) | (~np.isfinite(effective_resistance)) | (effective_resistance <= 1e-12)
    current[invalid] = np.nan
    current = np.clip(current, 0.0, SOP_CURRENT_CAP_A)
    return current, effective_resistance


def _calculate_excitation_metrics(df: pd.DataFrame, evaluation_mask: pd.Series) -> dict[str, float]:
    stable_df = df.loc[df["stable_raw_mask"].fillna(False)].copy()
    eval_df = df.loc[evaluation_mask].copy()
    metrics: dict[str, float] = {
        "eval_count": int(len(eval_df)),
        "current_rms_a": np.nan,
        "current_diff_rms_a": np.nan,
        "phi_lambda_min": np.nan,
        "phi_condition_number": np.nan,
    }
    if stable_df.empty:
        return metrics

    current = _safe_numeric(stable_df["current_meas_a"]).to_numpy(dtype=float)
    metrics["current_rms_a"] = float(np.sqrt(np.mean(np.square(current)))) if len(current) else np.nan
    if len(current) > 1:
        metrics["current_diff_rms_a"] = float(np.sqrt(np.mean(np.square(np.diff(current)))))

    if len(stable_df) < 3:
        return metrics

    voltage = _safe_numeric(stable_df["voltage_meas_v"]).to_numpy(dtype=float)
    phi = np.column_stack(
        [
            voltage[1:-1],
            voltage[:-2],
            np.ones(len(voltage) - 2, dtype=float),
            current[2:],
            current[1:-1],
            current[:-2],
        ]
    )
    gram = (phi.T @ phi) / float(len(phi))
    eigvals = np.linalg.eigvalsh(gram)
    metrics["phi_lambda_min"] = float(np.min(eigvals))
    positive_min = float(max(np.min(np.abs(eigvals)), 1e-12))
    metrics["phi_condition_number"] = float(np.max(np.abs(eigvals)) / positive_min)
    return metrics


def _augment_case_frame(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    horizon_s = float(config["sop"]["horizon_s"])
    voltage_min_v = float(config["sop"]["voltage_min_v"])
    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])

    true_current, true_reff = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["Ro_true_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    raw_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["r0_raw_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    final_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["r0_final_corrected_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    raw_conservative_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["r0_ci_high_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    raw_aggressive_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["r0_ci_low_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    final_conservative_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["final_ci_high_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )
    final_aggressive_current, _ = _vectorized_discharge_limit_current(
        df,
        r0_values_ohm=df["final_ci_low_ohm"],
        horizon_s=horizon_s,
        voltage_min_v=voltage_min_v,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
    )

    ocv = _safe_numeric(df["OCV_discharge_v"]).to_numpy(dtype=float)
    augmented = df.copy()
    augmented["sop_true_discharge_current_a"] = true_current
    augmented["sop_raw_discharge_current_a"] = raw_current
    augmented["sop_final_discharge_current_a"] = final_current
    augmented["sop_raw_conservative_current_a"] = raw_conservative_current
    augmented["sop_raw_aggressive_current_a"] = raw_aggressive_current
    augmented["sop_final_conservative_current_a"] = final_conservative_current
    augmented["sop_final_aggressive_current_a"] = final_aggressive_current
    augmented["sop_true_effective_resistance_ohm"] = true_reff

    augmented["sop_true_discharge_power_w"] = ocv * augmented["sop_true_discharge_current_a"]
    augmented["sop_raw_discharge_power_w"] = ocv * augmented["sop_raw_discharge_current_a"]
    augmented["sop_final_discharge_power_w"] = ocv * augmented["sop_final_discharge_current_a"]
    augmented["sop_active_mask"] = augmented["sop_true_discharge_current_a"] > ACTIVE_SOP_THRESHOLD_A
    augmented["raw_eval_mask"] = (
        augmented["stable_raw_mask"].fillna(False)
        & augmented["sop_active_mask"].fillna(False)
        & np.isfinite(augmented["sop_raw_discharge_current_a"])
    )
    augmented["final_eval_mask"] = (
        augmented["stable_final_mask"].fillna(False)
        & augmented["sop_active_mask"].fillna(False)
        & np.isfinite(augmented["sop_final_discharge_current_a"])
    )
    augmented["common_eval_mask"] = augmented["raw_eval_mask"] & augmented["final_eval_mask"]

    for prefix in ("raw", "final"):
        current_col = f"sop_{prefix}_discharge_current_a"
        conservative_col = f"sop_{prefix}_conservative_current_a"
        aggressive_col = f"sop_{prefix}_aggressive_current_a"
        current_error = _safe_numeric(augmented[current_col]) - _safe_numeric(augmented["sop_true_discharge_current_a"])
        power_error = _safe_numeric(augmented[f"sop_{prefix}_discharge_power_w"]) - _safe_numeric(
            augmented["sop_true_discharge_power_w"]
        )
        augmented[f"{prefix}_sop_current_error_a"] = current_error
        augmented[f"{prefix}_sop_power_error_w"] = power_error
        augmented[f"{prefix}_sop_current_abs_error_a"] = current_error.abs()
        augmented[f"{prefix}_sop_power_abs_error_w"] = power_error.abs()
        augmented[f"{prefix}_sop_current_rel_error_pct"] = 100.0 * current_error.abs() / _safe_numeric(
            augmented["sop_true_discharge_current_a"]
        ).replace(0.0, np.nan)
        augmented[f"{prefix}_sop_power_rel_error_pct"] = 100.0 * power_error.abs() / _safe_numeric(
            augmented["sop_true_discharge_power_w"]
        ).replace(0.0, np.nan)
        augmented[f"{prefix}_sop_ci_width_a"] = _safe_numeric(augmented[aggressive_col]) - _safe_numeric(
            augmented[conservative_col]
        )
        augmented[f"{prefix}_sop_ci_contains_true"] = (
            _safe_numeric(augmented[conservative_col]).le(_safe_numeric(augmented["sop_true_discharge_current_a"]))
            & _safe_numeric(augmented["sop_true_discharge_current_a"]).le(_safe_numeric(augmented[aggressive_col]))
        ).astype(int)

    augmented["sop_relative_sensitivity_pct_per_mohm"] = (
        100.0 * 1e-3 / _safe_numeric(augmented["sop_true_effective_resistance_ohm"])
    )
    return augmented


def _summarise_mode(df: pd.DataFrame, *, prefix: str, mask_col: str) -> dict[str, float]:
    subset = df.loc[df[mask_col].fillna(False)].copy()
    current_error_col = f"{prefix}_sop_current_error_a"
    power_error_col = f"{prefix}_sop_power_error_w"
    return {
        f"{prefix}_eval_count": int(len(subset)),
        f"{prefix}_sop_current_mae_a": _safe_mean(subset[f"{prefix}_sop_current_abs_error_a"]),
        f"{prefix}_sop_current_rmse_a": _safe_rmse(subset[current_error_col]),
        f"{prefix}_sop_current_bias_a": _safe_mean(subset[current_error_col]),
        f"{prefix}_sop_current_max_abs_error_a": _safe_max_abs(subset[current_error_col]),
        f"{prefix}_sop_power_mae_w": _safe_mean(subset[f"{prefix}_sop_power_abs_error_w"]),
        f"{prefix}_sop_power_rmse_w": _safe_rmse(subset[power_error_col]),
        f"{prefix}_sop_power_bias_w": _safe_mean(subset[power_error_col]),
        f"{prefix}_sop_mean_rel_error_pct": _safe_mean(subset[f"{prefix}_sop_current_rel_error_pct"]),
        f"{prefix}_sop_median_rel_error_pct": _safe_median(subset[f"{prefix}_sop_current_rel_error_pct"]),
        f"{prefix}_sop_ci_coverage_pct": 100.0 * _safe_mean(subset[f"{prefix}_sop_ci_contains_true"]),
        f"{prefix}_sop_median_ci_width_a": _safe_median(subset[f"{prefix}_sop_ci_width_a"]),
    }


def _summarise_case(df: pd.DataFrame) -> dict[str, object]:
    common_df = df.loc[df["common_eval_mask"].fillna(False)].copy()
    raw_df = df.loc[df["raw_eval_mask"].fillna(False)].copy()
    final_df = df.loc[df["final_eval_mask"].fillna(False)].copy()
    summary: dict[str, object] = {
        "case_name": str(df["case_name"].iloc[0]),
        "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
        "noise_case_code": str(df["noise_case_code"].iloc[0]),
        "noise_group": str(df["noise_group"].iloc[0]),
        "dataset_kind": str(df["dataset_kind"].iloc[0]),
        "dataset_file": str(df["dataset_file"].iloc[0]),
        "source_dataset_file": str(df["source_dataset_file"].iloc[0]),
        "num_rows": int(len(df)),
        "stable_raw_count": int(df["stable_raw_mask"].fillna(False).sum()),
        "stable_raw_ratio_pct": 100.0 * float(df["stable_raw_mask"].fillna(False).mean()),
        "stable_final_count": int(df["stable_final_mask"].fillna(False).sum()),
        "stable_final_ratio_pct": 100.0 * float(df["stable_final_mask"].fillna(False).mean()),
        "active_sop_count": int(df["sop_active_mask"].fillna(False).sum()),
        "active_sop_ratio_pct": 100.0 * float(df["sop_active_mask"].fillna(False).mean()),
        "common_eval_count": int(df["common_eval_mask"].fillna(False).sum()),
        "common_eval_ratio_pct": 100.0 * float(df["common_eval_mask"].fillna(False).mean()),
        "true_sop_median_current_a": _safe_median(common_df["sop_true_discharge_current_a"]),
        "true_sop_mean_current_a": _safe_mean(common_df["sop_true_discharge_current_a"]),
        "true_sop_median_power_w": _safe_median(common_df["sop_true_discharge_power_w"]),
        "true_sop_mean_power_w": _safe_mean(common_df["sop_true_discharge_power_w"]),
        "median_relative_sensitivity_pct_per_mohm": _safe_median(common_df["sop_relative_sensitivity_pct_per_mohm"]),
        "raw_dcr_mae_mohm": 1000.0 * _safe_mean(raw_df["raw_error_ohm"].abs()),
        "raw_dcr_ci_coverage_pct": 100.0 * _safe_mean(raw_df["raw_ci_contains_true"]),
        "final_dcr_mae_mohm": 1000.0 * _safe_mean(final_df["final_corrected_error_ohm"].abs()),
        "final_dcr_ci_coverage_pct": 100.0 * _safe_mean(final_df["final_ci_contains_true"]),
    }
    summary.update(_summarise_mode(df, prefix="raw", mask_col="common_eval_mask"))
    summary.update(_summarise_mode(df, prefix="final", mask_col="common_eval_mask"))
    summary["sop_current_mae_improvement_raw_to_final_a"] = (
        summary["raw_sop_current_mae_a"] - summary["final_sop_current_mae_a"]
        if np.isfinite(summary["raw_sop_current_mae_a"]) and np.isfinite(summary["final_sop_current_mae_a"])
        else np.nan
    )
    summary["sop_mean_rel_improvement_raw_to_final_pct"] = (
        summary["raw_sop_mean_rel_error_pct"] - summary["final_sop_mean_rel_error_pct"]
        if np.isfinite(summary["raw_sop_mean_rel_error_pct"]) and np.isfinite(summary["final_sop_mean_rel_error_pct"])
        else np.nan
    )
    summary["sop_ci_coverage_improvement_raw_to_final_pct"] = (
        summary["final_sop_ci_coverage_pct"] - summary["raw_sop_ci_coverage_pct"]
        if np.isfinite(summary["raw_sop_ci_coverage_pct"]) and np.isfinite(summary["final_sop_ci_coverage_pct"])
        else np.nan
    )
    summary.update(_calculate_excitation_metrics(df, df["common_eval_mask"]))
    return summary


def _rollup_by_base(summary_df: pd.DataFrame) -> pd.DataFrame:
    metric_columns = [
        "stable_raw_ratio_pct",
        "common_eval_count",
        "raw_dcr_mae_mohm",
        "raw_dcr_ci_coverage_pct",
        "true_sop_mean_current_a",
        "median_relative_sensitivity_pct_per_mohm",
        "raw_sop_mean_rel_error_pct",
        "raw_sop_median_rel_error_pct",
        "raw_sop_ci_coverage_pct",
        "final_sop_mean_rel_error_pct",
        "final_sop_median_rel_error_pct",
        "final_sop_ci_coverage_pct",
        "sop_mean_rel_improvement_raw_to_final_pct",
        "sop_ci_coverage_improvement_raw_to_final_pct",
        "current_rms_a",
        "current_diff_rms_a",
        "phi_lambda_min",
    ]
    grouped = summary_df.groupby("base_dataset_code", as_index=False)[metric_columns].median(numeric_only=True)
    grouped["base_dataset_order"] = grouped["base_dataset_code"].map(
        {code: idx for idx, code in enumerate(BASE_DATASET_ORDER)}
    ).fillna(999)
    return grouped.sort_values("base_dataset_order").drop(columns=["base_dataset_order"])


def _rollup_clean_cases(summary_df: pd.DataFrame) -> pd.DataFrame:
    clean_df = summary_df.loc[summary_df["noise_case_code"] == "CLEAN"].copy()
    clean_df["base_dataset_order"] = clean_df["base_dataset_code"].map(
        {code: idx for idx, code in enumerate(BASE_DATASET_ORDER)}
    ).fillna(999)
    return clean_df.sort_values("base_dataset_order").drop(columns=["base_dataset_order"])


def _build_b1_calibration_rows(case_frames: dict[str, pd.DataFrame], config: dict) -> pd.DataFrame:
    horizon_s = float(config["sop"]["horizon_s"])
    voltage_min_v = float(config["sop"]["voltage_min_v"])
    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])
    rows: list[dict[str, float | str]] = []
    labels = ["B1_CLEAN", "B1_ALL_NOISE"]
    bundle_map = {
        "B1_CLEAN": [case_frames["B1_CLEAN"]],
        "B1_ALL_NOISE": [case_frames[case_name] for case_name in B1_CASES if case_name in case_frames],
    }
    for bundle_label in labels:
        bundle_df = pd.concat(bundle_map[bundle_label], ignore_index=True)
        bundle_df = bundle_df.loc[bundle_df["raw_eval_mask"].fillna(False)].copy()
        for scale_factor in CALIBRATION_SCALE_GRID:
            low_r0 = _safe_numeric(bundle_df["r0_raw_ohm"]) - 1.96 * scale_factor * _safe_numeric(bundle_df["r0_std_ohm"])
            high_r0 = _safe_numeric(bundle_df["r0_raw_ohm"]) + 1.96 * scale_factor * _safe_numeric(bundle_df["r0_std_ohm"])
            dcr_contains_true = (low_r0 <= _safe_numeric(bundle_df["Ro_true_ohm"])) & (
                _safe_numeric(bundle_df["Ro_true_ohm"]) <= high_r0
            )
            conservative_current, _ = _vectorized_discharge_limit_current(
                bundle_df,
                r0_values_ohm=high_r0,
                horizon_s=horizon_s,
                voltage_min_v=voltage_min_v,
                capacity_ah=capacity_ah,
                coulombic_efficiency=coulombic_efficiency,
            )
            aggressive_current, _ = _vectorized_discharge_limit_current(
                bundle_df,
                r0_values_ohm=low_r0,
                horizon_s=horizon_s,
                voltage_min_v=voltage_min_v,
                capacity_ah=capacity_ah,
                coulombic_efficiency=coulombic_efficiency,
            )
            sop_contains_true = (conservative_current <= _safe_numeric(bundle_df["sop_true_discharge_current_a"])) & (
                _safe_numeric(bundle_df["sop_true_discharge_current_a"]) <= aggressive_current
            )
            rows.append(
                {
                    "bundle_label": bundle_label,
                    "scale_factor": float(scale_factor),
                    "raw_dcr_coverage_pct": 100.0 * float(np.mean(dcr_contains_true)),
                    "raw_sop_coverage_pct": 100.0 * float(np.mean(sop_contains_true)),
                    "count": int(len(bundle_df)),
                }
            )
    curve_df = pd.DataFrame(rows)
    for target in (90.0, 95.0):
        target_scale_rows: list[dict[str, float | str]] = []
        for bundle_label in labels:
            subset = curve_df.loc[curve_df["bundle_label"] == bundle_label].copy()
            reached = subset.loc[subset["raw_sop_coverage_pct"] >= target]
            target_scale_rows.append(
                {
                    "bundle_label": bundle_label,
                    "target_coverage_pct": target,
                    "required_scale_factor": float(reached["scale_factor"].iloc[0]) if not reached.empty else np.nan,
                }
            )
        curve_df = curve_df.merge(
            pd.DataFrame(target_scale_rows),
            on="bundle_label",
            how="left",
            suffixes=("", f"_target_{int(target)}"),
        )
    return curve_df


def _plot_heatmap(
    ax: plt.Axes,
    summary_df: pd.DataFrame,
    value_col: str,
    title: str,
    cbar_label: str,
    cmap: str,
    value_format: str = "{:.1f}",
) -> None:
    pivot = summary_df.pivot(index="base_dataset_code", columns="noise_case_code", values=value_col)
    pivot = pivot.reindex(index=BASE_DATASET_ORDER, columns=NOISE_CASE_ORDER)
    data = pivot.to_numpy(dtype=float)
    cmap_obj = plt.get_cmap(cmap).copy()
    cmap_obj.set_bad("#F2F2F2")
    masked = np.ma.masked_invalid(data)
    im = ax.imshow(masked, aspect="auto", cmap=cmap_obj)
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index)
    ax.set_title(title)
    ax.set_xlabel("Noise case")
    ax.set_ylabel("Base dataset")
    for row_idx in range(pivot.shape[0]):
        for col_idx in range(pivot.shape[1]):
            value = pivot.iloc[row_idx, col_idx]
            if np.isfinite(value):
                ax.text(col_idx, row_idx, value_format.format(value), ha="center", va="center", color="white", fontsize=7.1)
    colorbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    colorbar.set_label(cbar_label)


def _save_overview_figure(summary_df: pd.DataFrame) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.0), constrained_layout=True)
    axes_flat = axes.flatten()
    _plot_heatmap(
        axes_flat[0],
        summary_df,
        value_col="raw_sop_mean_rel_error_pct",
        title="Raw DCR -> SOP Relative Error",
        cbar_label="Mean relative error [%]",
        cmap="magma",
    )
    _plot_heatmap(
        axes_flat[1],
        summary_df,
        value_col="raw_sop_ci_coverage_pct",
        title="Raw SOP 95% CI Coverage",
        cbar_label="Coverage [%]",
        cmap="viridis",
    )
    _plot_heatmap(
        axes_flat[2],
        summary_df,
        value_col="sop_mean_rel_improvement_raw_to_final_pct",
        title="Final-Corrected Gain on SOP Error",
        cbar_label="Improvement [% points]",
        cmap="coolwarm",
        value_format="{:+.3f}",
    )
    _plot_heatmap(
        axes_flat[3],
        summary_df,
        value_col="sop_ci_coverage_improvement_raw_to_final_pct",
        title="Final-Corrected Gain on SOP Coverage",
        cbar_label="Coverage improvement [% points]",
        cmap="coolwarm",
        value_format="{:+.2f}",
    )
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        path = OUTPUT_FIGURE_DIR / f"dcr_to_sop_overview{suffix}"
        fig.savefig(path, bbox_inches="tight")
        outputs.append(path)
    plt.close(fig)
    return outputs


def _save_excitation_figure(summary_df: pd.DataFrame) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.2), constrained_layout=True)
    color_map = {
        "baseline": "#6D597A",
        "B1": "#1D3557",
        "B2": "#BC4749",
        "B3": "#2A9D8F",
        "B4": "#8D99AE",
    }
    plot_df = summary_df.dropna(subset=["raw_sop_mean_rel_error_pct"]).copy()
    plot_df = plot_df.loc[plot_df["raw_sop_mean_rel_error_pct"] > 0.0]

    for base_code, group_df in plot_df.groupby("base_dataset_code", sort=False):
        axes[0].scatter(
            group_df["current_diff_rms_a"],
            group_df["raw_sop_mean_rel_error_pct"],
            label=base_code,
            s=48,
            alpha=0.85,
            color=color_map.get(base_code, "#333333"),
            edgecolor="white",
            linewidth=0.45,
        )
        axes[1].scatter(
            np.clip(group_df["phi_lambda_min"], 1e-12, None),
            group_df["raw_sop_mean_rel_error_pct"],
            label=base_code,
            s=48,
            alpha=0.85,
            color=color_map.get(base_code, "#333333"),
            edgecolor="white",
            linewidth=0.45,
        )

    axes[0].set_xscale("log")
    axes[0].set_yscale("log")
    axes[0].axhspan(0.0, 5.0, color="#D8F3DC", alpha=0.55)
    axes[0].set_xlabel("Current variation RMS [A]")
    axes[0].set_ylabel("Raw SOP mean relative error [%]")
    axes[0].set_title("Excitation Amplitude vs SOP Error")

    axes[1].set_xscale("log")
    axes[1].set_yscale("log")
    axes[1].axhspan(0.0, 5.0, color="#D8F3DC", alpha=0.55)
    axes[1].set_xlabel(r"Min eigenvalue of $\Phi^T\Phi / N$")
    axes[1].set_ylabel("Raw SOP mean relative error [%]")
    axes[1].set_title("PE Index vs SOP Error")

    for ax in axes:
        ax.grid(True, which="both", alpha=0.25)
        ax.legend(loc="upper right")

    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        path = OUTPUT_FIGURE_DIR / f"dcr_to_sop_excitation_map{suffix}"
        fig.savefig(path, bbox_inches="tight")
        outputs.append(path)
    plt.close(fig)
    return outputs


def _save_b1_calibration_figure(curve_df: pd.DataFrame) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 4.8), constrained_layout=True)
    bundle_titles = {
        "B1_CLEAN": "B1 Clean Case",
        "B1_ALL_NOISE": "B1 All Noise Cases",
    }
    for ax, bundle_label in zip(axes, ("B1_CLEAN", "B1_ALL_NOISE")):
        subset = curve_df.loc[curve_df["bundle_label"] == bundle_label].copy()
        ax.plot(subset["scale_factor"], subset["raw_dcr_coverage_pct"], color="#1D3557", linewidth=1.8, label="DCR coverage")
        ax.plot(
            subset["scale_factor"],
            subset["raw_sop_coverage_pct"],
            color="#BC4749",
            linewidth=1.8,
            linestyle="--",
            label="SOP coverage",
        )
        ax.axhline(90.0, color="#666666", linestyle=":", linewidth=1.0)
        ax.axhline(95.0, color="#666666", linestyle="--", linewidth=1.0)
        reached_95 = subset.loc[subset["raw_sop_coverage_pct"] >= 95.0]
        if not reached_95.empty:
            scale_95 = float(reached_95["scale_factor"].iloc[0])
            ax.axvline(scale_95, color="#2A9D8F", linestyle=":", linewidth=1.2)
            ax.text(scale_95, 18.0, f"95% @ {scale_95:.1f}x", rotation=90, va="bottom", ha="right", fontsize=8.0)
        ax.set_xlim(float(subset["scale_factor"].min()), float(subset["scale_factor"].max()))
        ax.set_ylim(0.0, 100.0)
        ax.set_xlabel(r"Std scaling factor on $\hat{\sigma}_{R_0}$")
        ax.set_ylabel("Coverage [%]")
        ax.set_title(bundle_titles[bundle_label])
        ax.grid(True, alpha=0.25)
        ax.legend(loc="lower right")

    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        path = OUTPUT_FIGURE_DIR / f"b1_ci_calibration{suffix}"
        fig.savefig(path, bbox_inches="tight")
        outputs.append(path)
    plt.close(fig)
    return outputs


def main() -> None:
    config = load_config()
    OUTPUT_TABLE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    case_frames: dict[str, pd.DataFrame] = {}
    summary_rows: list[dict[str, object]] = []
    for meta in _list_cases():
        case_df = _augment_case_frame(_load_case_frame(meta), config)
        case_frames[meta.case_name] = case_df
        summary_rows.append(_summarise_case(case_df))
        print(f"[done] {meta.case_name} -> DCR->SOP propagation prepared")

    summary_df = pd.DataFrame(summary_rows)
    summary_df["base_dataset_order"] = summary_df["base_dataset_code"].map(
        {code: idx for idx, code in enumerate(BASE_DATASET_ORDER)}
    ).fillna(999)
    summary_df["noise_case_order"] = summary_df["noise_case_code"].map(
        {code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}
    ).fillna(999)
    summary_df = summary_df.sort_values(["base_dataset_order", "noise_case_order"]).drop(
        columns=["base_dataset_order", "noise_case_order"]
    )

    base_rollup_df = _rollup_by_base(summary_df)
    clean_rollup_df = _rollup_clean_cases(summary_df)
    calibration_curve_df = _build_b1_calibration_rows(case_frames, config)

    summary_path = OUTPUT_TABLE_DIR / "dcr_to_sop_case_summary.csv"
    base_rollup_path = OUTPUT_TABLE_DIR / "dcr_to_sop_base_rollup.csv"
    clean_rollup_path = OUTPUT_TABLE_DIR / "dcr_to_sop_clean_case_rollup.csv"
    calibration_path = OUTPUT_TABLE_DIR / "b1_ci_calibration_curve.csv"
    summary_df.to_csv(summary_path, index=False)
    base_rollup_df.to_csv(base_rollup_path, index=False)
    clean_rollup_df.to_csv(clean_rollup_path, index=False)
    calibration_curve_df.to_csv(calibration_path, index=False)

    figure_paths: list[Path] = []
    figure_paths.extend(_save_overview_figure(summary_df))
    figure_paths.extend(_save_excitation_figure(summary_df))
    figure_paths.extend(_save_b1_calibration_figure(calibration_curve_df))

    manifest_path = OUTPUT_TABLE_DIR / "dcr_to_sop_figure_manifest.csv"
    pd.DataFrame({"figure_file": [str(path.relative_to(REPO_ROOT)) for path in figure_paths]}).to_csv(
        manifest_path,
        index=False,
    )

    print(f"Saved case summary to: {summary_path.relative_to(REPO_ROOT)}")
    print(f"Saved base rollup to: {base_rollup_path.relative_to(REPO_ROOT)}")
    print(f"Saved clean-case rollup to: {clean_rollup_path.relative_to(REPO_ROOT)}")
    print(f"Saved calibration curve to: {calibration_path.relative_to(REPO_ROOT)}")
    print(f"Saved figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
