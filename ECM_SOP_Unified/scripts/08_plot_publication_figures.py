from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from _common import ensure_output_dirs, load_config
from src.utils.io_utils import read_table, resolve_path


def apply_publication_style() -> None:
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
            "legend.fontsize": 9.5,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


def load_required_tables(results_dir: Path, params_dir: Path) -> dict[str, pd.DataFrame]:
    return {
        "state": read_table(results_dir / "tables" / "state_estimation.csv"),
        "sop_seq": read_table(results_dir / "tables" / "sop_validation_sequence.csv"),
        "sop_trace": read_table(results_dir / "tables" / "sop_validation_voltage_trace.csv"),
        "dcr": read_table(params_dir / "static_dcr_channel1.csv"),
    }


def sample_rows(df: pd.DataFrame, max_points: int = 2500) -> pd.DataFrame:
    if len(df) <= max_points:
        return df.copy()
    stride = max(1, len(df) // max_points)
    return df.iloc[::stride].copy()


def save_figure(fig: plt.Figure, figures_dir: Path, stem: str) -> list[Path]:
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = resolve_path(figures_dir / f"{stem}{suffix}")
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def add_panel_label(ax: plt.Axes, label: str) -> None:
    ax.text(
        0.01,
        0.98,
        label,
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=12,
        fontweight="bold",
        color="#1D2A3A",
    )


def plot_state_estimation_figure(state_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    plot_df = sample_rows(state_df, max_points=2200)
    time_h = plot_df["time_s"] / 3600.0
    voltage_error = state_df["estimated_voltage_v"] - state_df["measured_voltage_v"]
    voltage_abs_error = np.abs(plot_df["estimated_voltage_v"] - plot_df["measured_voltage_v"])
    soc_error = state_df["estimated_soc"] - state_df["reference_soc"]

    fig, axes = plt.subplots(
        4,
        1,
        figsize=(10.5, 9.4),
        sharex=True,
        constrained_layout=True,
        gridspec_kw={"height_ratios": [1.0, 1.25, 0.85, 1.0]},
    )

    axes[0].plot(time_h, plot_df["current_a"], color="#264653", linewidth=1.1)
    axes[0].set_ylabel("Current [A]")
    axes[0].set_title("State Estimation Results Under UDDS Profile")
    add_panel_label(axes[0], "(a)")

    axes[1].plot(time_h, plot_df["measured_voltage_v"], color="#1D3557", linewidth=1.1, label="Measured voltage")
    axes[1].plot(time_h, plot_df["estimated_voltage_v"], color="#D1495B", linewidth=1.0, label="Estimated voltage")
    axes[1].set_ylabel("Voltage [V]")
    axes[1].legend(loc="upper right", ncol=2)
    metrics_text = (
        f"Voltage MAE = {np.abs(voltage_error).mean():.4f} V\n"
        f"Voltage RMSE = {np.sqrt((voltage_error**2).mean()):.4f} V\n"
        f"Voltage MaxAE = {np.abs(voltage_error).max():.4f} V"
    )
    axes[1].text(
        0.015,
        0.08,
        metrics_text,
        transform=axes[1].transAxes,
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=9,
    )
    add_panel_label(axes[1], "(b)")

    axes[2].plot(time_h, voltage_abs_error, color="#F4A261", linewidth=1.0)
    axes[2].set_ylabel("|e_V| [V]")
    axes[2].set_ylim(bottom=0.0)
    add_panel_label(axes[2], "(c)")

    axes[3].plot(time_h, plot_df["estimated_soc"], color="#2A9D8F", linewidth=1.1, label="Estimated SOC")
    axes[3].plot(time_h, plot_df["reference_soc"], color="#6C757D", linewidth=0.95, linestyle="--", label="Reference SOC")
    axes[3].set_ylabel("SOC [-]")
    axes[3].set_xlabel("Time [h]")
    axes[3].legend(loc="lower left", ncol=2)
    soc_metrics_text = (
        f"SOC bias = {soc_error.mean():.4f}\n"
        f"SOC MAE = {np.abs(soc_error).mean():.4f}\n"
        f"SOC MaxAE = {np.abs(soc_error).max():.4f}"
    )
    axes[3].text(
        0.79,
        0.10,
        soc_metrics_text,
        transform=axes[3].transAxes,
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=9,
    )
    add_panel_label(axes[3], "(d)")

    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.margins(x=0.01)

    return save_figure(fig, figures_dir, "fig_state_estimation_overview")


def plot_sop_validation_figure(sop_df: pd.DataFrame, trace_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    plot_df = sample_rows(sop_df, max_points=2200)
    time_h = plot_df["time_s"] / 3600.0
    discharge_current_col = "discharge_current_smoothed_a" if "discharge_current_smoothed_a" in plot_df.columns else "discharge_current_a"
    charge_current_col = "charge_current_smoothed_a" if "charge_current_smoothed_a" in plot_df.columns else "charge_current_a"
    discharge_power_col = "discharge_power_smoothed_w" if "discharge_power_smoothed_w" in plot_df.columns else "discharge_power_w"
    charge_power_col = "charge_power_smoothed_w" if "charge_power_smoothed_w" in plot_df.columns else "charge_power_w"

    fig, axes = plt.subplots(
        4,
        1,
        figsize=(10.5, 10.0),
        sharex=False,
        constrained_layout=True,
        gridspec_kw={"height_ratios": [1.05, 1.05, 0.85, 0.95]},
    )

    axes[0].plot(time_h, plot_df[discharge_current_col], color="#0B6E4F", linewidth=1.1, label="Discharge limit")
    axes[0].plot(time_h, np.abs(plot_df[charge_current_col]), color="#BC4749", linewidth=1.1, label="Charge limit magnitude")
    axes[0].set_ylabel("Current [A]")
    axes[0].set_title("SOP Validation Results Over the Full Drive Cycle")
    axes[0].legend(loc="upper right", ncol=2)
    add_panel_label(axes[0], "(a)")

    axes[1].plot(time_h, plot_df[discharge_power_col], color="#0077B6", linewidth=1.05, label="Discharge power")
    axes[1].plot(time_h, np.abs(plot_df[charge_power_col]), color="#E76F51", linewidth=1.05, label="Charge power magnitude")
    axes[1].set_ylabel("Power [W]")
    axes[1].legend(loc="upper right", ncol=2)
    add_panel_label(axes[1], "(b)")

    axes[2].plot(time_h, plot_df["discharge_iterations"], color="#6A4C93", linewidth=0.95, label="Discharge iterations")
    axes[2].plot(time_h, plot_df["charge_iterations"], color="#FF9F1C", linewidth=0.95, label="Charge iterations")
    axes[2].set_ylabel("Iterations [-]")
    axes[2].legend(loc="upper right", ncol=2)
    iter_text = (
        f"Mean discharge iterations = {sop_df['discharge_iterations'].mean():.3f}\n"
        f"Mean charge iterations = {sop_df['charge_iterations'].mean():.3f}"
    )
    axes[2].text(
        0.015,
        0.10,
        iter_text,
        transform=axes[2].transAxes,
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=9,
    )
    add_panel_label(axes[2], "(c)")

    step_counts = (
        trace_df.groupby(["direction", "step_type"]).size().rename("count").reset_index()
    )
    directions = ["discharge", "charge"]
    step_order = ["upper_bound_feasible", "newton", "bisection", "converged"]
    step_colors = {
        "upper_bound_feasible": "#2A9D8F",
        "newton": "#457B9D",
        "bisection": "#F4A261",
        "converged": "#D1495B",
    }
    total_counts = step_counts.groupby("direction")["count"].sum().to_dict()
    bottom = np.zeros(len(directions))
    x = np.arange(len(directions))
    for step_type in step_order:
        heights = []
        for direction in directions:
            count = step_counts.loc[
                (step_counts["direction"] == direction) & (step_counts["step_type"] == step_type),
                "count",
            ]
            value = float(count.iloc[0]) if not count.empty else 0.0
            heights.append(100.0 * value / max(total_counts.get(direction, 1.0), 1.0))
        axes[3].bar(x, heights, bottom=bottom, color=step_colors[step_type], width=0.56, label=step_type.replace("_", " "))
        bottom += np.array(heights)
    axes[3].set_xticks(x, ["Discharge", "Charge"])
    axes[3].set_ylabel("Share [%]")
    axes[3].set_xlabel("Operating mode")
    axes[3].legend(loc="upper right", ncol=2)
    add_panel_label(axes[3], "(d)")

    for ax in axes[:3]:
        ax.set_xlabel("Time [h]")
    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    axes[3].set_ylim(0.0, 100.0)

    return save_figure(fig, figures_dir, "fig_sop_validation_overview")


def plot_dcr_snapshot_figure(dcr_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    row = dcr_df.iloc[0]
    r0_mohm = float(row["r0_ohm"]) * 1000.0
    fig = plt.figure(figsize=(9.2, 4.6), constrained_layout=True)
    grid = fig.add_gridspec(1, 2, width_ratios=[1.0, 1.15])
    ax0 = fig.add_subplot(grid[0, 0])
    ax1 = fig.add_subplot(grid[0, 1])

    voltage_values = [float(row["voltage_before_v"]), float(row["voltage_after_v"])]
    ax0.bar(
        ["Before pulse", "After pulse"],
        voltage_values,
        color=["#4C78A8", "#E15759"],
        width=0.55,
    )
    for idx, value in enumerate(voltage_values):
        ax0.text(idx, value + 0.0008, f"{value:.4f} V", ha="center", va="bottom", fontsize=9.5)
    ax0.set_ylabel("Voltage [V]")
    ax0.set_title("Static DCR Snapshot from the Latest Pulse Segment")
    add_panel_label(ax0, "(a)")

    ax1.axhline(r0_mohm, color="#2A9D8F", linewidth=1.2, linestyle="--")
    ax1.scatter([float(row["soc"])], [r0_mohm], s=140, color="#2A9D8F", edgecolor="white", linewidth=0.9, zorder=3)
    ax1.set_xlim(0.0, 1.0)
    y_upper = max(r0_mohm * 1.8, 0.12)
    ax1.set_ylim(0.0, y_upper)
    ax1.set_xlabel("SOC [-]")
    ax1.set_ylabel(r"$R_0$ [m$\Omega$]")
    annotation = (
        f"R0 = {r0_mohm:.4f} mΩ\n"
        f"Current = {row['mean_current_a']:.2f} A\n"
        f"Direction = {row['direction']}\n"
        f"Pulse length = {int(row['length'])} samples"
    )
    ax1.text(
        0.60,
        0.82,
        annotation,
        transform=ax1.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=9.5,
    )
    add_panel_label(ax1, "(b)")

    for ax in (ax0, ax1):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    return save_figure(fig, figures_dir, "fig_dcr_snapshot")


def write_figure_manifest(output_paths: list[Path], figures_dir: Path) -> Path:
    manifest_path = resolve_path(figures_dir / "figure_manifest.txt")
    manifest_path.write_text("\n".join(str(path) for path in output_paths) + "\n", encoding="utf-8")
    return manifest_path


def main() -> None:
    apply_publication_style()
    config = load_config()
    ensure_output_dirs(config)

    results_dir = Path(config["paths"]["results_dir"])
    params_dir = Path(config["paths"]["params_dir"])
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"
    tables = load_required_tables(results_dir, params_dir)

    output_paths: list[Path] = []
    output_paths.extend(plot_state_estimation_figure(tables["state"], figures_dir))
    output_paths.extend(plot_sop_validation_figure(tables["sop_seq"], tables["sop_trace"], figures_dir))
    output_paths.extend(plot_dcr_snapshot_figure(tables["dcr"], figures_dir))
    manifest_path = write_figure_manifest(output_paths, figures_dir)

    print("Generated publication-style figures:")
    for path in output_paths:
        print(path)
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
