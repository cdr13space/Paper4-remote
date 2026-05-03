from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from _common import ensure_output_dirs, load_config
from src.identification.ecm_param_recovery import recover_ecm_params
from src.identification.rls_arx import fit_rls_arx
from src.identification.uncertainty import estimate_r0_uncertainty
from src.preprocessing.data_loader import load_identification_series
from src.utils.io_utils import resolve_path, write_table


SIGMA_U_LEVELS_MV = [0.0, 1.0, 2.0, 5.0, 10.0]
SIGMA_I_LEVELS_MA = [0.0, 1.0, 5.0, 10.0, 20.0]
N_REPEATS = 3


def apply_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": 10.5,
            "axes.titlesize": 12,
            "axes.labelsize": 10.5,
            "axes.linewidth": 0.8,
            "axes.grid": True,
            "grid.color": "#D0D4DA",
            "grid.linewidth": 0.6,
            "grid.alpha": 0.7,
            "legend.frameon": False,
            "legend.fontsize": 9.0,
            "xtick.labelsize": 9.2,
            "ytick.labelsize": 9.2,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


def save_figure(fig: plt.Figure, figures_dir: Path, stem: str) -> list[Path]:
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = resolve_path(figures_dir / f"{stem}{suffix}")
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def stable_mask(df: pd.DataFrame) -> pd.Series:
    r0 = pd.to_numeric(df["r0_ohm"], errors="coerce")
    r0_std = pd.to_numeric(df["r0_std_ohm"], errors="coerce")
    ci_low = pd.to_numeric(df["r0_ci_low_ohm"], errors="coerce")
    ci_high = pd.to_numeric(df["r0_ci_high_ohm"], errors="coerce")
    return (
        r0.notna()
        & np.isfinite(r0)
        & np.isfinite(r0_std)
        & np.isfinite(ci_low)
        & np.isfinite(ci_high)
        & (r0 > 0.0)
        & (r0 < 0.05)
        & (r0_std > 0.0)
        & (r0_std < 0.05)
    )


