from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[2]
ECM_ROOT = REPO_ROOT / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from scripts._common import load_config
from src.identification.ecm_param_recovery import recover_ecm_params
from src.identification.rls_arx import fit_rls_arx
from src.identification.uncertainty import estimate_r0_uncertainty


NOISE_ROOT = Path(__file__).resolve().parent
BASE_DATASET_DIR = REPO_ROOT / "Simulation" / "experiment_checklist" / "datasets"
NOISY_DATASET_DIR = NOISE_ROOT / "datasets"
OUTPUT_ROOT = NOISE_ROOT / "error_analysis" / "bias_decomposition"
POINTWISE_DIR = OUTPUT_ROOT / "pointwise"
TABLE_DIR = OUTPUT_ROOT / "tables"
FIGURE_DIR = OUTPUT_ROOT / "figures"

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
REPRESENTATIVE_CASES = ["B1_CLEAN", "B1_U_HIGH", "B2_CLEAN", "B3_CLEAN", "B4_CLEAN"]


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


def _safe_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _global_autocorr(values: np.ndarray, lag: int) -> float:
    if len(values) <= lag + 2:
        return np.nan
    x = values[lag:]
    y = values[:-lag]
    x = x - np.mean(x)
    y = y - np.mean(y)
    denom = float(np.sqrt(np.sum(x * x) * np.sum(y * y)))
    if denom <= 1e-12:
        return np.nan
    return float(np.sum(x * y) / denom)


def _list_jobs() -> list[DatasetJob]:
    jobs: list[DatasetJob] = []
    for path in sorted(BASE_DATASET_DIR.glob("*_simulation_dataset.csv")):
        if path.name == "simulation_manifest.csv":
            continue
        base_code = path.name.replace("_simulation_dataset.csv", "")
        jobs.append(
            DatasetJob(
                base_dataset_code=base_code,
                noise_case_code="CLEAN",
                noise_group="reference_clean",
                dataset_file=path,
                is_noisy=False,
            )
        )

    for path in sorted(NOISY_DATASET_DIR.glob("*_noise_dataset.csv")):
        filename = path.name
        suffix = "_noise_dataset.csv"
        base_code = "unknown"
        case_code = filename.removesuffix(suffix)
        for candidate in sorted(BASE_DATASET_ORDER, key=len, reverse=True):
            prefix = f"{candidate}_"
            if filename.startswith(prefix) and filename.endswith(suffix):
                base_code = candidate
                case_code = filename[len(prefix) : -len(suffix)]
                break

        noise_group = "unknown"
        preview = pd.read_csv(path, nrows=1)
        if "noise_group" in preview.columns and not preview.empty:
            noise_group = str(preview["noise_group"].iloc[0])
        jobs.append(
            DatasetJob(
                base_dataset_code=base_code,
                noise_case_code=case_code,
                noise_group=noise_group,
                dataset_file=path,
                is_noisy=True,
            )
        )

    def _order_key(job: DatasetJob) -> tuple[int, int]:
        base_idx = BASE_DATASET_ORDER.index(job.base_dataset_code) if job.base_dataset_code in BASE_DATASET_ORDER else 999
        case_idx = NOISE_CASE_ORDER.index(job.noise_case_code) if job.noise_case_code in NOISE_CASE_ORDER else 999
        return base_idx, case_idx

    return sorted(jobs, key=_order_key)


