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
            "legend.fontsize": 9.0,
            "xtick.labelsize": 9.2,
            "ytick.labelsize": 9.2,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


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


def save_figure(fig: plt.Figure, figures_dir: Path, stem: str) -> list[Path]:
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        output_path = resolve_path(figures_dir / f"{stem}{suffix}")
        fig.savefig(output_path, bbox_inches="tight")
        outputs.append(output_path)
    plt.close(fig)
    return outputs


def pick_temperature_slices(teacher_df: pd.DataFrame, max_count: int = 3) -> list[float]:
    temperatures = np.array(sorted(teacher_df["temperature_k"].unique()), dtype=float)
    if len(temperatures) <= max_count:
        return [float(value) for value in temperatures]
    indices = np.linspace(0, len(temperatures) - 1, max_count).round().astype(int)
    return [float(temperatures[idx]) for idx in indices]


def plot_teacher_boundaries(ax: plt.Axes, teacher_df: pd.DataFrame) -> None:
    temperatures = pick_temperature_slices(teacher_df, max_count=3)
    colors = ["#1D3557", "#2A9D8F", "#D1495B"]

    for color, temperature_k in zip(colors, temperatures):
        discharge = teacher_df.loc[
            (teacher_df["direction"] == "discharge") & np.isclose(teacher_df["temperature_k"], temperature_k)
        ].sort_values("soc")
        charge = teacher_df.loc[
            (teacher_df["direction"] == "charge") & np.isclose(teacher_df["temperature_k"], temperature_k)
        ].sort_values("soc")
        if not discharge.empty:
            ax.plot(
                discharge["soc"],
                discharge["max_current_a"],
                color=color,
                linewidth=1.3,
                label=f"{temperature_k - 273.15:.0f} °C discharge",
            )
        if not charge.empty:
            ax.plot(
                charge["soc"],
                charge["max_current_a"],
                color=color,
                linewidth=1.15,
                linestyle="--",
                label=f"{temperature_k - 273.15:.0f} °C charge",
            )

    ax.set_xlabel("SOC [-]")
    ax.set_ylabel("Teacher current limit [A]")
    ax.set_title("Offline Teacher Current Boundaries")
    ax.legend(loc="lower left", ncol=2)
    add_panel_label(ax, "(a)")


def plot_dcr_confidence(ax: plt.Axes, dcr_df: pd.DataFrame) -> None:
    colors = {"discharge": "#0B6E4F", "charge": "#BC4749"}
    labels = {"discharge": "Discharge DCR", "charge": "Charge DCR"}
    for direction in ("discharge", "charge"):
        subset = dcr_df.loc[dcr_df["direction"] == direction].sort_values("soc")
        if subset.empty:
            continue
        ax.plot(
            subset["soc"],
            1000.0 * subset["r0_mean_ohm"],
            color=colors[direction],
            linewidth=1.25,
            label=labels[direction],
        )
        ax.fill_between(
            subset["soc"].to_numpy(),
            1000.0 * subset["r0_ci_low_ohm"].to_numpy(),
            1000.0 * subset["r0_ci_high_ohm"].to_numpy(),
            color=colors[direction],
            alpha=0.16,
        )

    text = (
        f"Median mean R0 = {1000.0 * dcr_df['r0_mean_ohm'].median():.3f} mΩ\n"
        f"Median std = {1000.0 * dcr_df['r0_std_ohm'].median():.3f} mΩ\n"
        f"Summary bins = {len(dcr_df)}"
    )
    ax.text(
        0.02,
        0.96,
        text,
        transform=ax.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=8.8,
    )
    ax.set_xlabel("SOC [-]")
    ax.set_ylabel(r"$R_0$ [m$\Omega$]")
    ax.set_title("Trusted DCR Error Band")
    ax.legend(loc="upper right")
    add_panel_label(ax, "(b)")


def plot_sop_timeline(ax: plt.Axes, seq_df: pd.DataFrame) -> None:
    plot_df = seq_df.sort_values("time_s").copy()
    time_h = plot_df["time_s"] / 3600.0
    discharge_current_col = "discharge_current_smoothed_a" if "discharge_current_smoothed_a" in plot_df.columns else "discharge_current_a"
    charge_current_col = "charge_current_smoothed_a" if "charge_current_smoothed_a" in plot_df.columns else "charge_current_a"

    ax.plot(time_h, plot_df[discharge_current_col], color="#1D3557", linewidth=1.2, label="Discharge SOP")
    ax.plot(time_h, np.abs(plot_df[charge_current_col]), color="#D1495B", linewidth=1.2, label="Charge SOP |.|")

    teacher_dis = plot_df.loc[plot_df["discharge_active_constraint"] == "teacher"]
    teacher_cha = plot_df.loc[plot_df["charge_active_constraint"] == "teacher"]
    if not teacher_dis.empty:
        ax.scatter(
            teacher_dis["time_s"] / 3600.0,
            teacher_dis[discharge_current_col],
            s=42,
            color="#2A9D8F",
            marker="o",
            label="Teacher-active discharge",
            zorder=3,
        )
    if not teacher_cha.empty:
        ax.scatter(
            teacher_cha["time_s"] / 3600.0,
            np.abs(teacher_cha[charge_current_col]),
            s=42,
            color="#FF9F1C",
            marker="s",
            label="Teacher-active charge",
            zorder=3,
        )

    discharge_counts = plot_df["discharge_active_constraint"].value_counts()
    charge_counts = plot_df["charge_active_constraint"].value_counts()
    summary = (
        "Active constraints\n"
        f"Discharge: {discharge_counts.to_dict()}\n"
        f"Charge: {charge_counts.to_dict()}"
    )
    ax.text(
        0.02,
        0.04,
        summary,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=8.5,
    )
    ax.set_xlabel("Time [h]")
    ax.set_ylabel("Current limit [A]")
    ax.set_title("Validation Sequence with Constraint Switching")
    ax.legend(loc="upper right", ncol=2)
    add_panel_label(ax, "(c)")


