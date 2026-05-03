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
from src.utils.io_utils import resolve_path


SIGMA_U_LEVELS_MV = [0.0, 1.0, 2.0, 5.0, 10.0]
SIGMA_I_LEVELS_MA = [0.0, 1.0, 5.0, 10.0, 20.0]
BASE_SEED = 20260420


def apply_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": 10.0,
            "axes.titlesize": 11.0,
            "axes.labelsize": 10.0,
            "axes.linewidth": 0.8,
            "axes.grid": True,
            "grid.color": "#D0D4DA",
            "grid.linewidth": 0.6,
            "grid.alpha": 0.7,
            "legend.frameon": False,
            "legend.fontsize": 8.5,
            "xtick.labelsize": 8.8,
            "ytick.labelsize": 8.8,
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


def prepare_identification_frame(df: pd.DataFrame) -> pd.DataFrame:
    working = df.copy().replace([np.inf, -np.inf], np.nan)
    working["sample_index"] = np.arange(len(working), dtype=int)
    working["r0_mohm"] = 1000.0 * pd.to_numeric(working["r0_ohm"], errors="coerce")
    working["r0_ci_low_mohm"] = 1000.0 * pd.to_numeric(working["r0_ci_low_ohm"], errors="coerce")
    working["r0_ci_high_mohm"] = 1000.0 * pd.to_numeric(working["r0_ci_high_ohm"], errors="coerce")
    working["r0_std_mohm"] = 1000.0 * pd.to_numeric(working["r0_std_ohm"], errors="coerce")
    working["stable_r0_mask"] = (
        working["r0_ohm"].notna()
        & np.isfinite(working["r0_ohm"])
        & np.isfinite(working["r0_std_ohm"])
        & np.isfinite(working["r0_ci_low_ohm"])
        & np.isfinite(working["r0_ci_high_ohm"])
        & (working["r0_ohm"] > 0.0)
        & (working["r0_ohm"] < 0.05)
        & (working["r0_std_ohm"] > 0.0)
        & (working["r0_std_ohm"] < 0.05)
    )
    return working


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
    return prepare_identification_frame(merged)


def sample_frame(df: pd.DataFrame, max_points: int = 2500) -> pd.DataFrame:
    if len(df) <= max_points:
        return df.copy()
    indices = np.linspace(0, len(df) - 1, max_points).round().astype(int)
    return df.iloc[indices].copy()


def select_plot_window(df: pd.DataFrame) -> pd.DataFrame:
    stable_df = df.loc[df["stable_r0_mask"]].copy()
    if stable_df.empty:
        return sample_frame(df.dropna(subset=["r0_mohm", "r0_ci_low_mohm", "r0_ci_high_mohm"]))
    return sample_frame(stable_df)


def plot_case(ax: plt.Axes, df: pd.DataFrame, title: str) -> None:
    plot_df = select_plot_window(df)
    if plot_df.empty:
        ax.set_title(title)
        ax.text(0.5, 0.5, "No valid DCR estimates", ha="center", va="center", transform=ax.transAxes)
        return

    ax.fill_between(
        plot_df["sample_index"].to_numpy(),
        plot_df["r0_ci_low_mohm"].to_numpy(),
        plot_df["r0_ci_high_mohm"].to_numpy(),
        color="#9EC5AB",
        alpha=0.38,
        label="95% CI",
    )

    discharge = plot_df.loc[plot_df["direction"] == "discharge"]
    charge = plot_df.loc[plot_df["direction"] == "charge"]
    if not discharge.empty:
        ax.plot(
            discharge["sample_index"],
            discharge["r0_mohm"],
            color="#0B6E4F",
            linewidth=1.0,
            label="Discharge",
        )
    if not charge.empty:
        ax.plot(
            charge["sample_index"],
            charge["r0_mohm"],
            color="#BC4749",
            linewidth=1.0,
            label="Charge",
        )

    ci_low = plot_df["r0_ci_low_mohm"].dropna()
    ci_high = plot_df["r0_ci_high_mohm"].dropna()
    if not ci_low.empty and not ci_high.empty:
        y_low = float(ci_low.quantile(0.02))
        y_high = float(ci_high.quantile(0.98))
        if np.isfinite(y_low) and np.isfinite(y_high) and y_high > y_low:
            pad = 0.10 * (y_high - y_low)
            ax.set_ylim(y_low - pad, y_high + pad)

    median_r0 = plot_df["r0_mohm"].median()
    median_ci_width = (plot_df["r0_ci_high_mohm"] - plot_df["r0_ci_low_mohm"]).median()
    stable_ratio = 100.0 * float(df["stable_r0_mask"].mean())
    ax.text(
        0.02,
        0.97,
        (
            f"Stable ratio = {stable_ratio:.1f}%\n"
            f"Median R0 = {median_r0:.3f} mΩ\n"
            f"Median 95% CI width = {median_ci_width:.3f} mΩ"
        ),
        transform=ax.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.30"},
        fontsize=8.0,
    )
    ax.set_title(title)
    ax.set_xlabel("Sample index")
    ax.set_ylabel(r"$R_0$ [m$\Omega$]")