def _canonicalize_dataset(job: DatasetJob) -> pd.DataFrame:
    df = pd.read_csv(job.dataset_file)
    current_col = "I_meas_a" if job.is_noisy else "I_true_a"
    voltage_col = "U_meas_v" if job.is_noisy else "U_true_v"

    def _optional_numeric(column_name: str, default: float = np.nan) -> pd.Series:
        if column_name not in df.columns:
            return pd.Series(default, index=df.index, dtype=float)
        return _safe_numeric(df[column_name])

    working = pd.DataFrame(
        {
            "sample_index": _safe_numeric(df["sample_index"]),
            "time_s": _safe_numeric(df["time_s"]),
            "dt_s": _optional_numeric("dt_s", default=1.0),
            "temperature_k": _safe_numeric(df["temperature_k"]),
            "soc": _safe_numeric(df["SOC"]),
            "current_meas_a": _safe_numeric(df[current_col]),
            "voltage_meas_v": _safe_numeric(df[voltage_col]),
            "current_true_a": _safe_numeric(df["I_true_a"]),
            "voltage_true_v": _safe_numeric(df["U_true_v"]),
            "r0_true_ohm": _safe_numeric(df["Ro_true_ohm"]),
            "s_z_v_per_soc": _optional_numeric("s_z_v_per_soc"),
            "rho1": _optional_numeric("rho1"),
            "rho2": _optional_numeric("rho2"),
            "u_outlier_flag": _optional_numeric("U_outlier_flag", default=0.0).fillna(0.0).astype(int),
            "i_outlier_flag": _optional_numeric("I_outlier_flag", default=0.0).fillna(0.0).astype(int),
        }
    )
    working["base_dataset_code"] = job.base_dataset_code
    working["noise_case_code"] = job.noise_case_code
    working["noise_group"] = job.noise_group
    working["dataset_kind"] = "noisy" if job.is_noisy else "clean"
    working["dataset_file"] = str(job.dataset_file.relative_to(REPO_ROOT))
    working["current_noise_a"] = working["current_meas_a"] - working["current_true_a"]
    working["voltage_noise_v"] = working["voltage_meas_v"] - working["voltage_true_v"]
    return working.dropna(subset=["sample_index", "current_meas_a", "voltage_meas_v", "r0_true_ohm"]).reset_index(drop=True)