def plot_state_uncertainty(ax: plt.Axes, state_df: pd.DataFrame, seq_df: pd.DataFrame) -> None:
    sampled = state_df.iloc[seq_df["sample_index"].astype(int)].copy()
    sampled = sampled.reset_index(drop=True)
    time_h = sampled["time_s"] / 3600.0

    ax.plot(
        time_h,
        100.0 * sampled["soc_abs_error"],
        color="#457B9D",
        linewidth=1.15,
        label="SOC abs. error [%]",
    )
    ax.set_xlabel("Time [h]")
    ax.set_ylabel("SOC error [%]", color="#457B9D")
    ax.tick_params(axis="y", colors="#457B9D")

    twin = ax.twinx()
    twin.plot(
        time_h,
        1000.0 * seq_df["discharge_r0_std_ohm"],
        color="#BC6C25",
        linewidth=1.05,
        linestyle="-",
        label="Discharge R0 std [mΩ]",
    )
    twin.plot(
        time_h,
        1000.0 * seq_df["charge_r0_std_ohm"],
        color="#6A4C93",
        linewidth=1.0,
        linestyle="--",
        label="Charge R0 std [mΩ]",
    )
    twin.set_ylabel(r"$R_0$ std [m$\Omega$]", color="#BC6C25")
    twin.tick_params(axis="y", colors="#BC6C25")

    handles_1, labels_1 = ax.get_legend_handles_labels()
    handles_2, labels_2 = twin.get_legend_handles_labels()
    ax.legend(handles_1 + handles_2, labels_1 + labels_2, loc="upper right")

    metrics = (
        f"SOC MAE = {100.0 * state_df['soc_abs_error'].mean():.3f} %\n"
        f"SOC MaxAE = {100.0 * state_df['soc_abs_error'].max():.3f} %\n"
        f"Median discharge R0 std = {1000.0 * seq_df['discharge_r0_std_ohm'].median():.3f} mΩ"
    )
    ax.text(
        0.02,
        0.96,
        metrics,
        transform=ax.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=8.8,
    )
    ax.set_title("Teacher-Guided SOC and DCR Uncertainty")
    add_panel_label(ax, "(d)")


def plot_teacher_heatmaps(teacher_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.8), constrained_layout=True)
    directions = ["discharge", "charge"]
    titles = {
        "discharge": "Teacher Discharge Current Limit Map",
        "charge": "Teacher Charge Current Limit Map",
    }

    mappable = None
    for idx, direction in enumerate(directions):
        subset = teacher_df.loc[teacher_df["direction"] == direction].copy()
        pivot = subset.pivot_table(
            index="temperature_k",
            columns="soc",
            values="max_current_a",
            aggfunc="min",
        ).sort_index().sort_index(axis=1)
        x = pivot.columns.to_numpy(dtype=float)
        y = pivot.index.to_numpy(dtype=float) - 273.15
        z = pivot.to_numpy(dtype=float)
        mesh = axes[idx].pcolormesh(x, y, z, shading="auto", cmap="viridis")
        mappable = mesh
        axes[idx].set_xlabel("SOC [-]")
        axes[idx].set_ylabel("Temperature [°C]")
        axes[idx].set_title(titles[direction])
        add_panel_label(axes[idx], f"({chr(ord('a') + idx)})")
        axes[idx].spines["top"].set_visible(False)
        axes[idx].spines["right"].set_visible(False)

    if mappable is not None:
        cbar = fig.colorbar(mappable, ax=axes, shrink=0.92)
        cbar.set_label("Current limit [A]")

    return save_figure(fig, figures_dir, "fig_teacher_boundary_maps")


def main() -> None:
    apply_publication_style()
    config = load_config()
    ensure_output_dirs(config)

    figures_dir = Path(config["paths"]["results_dir"]) / "figures"
    teacher_df = read_table(config["paths"]["teacher_boundary_file"])
    dcr_df = read_table(config["paths"]["dcr_summary_file"])
    seq_df = read_table(Path(config["paths"]["results_dir"]) / "tables" / "sop_validation_sequence.csv")
    state_df = read_table(Path(config["paths"]["results_dir"]) / "tables" / "state_estimation.csv")

    fig, axes = plt.subplots(2, 2, figsize=(12.6, 8.8), constrained_layout=True)
    axes = axes.ravel()

    plot_teacher_boundaries(axes[0], teacher_df)
    plot_dcr_confidence(axes[1], dcr_df)
    plot_sop_timeline(axes[2], seq_df)
    plot_state_uncertainty(axes[3], state_df, seq_df)

    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    fig.suptitle("Teacher-Guided ECM-SOP Summary", fontsize=13, y=1.02)

    outputs = save_figure(fig, figures_dir, "fig_teacher_dcr_summary")
    outputs.extend(plot_teacher_heatmaps(teacher_df, figures_dir))
    manifest = resolve_path(figures_dir / "figure_manifest_teacher_dcr.txt")
    manifest.write_text("\n".join(str(path) for path in outputs) + "\n", encoding="utf-8")

    print("Generated teacher-DCR summary figure:")
    for path in outputs:
        print(path)
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()