def build_grid_figure(
    cases: list[tuple[str, pd.DataFrame]],
    figures_dir: Path,
    stem: str,
    title: str,
) -> list[Path]:
    fig, axes = plt.subplots(len(cases), 1, figsize=(12.5, 2.45 * len(cases)), constrained_layout=True)
    axes_array = np.atleast_1d(axes)
    for ax, (case_title, case_df) in zip(axes_array, cases):
        plot_case(ax, case_df, case_title)
    handles, labels = axes_array[0].get_legend_handles_labels()
    if handles:
        axes_array[0].legend(handles, labels, loc="upper right", ncol=3)
    fig.suptitle(title, fontsize=13, y=1.01)
    return save_figure(fig, figures_dir, stem)


def build_single_case_figure(case_title: str, case_df: pd.DataFrame, figures_dir: Path, stem: str) -> list[Path]:
    fig, ax = plt.subplots(1, 1, figsize=(12.5, 3.9), constrained_layout=True)
    plot_case(ax, case_df, case_title)
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="upper right", ncol=3)
    return save_figure(fig, figures_dir, stem)


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)
    apply_style()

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
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"

    voltage_cases: list[tuple[str, pd.DataFrame]] = []
    current_cases: list[tuple[str, pd.DataFrame]] = []
    generated_paths: list[Path] = []

    for idx, sigma_u_mv in enumerate(SIGMA_U_LEVELS_MV):
        rng = np.random.default_rng(BASE_SEED + idx)
        voltage_noisy = voltage_base + (sigma_u_mv / 1000.0) * rng.standard_normal(len(voltage_base))
        case_df = run_identification(
            voltage_v=voltage_noisy,
            current_a=current_base,
            soc=soc,
            temperature_k=temperature_k,
            forgetting_factor=forgetting_factor,
            initial_theta=initial_theta,
            initial_covariance_scale=initial_covariance_scale,
            z_score_95=z_score_95,
        )
        case_title = rf"Voltage-noise case: $\sigma_U={sigma_u_mv:.0f}$ mV, $\sigma_I=0$ mA"
        voltage_cases.append((case_title, case_df))
        generated_paths.extend(
            build_single_case_figure(
                case_title,
                case_df,
                figures_dir,
                f"fig_dcr_error_band_sigmaU_{int(sigma_u_mv)}mV_sigmaI_0mA",
            )
        )

    for idx, sigma_i_ma in enumerate(SIGMA_I_LEVELS_MA):
        rng = np.random.default_rng(BASE_SEED + 100 + idx)
        current_noisy = current_base + (sigma_i_ma / 1000.0) * rng.standard_normal(len(current_base))
        case_df = run_identification(
            voltage_v=voltage_base,
            current_a=current_noisy,
            soc=soc,
            temperature_k=temperature_k,
            forgetting_factor=forgetting_factor,
            initial_theta=initial_theta,
            initial_covariance_scale=initial_covariance_scale,
            z_score_95=z_score_95,
        )
        case_title = rf"Current-noise case: $\sigma_U=0$ mV, $\sigma_I={sigma_i_ma:.0f}$ mA"
        current_cases.append((case_title, case_df))
        generated_paths.extend(
            build_single_case_figure(
                case_title,
                case_df,
                figures_dir,
                f"fig_dcr_error_band_sigmaU_0mV_sigmaI_{int(sigma_i_ma)}mA",
            )
        )

    generated_paths.extend(
        build_grid_figure(
            voltage_cases,
            figures_dir,
            "fig_dcr_error_band_voltage_noise_series",
            "DCR Error Bands for Voltage-Noise Cases",
        )
    )
    generated_paths.extend(
        build_grid_figure(
            current_cases,
            figures_dir,
            "fig_dcr_error_band_current_noise_series",
            "DCR Error Bands for Current-Noise Cases",
        )
    )

    manifest_path = resolve_path(figures_dir / "figure_manifest_dcr_noise_case_bands.txt")
    manifest_path.write_text("\n".join(str(path) for path in generated_paths) + "\n", encoding="utf-8")

    print("Generated DCR per-case error-band figures:")
    for path in generated_paths:
        print(path)
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