def _effective_autocorr_columns(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    rho1 = _safe_numeric(df["rho1"])
    rho2 = _safe_numeric(df["rho2"])
    current = _safe_numeric(df["current_meas_a"]).to_numpy(dtype=float)
    current_std = float(np.nanstd(current))
    if current_std <= 1e-10:
        fallback_rho1 = 1.0
        fallback_rho2 = 1.0
    else:
        fallback_rho1 = _global_autocorr(current, lag=1)
        fallback_rho2 = _global_autocorr(current, lag=2)
        if not np.isfinite(fallback_rho1):
            fallback_rho1 = 0.0
        if not np.isfinite(fallback_rho2):
            fallback_rho2 = 0.0
    rho1 = rho1.ffill().bfill().fillna(fallback_rho1)
    rho2 = rho2.ffill().bfill().fillna(fallback_rho2)
    return rho1.astype(float), rho2.astype(float)


def _assign_region_label(slope_series: pd.Series) -> pd.Series:
    abs_slope = _safe_numeric(slope_series).abs()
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


def _build_case_frame(job: DatasetJob, config: dict) -> pd.DataFrame:
    dataset_df = _canonicalize_dataset(job)
    result = fit_rls_arx(
        voltage_v=dataset_df["voltage_meas_v"].to_numpy(dtype=float),
        current_a=dataset_df["current_meas_a"].to_numpy(dtype=float),
        forgetting_factor=float(config["identification"]["forgetting_factor"]),
        initial_theta=np.array(config["identification"]["initial_theta"], dtype=float),
        initial_covariance_scale=float(config["identification"]["initial_covariance_scale"]),
    )
    arx_df = result.to_frame()
    param_df = recover_ecm_params(result.theta, dt_s=1.0)
    uncertainty_df = estimate_r0_uncertainty(
        theta=result.theta,
        covariance=result.covariance,
        innovation=result.innovation,
        forgetting_factor=float(config["identification"]["forgetting_factor"]),
        z_score=float(config["identification"]["z_score_95"]),
    )
    merged = pd.concat([dataset_df, arx_df, param_df, uncertainty_df], axis=1)
    merged["direction"] = np.where(merged["current_meas_a"] >= 0.0, "discharge", "charge")

    dt_s = float(_safe_numeric(merged["dt_s"]).median())
    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])
    gamma = coulombic_efficiency * dt_s / (capacity_ah * 3600.0)

    rho1_eff, rho2_eff = _effective_autocorr_columns(merged)
    merged["rho1_effective"] = rho1_eff
    merged["rho2_effective"] = rho2_eff
    merged["d_term"] = 1.0 - _safe_numeric(merged["a1"]) - _safe_numeric(merged["a2"])
    merged["gamma_soc_per_a"] = gamma

    merged["delta_struct_ohm"] = (
        gamma
        * _safe_numeric(merged["s_z_v_per_soc"]).fillna(0.0)
        * (
            1.0
            + (1.0 - _safe_numeric(merged["a1"]).fillna(0.0)) * merged["rho1_effective"]
            + merged["d_term"] * merged["rho2_effective"]
        )
    )

    sigma_u2 = float(np.nanvar(merged["voltage_noise_v"].to_numpy(dtype=float), ddof=0))
    sigma_i2 = float(np.nanvar(merged["current_noise_a"].to_numpy(dtype=float), ddof=0))
    sigma_nphi = np.diag([sigma_u2, sigma_u2, 0.0, sigma_i2, sigma_i2, sigma_i2])
    delta_eiv = np.full(len(merged), np.nan, dtype=float)
    for idx in range(len(merged)):
        cov_k = result.covariance[idx]
        theta_k = result.theta[idx]
        correction = cov_k @ sigma_nphi @ theta_k
        delta_eiv[idx] = float(correction[3])
    merged["delta_eiv_ohm"] = delta_eiv

    merged["r0_raw_ohm"] = _safe_numeric(merged["r0_ohm"])
    merged["r0_struct_corrected_ohm"] = merged["r0_raw_ohm"] - merged["delta_struct_ohm"]
    merged["r0_final_corrected_ohm"] = merged["r0_struct_corrected_ohm"] - merged["delta_eiv_ohm"]

    merged["raw_error_ohm"] = merged["r0_raw_ohm"] - merged["r0_true_ohm"]
    merged["struct_corrected_error_ohm"] = merged["r0_struct_corrected_ohm"] - merged["r0_true_ohm"]
    merged["final_corrected_error_ohm"] = merged["r0_final_corrected_ohm"] - merged["r0_true_ohm"]
    merged["predicted_total_bias_ohm"] = merged["delta_struct_ohm"] + merged["delta_eiv_ohm"]
    merged["random_residual_ohm"] = merged["raw_error_ohm"] - merged["predicted_total_bias_ohm"]

    z_score = float(config["identification"]["z_score_95"])
    merged["raw_ci_contains_true"] = (
        _safe_numeric(merged["r0_ci_low_ohm"]).le(merged["r0_true_ohm"])
        & _safe_numeric(merged["r0_ci_high_ohm"]).ge(merged["r0_true_ohm"])
    ).astype(int)
    merged["struct_ci_low_ohm"] = merged["r0_struct_corrected_ohm"] - z_score * _safe_numeric(merged["r0_std_ohm"])
    merged["struct_ci_high_ohm"] = merged["r0_struct_corrected_ohm"] + z_score * _safe_numeric(merged["r0_std_ohm"])
    merged["final_ci_low_ohm"] = merged["r0_final_corrected_ohm"] - z_score * _safe_numeric(merged["r0_std_ohm"])
    merged["final_ci_high_ohm"] = merged["r0_final_corrected_ohm"] + z_score * _safe_numeric(merged["r0_std_ohm"])
    merged["struct_ci_contains_true"] = (
        merged["struct_ci_low_ohm"].le(merged["r0_true_ohm"])
        & merged["struct_ci_high_ohm"].ge(merged["r0_true_ohm"])
    ).astype(int)
    merged["final_ci_contains_true"] = (
        merged["final_ci_low_ohm"].le(merged["r0_true_ohm"])
        & merged["final_ci_high_ohm"].ge(merged["r0_true_ohm"])
    ).astype(int)

    std = _safe_numeric(merged["r0_std_ohm"])
    merged["stable_raw_mask"] = (
        merged["r0_raw_ohm"].notna()
        & np.isfinite(merged["r0_raw_ohm"])
        & np.isfinite(std)
        & (merged["r0_raw_ohm"] > 0.0)
        & (merged["r0_raw_ohm"] < 0.05)
        & (std > 0.0)
        & (std < 0.05)
    )
    merged["stable_struct_mask"] = (
        merged["r0_struct_corrected_ohm"].notna()
        & np.isfinite(merged["r0_struct_corrected_ohm"])
        & np.isfinite(std)
        & (merged["r0_struct_corrected_ohm"] > 0.0)
        & (merged["r0_struct_corrected_ohm"] < 0.05)
        & (std > 0.0)
        & (std < 0.05)
    )
    merged["stable_final_mask"] = (
        merged["r0_final_corrected_ohm"].notna()
        & np.isfinite(merged["r0_final_corrected_ohm"])
        & np.isfinite(std)
        & (merged["r0_final_corrected_ohm"] > 0.0)
        & (merged["r0_final_corrected_ohm"] < 0.05)
        & (std > 0.0)
        & (std < 0.05)
    )
    merged["region_label"] = _assign_region_label(merged["s_z_v_per_soc"])
    merged["sigma_u2_v2"] = sigma_u2
    merged["sigma_i2_a2"] = sigma_i2
    return merged