def run_identification(
    voltage_v: np.ndarray,
    current_a: np.ndarray,
    soc: np.ndarray,
    temperature_k: np.ndarray,
    forgetting_factor: float,
    initial_theta: np.ndarray,
    initial_covariance_scale: float,
    z_score_95: float,
) -> pd.DataFrame:
    result = fit_rls_arx(
        voltage_v=voltage_v,
        current_a=current_a,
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
    merged = pd.concat(
        [
            pd.DataFrame(
                {
                    "sample_index": np.arange(len(voltage_v), dtype=int),
                    "soc": soc,
                    "temperature_k": temperature_k,
                    "current_a": current_a,
                    "voltage_v": voltage_v,
                }
            ),
            arx_df,
            param_df,
            uncertainty_df,
        ],
        axis=1,
    )
    merged["direction"] = np.where(current_a >= 0.0, "discharge", "charge")
    return merged


def summarise_case(df: pd.DataFrame, baseline_df: pd.DataFrame | None = None) -> dict[str, float]:
    innovation = pd.to_numeric(df["innovation_v"], errors="coerce").dropna().to_numpy()
    stable = stable_mask(df)
    stable_df = df.loc[stable].copy()

    summary: dict[str, float] = {
        "stable_count": float(int(stable.sum())),
        "stable_ratio_pct": 100.0 * float(stable.mean()),
        "innovation_rmse_mv": float(np.sqrt(np.mean(np.square(innovation)))) * 1000.0 if innovation.size else np.nan,
        "innovation_mae_mv": float(np.mean(np.abs(innovation))) * 1000.0 if innovation.size else np.nan,
        "median_r0_mohm": np.nan,
        "median_r0_std_mohm": np.nan,
        "median_ci_width_mohm": np.nan,
        "p95_ci_width_mohm": np.nan,
        "median_abs_delta_r0_vs_baseline_mohm": np.nan,
    }
    if stable_df.empty:
        return summary

    r0 = 1000.0 * pd.to_numeric(stable_df["r0_ohm"], errors="coerce")
    r0_std = 1000.0 * pd.to_numeric(stable_df["r0_std_ohm"], errors="coerce")
    ci_width = 1000.0 * (
        pd.to_numeric(stable_df["r0_ci_high_ohm"], errors="coerce")
        - pd.to_numeric(stable_df["r0_ci_low_ohm"], errors="coerce")
    )
    summary["median_r0_mohm"] = float(r0.median())
    summary["median_r0_std_mohm"] = float(r0_std.median())
    summary["median_ci_width_mohm"] = float(ci_width.median())
    summary["p95_ci_width_mohm"] = float(ci_width.quantile(0.95))

    if baseline_df is not None:
        baseline_stable = baseline_df.loc[stable_mask(baseline_df), ["sample_index", "r0_ohm"]].copy()
        current_stable = stable_df.loc[:, ["sample_index", "r0_ohm"]].copy()
        aligned = current_stable.merge(
            baseline_stable,
            on="sample_index",
            suffixes=("_case", "_baseline"),
            how="inner",
        )
        if not aligned.empty:
            delta = 1000.0 * np.abs(aligned["r0_ohm_case"] - aligned["r0_ohm_baseline"])
            summary["median_abs_delta_r0_vs_baseline_mohm"] = float(delta.median())
    return summary


def aggregate_trials(trial_df: pd.DataFrame) -> pd.DataFrame:
    metric_columns = [
        "stable_ratio_pct",
        "innovation_rmse_mv",
        "innovation_mae_mv",
        "median_r0_mohm",
        "median_r0_std_mohm",
        "median_ci_width_mohm",
        "p95_ci_width_mohm",
        "median_abs_delta_r0_vs_baseline_mohm",
    ]
    grouped = (
        trial_df.groupby(["sigma_u_mv", "sigma_i_ma"], as_index=False)[metric_columns]
        .agg(["mean", "std"])
        .reset_index()
    )
    grouped.columns = [
        "_".join(str(part) for part in col if str(part) != "").rstrip("_")
        for col in grouped.columns.to_flat_index()
    ]
    grouped = grouped.rename(
        columns={
            "sigma_u_mv_": "sigma_u_mv",
            "sigma_i_ma_": "sigma_i_ma",
        }
    )
    return grouped


def pivot_metric(summary_df: pd.DataFrame, column: str) -> pd.DataFrame:
    return summary_df.pivot(index="sigma_i_ma", columns="sigma_u_mv", values=column).sort_index(ascending=True)


def plot_heatmap(ax: plt.Axes, summary_df: pd.DataFrame, metric: str, title: str, cbar_label: str) -> None:
    pivot = pivot_metric(summary_df, metric)
    im = ax.imshow(pivot.to_numpy(), aspect="auto", origin="lower", cmap="viridis")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels([f"{value:.0f}" for value in pivot.columns])
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels([f"{value:.0f}" for value in pivot.index])
    ax.set_xlabel(r"$\sigma_U$ [mV]")
    ax.set_ylabel(r"$\sigma_I$ [mA]")
    ax.set_title(title)
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            value = pivot.iloc[i, j]
            if np.isfinite(value):
                ax.text(j, i, f"{value:.2f}", ha="center", va="center", color="white", fontsize=8)
    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label(cbar_label)


def plot_noise_sweep_line(
    ax: plt.Axes,
    summary_df: pd.DataFrame,
    x_col: str,
    filter_col: str,
    filter_value: float,
    y_col: str,
    color: str,
    title: str,
    xlabel: str,
) -> None:
    subset = summary_df.loc[np.isclose(summary_df[filter_col], filter_value)].sort_values(x_col)
    if subset.empty:
        return
    x = subset[x_col].to_numpy(dtype=float)
    y = subset[f"{y_col}_mean"].to_numpy(dtype=float)
    yerr = subset[f"{y_col}_std"].fillna(0.0).to_numpy(dtype=float)
    ax.errorbar(x, y, yerr=yerr, color=color, marker="o", linewidth=1.2, capsize=3)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Median 95% CI width [mΩ]")
    ax.set_title(title)


def build_summary_figure(summary_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(12.8, 8.8), constrained_layout=True)
    axes_flat = axes.flatten()

    plot_heatmap(
        axes_flat[0],
        summary_df,
        metric="median_ci_width_mohm_mean",
        title="Error-Band Width vs Sensor Noise",
        cbar_label="Median 95% CI width [mΩ]",
    )
    plot_heatmap(
        axes_flat[1],
        summary_df,
        metric="stable_ratio_pct_mean",
        title="Stable-Estimate Ratio vs Sensor Noise",
        cbar_label="Stable ratio [%]",
    )
    plot_noise_sweep_line(
        axes_flat[2],
        summary_df,
        x_col="sigma_u_mv",
        filter_col="sigma_i_ma",
        filter_value=0.0,
        y_col="median_ci_width_mohm",
        color="#1D3557",
        title="Voltage-Noise Sweep (Current Noise = 0)",
        xlabel=r"$\sigma_U$ [mV]",
    )
    plot_noise_sweep_line(
        axes_flat[3],
        summary_df,
        x_col="sigma_i_ma",
        filter_col="sigma_u_mv",
        filter_value=0.0,
        y_col="median_ci_width_mohm",
        color="#BC4749",
        title="Current-Noise Sweep (Voltage Noise = 0)",
        xlabel=r"$\sigma_I$ [mA]",
    )
    fig.suptitle("Sensor-Noise Impact on DCR Error Band", fontsize=13, y=1.02)
    return save_figure(fig, figures_dir, "fig_dcr_sensor_noise_sweep")


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    dcr_df = load_identification_series(
        config["paths"]["dcr_sample_file"],
        channel=1,
        default_initial_soc=float(config["estimation"]["initial_soc"]),
        default_temperature_k=float(config["battery"]["nominal_temperature_k"]),
    )
    if dcr_df.empty:
        raise ValueError("The configured DCR sample file did not yield any valid current-voltage samples.")

    voltage_base = dcr_df["voltage_v"].to_numpy(dtype=float)
    current_base = dcr_df["current_a"].to_numpy(dtype=float)
    soc = dcr_df["soc"].to_numpy(dtype=float)
    temperature_k = dcr_df["temperature_k"].to_numpy(dtype=float)
    forgetting_factor = float(config["identification"]["forgetting_factor"])
    initial_theta = np.array(config["identification"]["initial_theta"], dtype=float)
    initial_covariance_scale = float(config["identification"]["initial_covariance_scale"])
    z_score_95 = float(config["identification"]["z_score_95"])

    baseline_df = run_identification(
        voltage_v=voltage_base,
        current_a=current_base,
        soc=soc,
        temperature_k=temperature_k,
        forgetting_factor=forgetting_factor,
        initial_theta=initial_theta,
        initial_covariance_scale=initial_covariance_scale,
        z_score_95=z_score_95,
    )

    trial_rows: list[dict[str, float]] = []
    seed_counter = 0
    for sigma_u_mv in SIGMA_U_LEVELS_MV:
        for sigma_i_ma in SIGMA_I_LEVELS_MA:
            for repeat_idx in range(N_REPEATS):
                rng = np.random.default_rng(20260420 + seed_counter)
                seed_counter += 1
                voltage_noisy = voltage_base + (sigma_u_mv / 1000.0) * rng.standard_normal(len(voltage_base))
                current_noisy = current_base + (sigma_i_ma / 1000.0) * rng.standard_normal(len(current_base))
                case_df = run_identification(
                    voltage_v=voltage_noisy,
                    current_a=current_noisy,
                    soc=soc,
                    temperature_k=temperature_k,
                    forgetting_factor=forgetting_factor,
                    initial_theta=initial_theta,
                    initial_covariance_scale=initial_covariance_scale,
                    z_score_95=z_score_95,
                )
                metrics = summarise_case(case_df, baseline_df=baseline_df)
                trial_rows.append(
                    {
                        "sigma_u_mv": sigma_u_mv,
                        "sigma_i_ma": sigma_i_ma,
                        "repeat_idx": repeat_idx,
                        **metrics,
                    }
                )

    trial_df = pd.DataFrame(trial_rows)
    summary_df = aggregate_trials(trial_df)

    experiments_dir = Path(config["paths"]["results_dir"]) / "experiments"
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"
    trial_path = write_table(trial_df, experiments_dir / "dcr_sensor_noise_sweep_trials.csv")
    summary_path = write_table(summary_df, experiments_dir / "dcr_sensor_noise_sweep_summary.csv")
    figure_paths = build_summary_figure(summary_df, figures_dir)
    manifest_path = resolve_path(figures_dir / "figure_manifest_dcr_sensor_noise_sweep.txt")
    manifest_path.write_text("\n".join(str(path) for path in figure_paths) + "\n", encoding="utf-8")

    print(f"Saved DCR sensor-noise trial table to {trial_path}")
    print(f"Saved DCR sensor-noise summary table to {summary_path}")
    print("Generated DCR sensor-noise figure:")
    for path in figure_paths:
        print(path)
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
