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
OUTPUT_ROOT = NOISE_ROOT / "error_analysis"
OUTPUT_IDENTIFICATION_DIR = OUTPUT_ROOT / "identification"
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
        try:
            preview = pd.read_csv(path, nrows=1)
            if "noise_group" in preview.columns and not preview.empty:
                noise_group = str(preview["noise_group"].iloc[0])
        except Exception:
            pass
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
        base_index = BASE_DATASET_ORDER.index(job.base_dataset_code) if job.base_dataset_code in BASE_DATASET_ORDER else 999
        case_index = NOISE_CASE_ORDER.index(job.noise_case_code) if job.noise_case_code in NOISE_CASE_ORDER else 999
        return base_index, case_index
    return sorted(jobs, key=_order_key)


def _canonicalize_dataset(job: DatasetJob) -> pd.DataFrame:
    df = pd.read_csv(job.dataset_file)
    if job.is_noisy:
        current_col = "I_meas_a"
        voltage_col = "U_meas_v"
    else:
        current_col = "I_true_a"
        voltage_col = "U_true_v"

    def _optional_numeric_column(column_name: str, default: float = 0.0) -> pd.Series:
        if column_name not in df.columns:
            return pd.Series(default, index=df.index, dtype=float)
        return pd.to_numeric(df[column_name], errors="coerce")

    working = pd.DataFrame(
        {
            "sample_index": pd.to_numeric(df["sample_index"], errors="coerce"),
            "time_s": pd.to_numeric(df["time_s"], errors="coerce"),
            "dt_s": _optional_numeric_column("dt_s"),
            "temperature_k": pd.to_numeric(df["temperature_k"], errors="coerce"),
            "soc": pd.to_numeric(df["SOC"], errors="coerce"),
            "soc_next": _optional_numeric_column("SOC_next"),
            "current_meas_a": pd.to_numeric(df[current_col], errors="coerce"),
            "voltage_meas_v": pd.to_numeric(df[voltage_col], errors="coerce"),
            "current_true_a": pd.to_numeric(df["I_true_a"], errors="coerce"),
            "voltage_true_v": pd.to_numeric(df["U_true_v"], errors="coerce"),
            "r0_true_ohm": pd.to_numeric(df["Ro_true_ohm"], errors="coerce"),
            "s_z_v_per_soc": _optional_numeric_column("s_z_v_per_soc", default=np.nan),
            "rho1": _optional_numeric_column("rho1", default=np.nan),
            "rho2": _optional_numeric_column("rho2", default=np.nan),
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


def _run_identification(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    forgetting_factor = float(config["identification"]["forgetting_factor"])
    initial_theta = np.array(config["identification"]["initial_theta"], dtype=float)
    initial_covariance_scale = float(config["identification"]["initial_covariance_scale"])
    z_score_95 = float(config["identification"]["z_score_95"])

    result = fit_rls_arx(
        voltage_v=df["voltage_meas_v"].to_numpy(dtype=float),
        current_a=df["current_meas_a"].to_numpy(dtype=float),
        forgetting_factor=forgetting_factor,
        initial_theta=initial_theta,
        initial_covariance_scale=initial_covariance_scale,
    )
    arx_df = result.to_frame()
    param_df = recover_ecm_params(result.theta, dt_s=1.0)
    uncertainty_df = estimate_r0_uncertainty(
        theta=result.theta,
        covariance=result.covariance,
        innovation=result.innovation,
        forgetting_factor=forgetting_factor,
        z_score=z_score_95,
    )

    merged = pd.concat([df.reset_index(drop=True), arx_df, param_df, uncertainty_df], axis=1)
    merged["direction"] = np.where(merged["current_meas_a"] >= 0.0, "discharge", "charge")
    merged["r0_error_ohm"] = pd.to_numeric(merged["r0_ohm"], errors="coerce") - merged["r0_true_ohm"]
    merged["abs_r0_error_ohm"] = merged["r0_error_ohm"].abs()
    merged["ci_width_ohm"] = pd.to_numeric(merged["r0_ci_high_ohm"], errors="coerce") - pd.to_numeric(
        merged["r0_ci_low_ohm"],
        errors="coerce",
    )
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
        & (pd.to_numeric(merged["r0_ohm"], errors="coerce") > 0.0)
        & (pd.to_numeric(merged["r0_ohm"], errors="coerce") < 0.05)
        & (pd.to_numeric(merged["r0_std_ohm"], errors="coerce") > 0.0)
        & (pd.to_numeric(merged["r0_std_ohm"], errors="coerce") < 0.05)
    )
    merged["region_label"] = _assign_slope_region_labels(merged["s_z_v_per_soc"])
    return merged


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
        return pd.DataFrame(
            [
                {
                    "base_dataset_code": str(df["base_dataset_code"].iloc[0]),
                    "noise_case_code": str(df["noise_case_code"].iloc[0]),
                    "noise_group": str(df["noise_group"].iloc[0]),
                    "region_label": "none",
                    "count": 0,
                    "mae_mohm": np.nan,
                    "rmse_mohm": np.nan,
                    "bias_mohm": np.nan,
                    "median_ci_width_mohm": np.nan,
                    "ci_coverage_pct": np.nan,
                }
            ]
        )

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
        [
            "base_dataset_code",
            "clean_mae_mohm",
            "clean_rmse_mohm",
            "clean_max_abs_error_mohm",
            "clean_ci_coverage_pct",
            "clean_median_ci_width_mohm",
            "clean_innovation_rmse_mv",
        ]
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
    metric_columns = [
        "mae_mohm",
        "rmse_mohm",
        "max_abs_error_mohm",
        "bias_mohm",
        "stable_ratio_pct",
        "ci_coverage_pct",
        "median_ci_width_mohm",
        "innovation_rmse_mv",
        "delta_mae_mohm_vs_clean",
        "delta_rmse_mohm_vs_clean",
        "delta_ci_coverage_pct_vs_clean",
        "delta_ci_width_mohm_vs_clean",
    ]
    grouped = summary_df.groupby(["noise_case_code", "noise_group"], as_index=False)[metric_columns].mean(numeric_only=True)
    grouped["noise_case_order"] = grouped["noise_case_code"].map(
        {code: idx for idx, code in enumerate(NOISE_CASE_ORDER)}
    ).fillna(999)
    return grouped.sort_values(["noise_case_order", "noise_case_code"]).drop(columns=["noise_case_order"])


def _plot_heatmap(
    ax: plt.Axes,
    summary_df: pd.DataFrame,
    value_col: str,
    title: str,
    cbar_label: str,
    value_format: str = "{:.2f}",
) -> None:
    pivot = summary_df.pivot(index="base_dataset_code", columns="noise_case_code", values=value_col)
    pivot = pivot.reindex(index=BASE_DATASET_ORDER, columns=NOISE_CASE_ORDER)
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


def _save_summary_figure(summary_df: pd.DataFrame, case_summary_df: pd.DataFrame) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.0), constrained_layout=True)
    axes_flat = axes.flatten()
    _plot_heatmap(
        axes_flat[0],
        summary_df,
        value_col="mae_mohm",
        title="R0 MAE Across Base Datasets and Noise Cases",
        cbar_label="MAE [mΩ]",
    )
    _plot_heatmap(
        axes_flat[1],
        summary_df,
        value_col="ci_coverage_pct",
        title="95% CI Coverage Across Base Datasets and Noise Cases",
        cbar_label="Coverage [%]",
    )
    _plot_case_bar(
        axes_flat[2],
        case_summary_df,
        metric_col="delta_mae_mohm_vs_clean",
        title="Average MAE Degradation vs Clean Reference",
        xlabel="ΔMAE [mΩ]",
        color="#BC4749",
    )
    _plot_case_bar(
        axes_flat[3],
        case_summary_df,
        metric_col="median_ci_width_mohm",
        title="Average Median 95% CI Width by Noise Case",
        xlabel="Median CI width [mΩ]",
        color="#1D3557",
    )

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

    summary_rows: list[dict[str, object]] = []
    region_frames: list[pd.DataFrame] = []
    jobs = _list_jobs()

    for job in jobs:
        canonical_df = _canonicalize_dataset(job)
        identified_df = _run_identification(canonical_df, config)
        output_path = OUTPUT_IDENTIFICATION_DIR / f"{job.base_dataset_code}_{job.noise_case_code}_identification.csv"
        identified_df.to_csv(output_path, index=False)
        summary_rows.append(_summarise_case(identified_df))
        region_frames.append(_build_region_summary(identified_df))
        print(f"[done] {job.base_dataset_code} + {job.noise_case_code} -> {output_path.relative_to(REPO_ROOT)}")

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

    figure_paths = _save_summary_figure(summary_with_delta_df, case_summary_df)
    manifest_path = OUTPUT_TABLE_DIR / "noise_error_figure_manifest.csv"
    pd.DataFrame({"figure_file": [str(path.relative_to(REPO_ROOT)) for path in figure_paths]}).to_csv(
        manifest_path,
        index=False,
    )

    print(f"Saved case summary to: {summary_path.relative_to(REPO_ROOT)}")
    print(f"Saved degradation summary to: {summary_with_delta_path.relative_to(REPO_ROOT)}")
    print(f"Saved region summary to: {region_summary_path.relative_to(REPO_ROOT)}")
    print(f"Saved noise-case rollup to: {case_summary_path.relative_to(REPO_ROOT)}")
    print(f"Saved figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