def _safe_mean(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(numeric.mean()) if not numeric.empty else np.nan


def _safe_rmse(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(np.sqrt(np.mean(np.square(numeric.to_numpy(dtype=float))))) if not numeric.empty else np.nan


def _safe_max_abs(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna().abs()
    return float(numeric.max()) if not numeric.empty else np.nan


def _safe_median(series: pd.Series) -> float:
    numeric = _safe_numeric(series).dropna()
    return float(numeric.median()) if not numeric.empty else np.nan


def _summarise_estimate_mode(df: pd.DataFrame, value_col: str, error_col: str, stable_mask_col: str, ci_contains_col: str) -> dict[str, float]:
    subset = df.loc[df[stable_mask_col]].copy()
    return {
        f"{value_col}_stable_ratio_pct": 100.0 * float(df[stable_mask_col].mean()),
        f"{value_col}_mae_mohm": 1000.0 * _safe_mean(_safe_numeric(subset[error_col]).abs()),
        f"{value_col}_rmse_mohm": 1000.0 * _safe_rmse(subset[error_col]),
        f"{value_col}_max_abs_error_mohm": 1000.0 * _safe_max_abs(subset[error_col]),
        f"{value_col}_bias_mohm": 1000.0 * _safe_mean(subset[error_col]),
        f"{value_col}_ci_coverage_pct": 100.0 * _safe_mean(subset[ci_contains_col]),
    }


def _summarise_case(df: pd.DataFrame) -> dict[str, object]:
    stable_raw_df = df.loc[df["stable_raw_mask"]].copy()
    bias_eval_df = stable_raw_df if not stable_raw_df.empty else df
    row: dict[str, object] = {
        "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
        "noise_case_code": str(df["noise_case_code"].iloc[0]),
        "noise_group": str(df["noise_group"].iloc[0]),
        "dataset_kind": str(df["dataset_kind"].iloc[0]),
        "dataset_file": str(df["dataset_file"].iloc[0]),
        "num_rows": len(df),
        "sigma_u2_v2": float(df["sigma_u2_v2"].iloc[0]),
        "sigma_i2_a2": float(df["sigma_i2_a2"].iloc[0]),
        "delta_struct_median_mohm": 1000.0 * _safe_median(bias_eval_df["delta_struct_ohm"]),
        "delta_eiv_median_mohm": 1000.0 * _safe_median(bias_eval_df["delta_eiv_ohm"]),
        "predicted_bias_median_mohm": 1000.0 * _safe_median(bias_eval_df["predicted_total_bias_ohm"]),
        "empirical_bias_median_mohm": 1000.0 * _safe_median(bias_eval_df["raw_error_ohm"]),
        "bias_residual_rmse_mohm": 1000.0 * _safe_rmse(bias_eval_df["random_residual_ohm"]),
        "median_ci_width_mohm": 1000.0 * _safe_median(_safe_numeric(df["r0_ci_high_ohm"]) - _safe_numeric(df["r0_ci_low_ohm"])),
        "innovation_rmse_mv": 1000.0 * _safe_rmse(df["innovation_v"]),
    }
    row.update(_summarise_estimate_mode(df, "raw", "raw_error_ohm", "stable_raw_mask", "raw_ci_contains_true"))
    row.update(_summarise_estimate_mode(df, "struct_corrected", "struct_corrected_error_ohm", "stable_struct_mask", "struct_ci_contains_true"))
    row.update(_summarise_estimate_mode(df, "final_corrected", "final_corrected_error_ohm", "stable_final_mask", "final_ci_contains_true"))
    row["mae_improvement_raw_to_final_mohm"] = row["raw_mae_mohm"] - row["final_corrected_mae_mohm"]
    row["rmse_improvement_raw_to_final_mohm"] = row["raw_rmse_mohm"] - row["final_corrected_rmse_mohm"]
    row["coverage_improvement_raw_to_final_pct"] = row["final_corrected_ci_coverage_pct"] - row["raw_ci_coverage_pct"]
    return row


def _build_region_rows(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for region_label, region_df in df.groupby("region_label", sort=False):
        row = {
            "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
            "noise_case_code": str(df["noise_case_code"].iloc[0]),
            "noise_group": str(df["noise_group"].iloc[0]),
            "region_label": region_label,
            "count": int(len(region_df)),
            "delta_struct_median_mohm": 1000.0 * _safe_median(region_df["delta_struct_ohm"]),
            "delta_eiv_median_mohm": 1000.0 * _safe_median(region_df["delta_eiv_ohm"]),
            "raw_mae_mohm": 1000.0 * _safe_mean(_safe_numeric(region_df.loc[region_df["stable_raw_mask"], "raw_error_ohm"]).abs()),
            "final_mae_mohm": 1000.0 * _safe_mean(_safe_numeric(region_df.loc[region_df["stable_final_mask"], "final_corrected_error_ohm"]).abs()),
            "raw_bias_mohm": 1000.0 * _safe_mean(region_df.loc[region_df["stable_raw_mask"], "raw_error_ohm"]),
            "final_bias_mohm": 1000.0 * _safe_mean(region_df.loc[region_df["stable_final_mask"], "final_corrected_error_ohm"]),
        }
        rows.append(row)
    return pd.DataFrame(rows)


def _sort_summary_df(df: pd.DataFrame) -> pd.DataFrame:
    working = df.copy()
    working["base_dataset_order"] = working["base_dataset_code"].map(
        {code: idx for idx, code in enumerate(BASE_DATASET_ORDER)}
    ).fillna(999)
    working["noise_case_order"] = working["noise_case_code"].map(
        {code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}
    ).fillna(999)
    return working.sort_values(["base_dataset_order", "noise_case_order"]).drop(columns=["base_dataset_order", "noise_case_order"])


def _plot_heatmap(ax: plt.Axes, summary_df: pd.DataFrame, value_col: str, title: str, cbar_label: str) -> None:
    pivot = summary_df.pivot(index="base_dataset_code", columns="noise_case_code", values=value_col)
    pivot = pivot.reindex(index=BASE_DATASET_ORDER, columns=NOISE_CASE_ORDER)
    im = ax.imshow(pivot.to_numpy(dtype=float), aspect="auto", cmap="viridis")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index)
    ax.set_xlabel("Noise case")
    ax.set_ylabel("Base dataset")
    ax.set_title(title)
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            value = pivot.iloc[i, j]
            if np.isfinite(value):
                ax.text(j, i, f"{value:.2f}", ha="center", va="center", color="white", fontsize=7.0)
    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label(cbar_label)


def _build_summary_figure(summary_df: pd.DataFrame) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.0), constrained_layout=True)
    axes_flat = axes.flatten()
    _plot_heatmap(
        axes_flat[0],
        summary_df,
        value_col="raw_mae_mohm",
        title="Raw R0 MAE",
        cbar_label="MAE [mΩ]",
    )
    _plot_heatmap(
        axes_flat[1],
        summary_df,
        value_col="final_corrected_mae_mohm",
        title="Final-Corrected R0 MAE",
        cbar_label="MAE [mΩ]",
    )
    _plot_heatmap(
        axes_flat[2],
        summary_df,
        value_col="mae_improvement_raw_to_final_mohm",
        title="MAE Improvement: Raw to Final-Corrected",
        cbar_label="Improvement [mΩ]",
    )
    _plot_heatmap(
        axes_flat[3],
        summary_df,
        value_col="final_corrected_ci_coverage_pct",
        title="Final-Corrected 95% CI Coverage",
        cbar_label="Coverage [%]",
    )
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = FIGURE_DIR / f"bias_decomposition_summary{suffix}"
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def _plot_representative_trajectories(case_frames: dict[str, pd.DataFrame]) -> list[Path]:
    apply_style()
    available_cases = [case for case in REPRESENTATIVE_CASES if case in case_frames]
    fig, axes = plt.subplots(len(available_cases), 1, figsize=(13.0, 3.0 * len(available_cases)), constrained_layout=True)
    axes_array = np.atleast_1d(axes)
    for ax, case_name in zip(axes_array, available_cases):
        df = case_frames[case_name]
        time_s = _safe_numeric(df["time_s"])
        raw_mohm = 1000.0 * _safe_numeric(df["r0_raw_ohm"])
        final_mohm = 1000.0 * _safe_numeric(df["r0_final_corrected_ohm"])
        true_mohm = 1000.0 * _safe_numeric(df["r0_true_ohm"])
        final_low = 1000.0 * _safe_numeric(df["final_ci_low_ohm"])
        final_high = 1000.0 * _safe_numeric(df["final_ci_high_ohm"])
        stable_final = df["stable_final_mask"].astype(bool)
        if stable_final.any():
            ax.fill_between(
                time_s[stable_final],
                final_low[stable_final],
                final_high[stable_final],
                color="#A8DADC",
                alpha=0.35,
                label="Final-corrected 95% CI",
            )
        ax.plot(time_s, true_mohm, color="#1D3557", linewidth=1.4, label="True R0")
        ax.plot(time_s, raw_mohm, color="#BC4749", linewidth=0.95, alpha=0.85, label="Raw estimate")
        ax.plot(time_s, final_mohm, color="#0B6E4F", linewidth=1.0, alpha=0.9, label="Final corrected")
        ax.set_title(case_name.replace("_", " | "))
        ax.set_xlabel("Time [s]")
        ax.set_ylabel(r"$R_0$ [m$\Omega$]")
        ax.legend(loc="upper right", ncol=4)
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = FIGURE_DIR / f"bias_decomposition_representative_trajectories{suffix}"
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def main() -> None:
    config = load_config()
    POINTWISE_DIR.mkdir(parents=True, exist_ok=True)
    TABLE_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    summary_rows: list[dict[str, object]] = []
    region_frames: list[pd.DataFrame] = []
    case_frames: dict[str, pd.DataFrame] = {}
    jobs = _list_jobs()

    for job in jobs:
        case_name = f"{job.base_dataset_code}_{job.noise_case_code}"
        case_df = _build_case_frame(job, config)
        case_frames[case_name] = case_df
        output_path = POINTWISE_DIR / f"{case_name}_bias_decomposition.csv"
        case_df.to_csv(output_path, index=False)
        summary_rows.append(_summarise_case(case_df))
        region_frames.append(_build_region_rows(case_df))
        print(f"[done] {case_name} -> {output_path.relative_to(REPO_ROOT)}")

    summary_df = _sort_summary_df(pd.DataFrame(summary_rows))
    region_df = _sort_summary_df(pd.concat(region_frames, ignore_index=True))
    rollup_df = (
        summary_df.groupby(["noise_case_code", "noise_group"], as_index=False)[
            [
                "raw_mae_mohm",
                "final_corrected_mae_mohm",
                "mae_improvement_raw_to_final_mohm",
                "raw_ci_coverage_pct",
                "final_corrected_ci_coverage_pct",
                "delta_struct_median_mohm",
                "delta_eiv_median_mohm",
                "bias_residual_rmse_mohm",
            ]
        ]
        .mean(numeric_only=True)
    )
    rollup_df["noise_case_order"] = rollup_df["noise_case_code"].map(
        {code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}
    ).fillna(999)
    rollup_df = rollup_df.sort_values(["noise_case_order", "noise_case_code"]).drop(columns=["noise_case_order"])

    summary_path = TABLE_DIR / "bias_decomposition_case_summary.csv"
    region_path = TABLE_DIR / "bias_decomposition_region_summary.csv"
    rollup_path = TABLE_DIR / "bias_decomposition_noise_case_rollup.csv"
    summary_df.to_csv(summary_path, index=False)
    region_df.to_csv(region_path, index=False)
    rollup_df.to_csv(rollup_path, index=False)

    figure_paths = []
    figure_paths.extend(_build_summary_figure(summary_df))
    figure_paths.extend(_plot_representative_trajectories(case_frames))
    manifest_path = TABLE_DIR / "bias_decomposition_figure_manifest.csv"
    pd.DataFrame({"figure_file": [str(path.relative_to(REPO_ROOT)) for path in figure_paths]}).to_csv(
        manifest_path,
        index=False,
    )

    print(f"Saved case summary to: {summary_path.relative_to(REPO_ROOT)}")
    print(f"Saved region summary to: {region_path.relative_to(REPO_ROOT)}")
    print(f"Saved noise-case rollup to: {rollup_path.relative_to(REPO_ROOT)}")
    print(f"Saved figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
