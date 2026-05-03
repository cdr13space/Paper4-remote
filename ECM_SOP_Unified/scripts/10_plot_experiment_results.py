from __future__ import annotations

import os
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
        path = resolve_path(figures_dir / f"{stem}{suffix}")
        fig.savefig(path, bbox_inches="tight")
        outputs.append(path)
    plt.close(fig)
    return outputs


def load_tables(results_dir: Path, tag: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    case_df = read_table(results_dir / "experiments" / f"sop_experiment_cases_{tag}.csv")
    point_df = read_table(results_dir / "experiments" / f"sop_experiment_points_{tag}.csv")
    return case_df, point_df


def prepare_case_labels(case_df: pd.DataFrame) -> pd.DataFrame:
    prepared = case_df.copy()
    prepared["case_label"] = prepared.apply(
        lambda row: f"{row['cycle']}\nSOC$_0$={row['initial_soc']:.1f}, h={row['horizon_s']:.0f}s",
        axis=1,
    )
    return prepared.sort_values(["cycle", "initial_soc", "horizon_s"]).reset_index(drop=True)


def plot_summary(case_df: pd.DataFrame, point_df: pd.DataFrame, figures_dir: Path, tag: str) -> list[Path]:
    prepared_cases = prepare_case_labels(case_df)
    colors = {"UDDS": "#1D3557", "HWFET": "#2A9D8F", "US06": "#D1495B"}
    fig, axes = plt.subplots(2, 2, figsize=(12.2, 8.8), constrained_layout=True)
    axes = axes.ravel()

    x = np.arange(len(prepared_cases))
    case_colors = [colors.get(cycle, "#457B9D") for cycle in prepared_cases["cycle"]]

    axes[0].bar(x, prepared_cases["runtime_speedup_mean"], color=case_colors, width=0.62)
    axes[0].set_xticks(x, prepared_cases["case_label"])
    axes[0].set_ylabel("Mean speedup [-]")
    axes[0].set_title("Acceleration Performance by Experimental Case")
    axes[0].axhline(prepared_cases["runtime_speedup_mean"].mean(), color="#6C757D", linestyle="--", linewidth=1.0)
    add_panel_label(axes[0], "(a)")

    width = 0.34
    axes[1].bar(x - width / 2, prepared_cases["discharge_abs_error_mae_a"], width=width, color="#F4A261", label="Discharge MAE")
    axes[1].bar(x + width / 2, prepared_cases["discharge_abs_error_max_a"], width=width, color="#E76F51", label="Discharge MaxAE")
    axes[1].set_xticks(x, prepared_cases["case_label"])
    axes[1].set_ylabel("Current error [A]")
    axes[1].set_title("Discharge SOP Error Statistics")
    axes[1].legend(loc="upper left")
    add_panel_label(axes[1], "(b)")

    marker_map = {0.2: "o", 0.5: "s", 0.8: "^"}
    point_sample = point_df.copy()
    for cycle, group in point_sample.groupby("cycle"):
        for initial_soc, subgroup in group.groupby("initial_soc"):
            axes[2].scatter(
                subgroup["legacy_discharge_current_a"],
                subgroup["accelerated_discharge_current_a"],
                s=26,
                alpha=0.72,
                color=colors.get(cycle, "#457B9D"),
                marker=marker_map.get(round(float(initial_soc), 1), "o"),
                label=f"{cycle}, SOC$_0$={initial_soc:.1f}",
            )
    max_current = max(
        float(point_sample["legacy_discharge_current_a"].max()),
        float(point_sample["accelerated_discharge_current_a"].max()),
    )
    axes[2].plot([0.0, max_current], [0.0, max_current], color="#6C757D", linestyle="--", linewidth=1.0)
    axes[2].set_xlabel("Legacy discharge SOP [A]")
    axes[2].set_ylabel("Accelerated discharge SOP [A]")
    axes[2].set_title("Parity Plot of Discharge SOP")
    handles, labels = axes[2].get_legend_handles_labels()
    unique: dict[str, object] = {}
    for handle, label in zip(handles, labels):
        if label not in unique:
            unique[label] = handle
    axes[2].legend(unique.values(), unique.keys(), loc="upper left", fontsize=8.2, ncol=2)
    add_panel_label(axes[2], "(c)")

    iter_width = 0.34
    axes[3].bar(
        x - iter_width / 2,
        prepared_cases["accelerated_discharge_iterations_mean"],
        width=iter_width,
        color="#6A4C93",
        label="Discharge iterations",
    )
    axes[3].bar(
        x + iter_width / 2,
        prepared_cases["accelerated_charge_iterations_mean"],
        width=iter_width,
        color="#FF9F1C",
        label="Charge iterations",
    )
    axes[3].set_xticks(x, prepared_cases["case_label"])
    axes[3].set_ylabel("Mean iterations [-]")
    axes[3].set_title("Iteration Count of the Accelerated Solver")
    axes[3].legend(loc="upper right")
    add_panel_label(axes[3], "(d)")

    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle(f"Pilot Experimental Benchmark Summary ({tag})", fontsize=13, y=1.02)
    return save_figure(fig, figures_dir, f"fig_experiment_summary_{tag}")


def plot_diagnostics(case_df: pd.DataFrame, point_df: pd.DataFrame, figures_dir: Path, tag: str) -> list[Path]:
    fig, axes = plt.subplots(2, 2, figsize=(12.0, 8.6), constrained_layout=True)
    axes = axes.ravel()
    colors = {"UDDS": "#1D3557", "HWFET": "#2A9D8F", "US06": "#D1495B"}

    for cycle, group in point_df.groupby("cycle"):
        axes[0].scatter(
            group["state_soc"],
            group["discharge_abs_error_a"],
            s=28,
            alpha=0.72,
            color=colors.get(cycle, "#457B9D"),
            label=cycle,
        )
    axes[0].set_xlabel("State SOC [-]")
    axes[0].set_ylabel("Discharge absolute error [A]")
    axes[0].set_title("Discharge Error Versus State SOC")
    axes[0].legend(loc="upper left")
    add_panel_label(axes[0], "(a)")

    axes[1].hist(point_df["runtime_speedup"], bins=18, color="#4C78A8", edgecolor="white")
    axes[1].axvline(point_df["runtime_speedup"].mean(), color="#D1495B", linestyle="--", linewidth=1.1)
    axes[1].set_xlabel("Per-point speedup [-]")
    axes[1].set_ylabel("Count [-]")
    axes[1].set_title("Distribution of Runtime Speedup")
    add_panel_label(axes[1], "(b)")

    error_sorted = point_df.sort_values("discharge_abs_error_a", ascending=False).head(12).copy()
    error_sorted["point_label"] = error_sorted.apply(
        lambda row: f"{row['cycle']}\nSOC={row['state_soc']:.3f}\nt={row['time_s']:.0f}s",
        axis=1,
    )
    axes[2].barh(
        error_sorted["point_label"][::-1],
        error_sorted["discharge_abs_error_a"][::-1],
        color="#E76F51",
    )
    axes[2].set_xlabel("Discharge absolute error [A]")
    axes[2].set_title("Largest Pointwise Discharge Errors")
    add_panel_label(axes[2], "(c)")

    scatter = axes[3].scatter(
        point_df["legacy_runtime_ms"],
        point_df["accelerated_runtime_ms"],
        c=point_df["discharge_abs_error_a"],
        cmap="viridis",
        s=34,
        alpha=0.82,
        edgecolor="none",
    )
    max_runtime = max(float(point_df["legacy_runtime_ms"].max()), float(point_df["accelerated_runtime_ms"].max()))
    axes[3].plot([0.0, max_runtime], [0.0, max_runtime], color="#6C757D", linestyle="--", linewidth=1.0)
    axes[3].set_xlabel("Legacy runtime [ms]")
    axes[3].set_ylabel("Accelerated runtime [ms]")
    axes[3].set_title("Runtime Trade-off Colored by Discharge Error")
    cbar = fig.colorbar(scatter, ax=axes[3], shrink=0.9)
    cbar.set_label("Discharge absolute error [A]")
    add_panel_label(axes[3], "(d)")

    summary_text = (
        f"Cases = {len(case_df)}\n"
        f"Points = {len(point_df)}\n"
        f"Mean speedup = {point_df['runtime_speedup'].mean():.2f}x\n"
        f"Mean discharge MAE = {point_df['discharge_abs_error_a'].mean():.2f} A\n"
        f"Mean charge MAE = {point_df['charge_abs_error_a'].mean():.4f} A"
    )
    axes[1].text(
        0.98,
        0.95,
        summary_text,
        transform=axes[1].transAxes,
        ha="right",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=9.0,
    )

    for ax in axes:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle(f"Pilot Experimental Diagnostics ({tag})", fontsize=13, y=1.02)
    return save_figure(fig, figures_dir, f"fig_experiment_diagnostics_{tag}")


def write_manifest(paths: list[Path], figures_dir: Path, tag: str) -> Path:
    manifest = resolve_path(figures_dir / f"figure_manifest_experiment_{tag}.txt")
    manifest.write_text("\n".join(str(path) for path in paths) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    apply_publication_style()
    tag = os.getenv("EXP_PLOT_TAG", "pilot_core").strip() or "pilot_core"

    config = load_config()
    ensure_output_dirs(config)
    results_dir = Path(config["paths"]["results_dir"])
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"

    case_df, point_df = load_tables(results_dir, tag)

    output_paths: list[Path] = []
    output_paths.extend(plot_summary(case_df, point_df, figures_dir, tag))
    output_paths.extend(plot_diagnostics(case_df, point_df, figures_dir, tag))
    manifest = write_manifest(output_paths, figures_dir, tag)

    print("Generated experiment figures:")
    for path in output_paths:
        print(path)
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()
