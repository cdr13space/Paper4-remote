from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from _common import ensure_output_dirs, load_config
from src.utils.io_utils import read_table, resolve_path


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


def sample_frame(df: pd.DataFrame, max_points: int = 3000) -> pd.DataFrame:
    if len(df) <= max_points:
        return df.copy()
    indices = np.linspace(0, len(df) - 1, max_points).round().astype(int)
    return df.iloc[indices].copy()


def prepare_identification_frame(df: pd.DataFrame) -> pd.DataFrame:
    working = df.copy()
    working = working.replace([np.inf, -np.inf], np.nan)
    if "sample_index" not in working.columns:
        working["sample_index"] = np.arange(len(working), dtype=int)
    working["r0_mohm"] = 1000.0 * pd.to_numeric(working["r0_ohm"], errors="coerce")
    working["r0_std_mohm"] = 1000.0 * pd.to_numeric(working["r0_std_ohm"], errors="coerce")
    working["r0_ci_low_mohm"] = 1000.0 * pd.to_numeric(working["r0_ci_low_ohm"], errors="coerce")
    working["r0_ci_high_mohm"] = 1000.0 * pd.to_numeric(working["r0_ci_high_ohm"], errors="coerce")
    working["innovation_mv"] = 1000.0 * pd.to_numeric(working["innovation_v"], errors="coerce")
    working["innovation_std_mv"] = 1000.0 * np.sqrt(
        np.clip(pd.to_numeric(working["innovation_variance"], errors="coerce"), 0.0, None)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        working["relative_r0_uncertainty_pct"] = (
            100.0 * 1.96 * pd.to_numeric(working["r0_std_ohm"], errors="coerce")
            / pd.to_numeric(working["r0_ohm"], errors="coerce").abs()
        )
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


def plot_r0_trajectory(ax: plt.Axes, df: pd.DataFrame) -> None:
    stable_df = df.loc[df["stable_r0_mask"]].copy()
    plot_df = sample_frame(stable_df, max_points=2500) if not stable_df.empty else sample_frame(df.dropna(subset=["r0_mohm"]), max_points=2500)
    discharge = plot_df.loc[plot_df["direction"] == "discharge"]
    charge = plot_df.loc[plot_df["direction"] == "charge"]

    if not discharge.empty:
        ax.plot(
            discharge["sample_index"],
            discharge["r0_mohm"],
            color="#0B6E4F",
            linewidth=1.0,
            label="Discharge estimate",
        )
    if not charge.empty:
        ax.plot(
            charge["sample_index"],
            charge["r0_mohm"],
            color="#BC4749",
            linewidth=1.0,
            label="Charge estimate",
        )

    ci_df = plot_df.dropna(subset=["r0_ci_low_mohm", "r0_ci_high_mohm"])
    if not ci_df.empty:
        ax.fill_between(
            ci_df["sample_index"].to_numpy(),
            ci_df["r0_ci_low_mohm"].to_numpy(),
            ci_df["r0_ci_high_mohm"].to_numpy(),
            color="#4F6D7A",
            alpha=0.18,
            label="95% CI",
        )

    valid = stable_df["r0_mohm"].dropna() if not stable_df.empty else df["r0_mohm"].dropna()
    if not valid.empty:
        median = float(valid.median())
        ax.axhline(median, color="#495057", linestyle="--", linewidth=0.9, label=f"Median = {median:.3f} mΩ")
        y_low = float(ci_df["r0_ci_low_mohm"].quantile(0.02)) if not ci_df.empty else float(valid.quantile(0.02))
        y_high = float(ci_df["r0_ci_high_mohm"].quantile(0.98)) if not ci_df.empty else float(valid.quantile(0.98))
        if np.isfinite(y_low) and np.isfinite(y_high) and y_high > y_low:
            pad = 0.08 * (y_high - y_low)
            ax.set_ylim(y_low - pad, y_high + pad)

    if not stable_df.empty:
        ax.text(
            0.02,
            0.96,
            f"Stable window points = {len(stable_df)} / {len(df)}\nShowing physically valid segment only",
            transform=ax.transAxes,
            ha="left",
            va="top",
            bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
            fontsize=8.8,
        )

    ax.set_xlabel("Sample index")
    ax.set_ylabel(r"$R_0$ estimate [m$\Omega$]")
    ax.set_title("Online DCR Estimate with Visible Confidence Band")
    ax.legend(loc="upper right", ncol=2)
    add_panel_label(ax, "(a)")


def plot_r0_vs_soc(ax: plt.Axes, id_df: pd.DataFrame, dcr_summary_df: pd.DataFrame | None) -> None:
    stable_df = id_df.loc[id_df["stable_r0_mask"] & id_df["soc"].notna()].copy()
    plot_df = sample_frame(stable_df, max_points=2200) if not stable_df.empty else sample_frame(id_df.dropna(subset=["soc", "r0_mohm"]), max_points=2200)
    direction_colors = {"discharge": "#0B6E4F", "charge": "#BC4749"}
    for direction, color in direction_colors.items():
        subset = plot_df.loc[plot_df["direction"] == direction]
        if subset.empty:
            continue
        ax.scatter(
            subset["soc"],
            subset["r0_mohm"],
            s=8,
            alpha=0.28,
            color=color,
            label=f"{direction.capitalize()} online",
        )

    if dcr_summary_df is not None and not dcr_summary_df.empty:
        summary = dcr_summary_df.copy()
        summary["r0_mean_mohm"] = 1000.0 * pd.to_numeric(summary["r0_mean_ohm"], errors="coerce")
        summary["r0_ci_low_mohm"] = 1000.0 * pd.to_numeric(summary["r0_ci_low_ohm"], errors="coerce")
        summary["r0_ci_high_mohm"] = 1000.0 * pd.to_numeric(summary["r0_ci_high_ohm"], errors="coerce")
        for direction, color in direction_colors.items():
            subset = summary.loc[summary["direction"] == direction].sort_values("soc")
            if subset.empty:
                continue
            ax.plot(
                subset["soc"],
                subset["r0_mean_mohm"],
                color=color,
                linewidth=1.5,
                label=f"{direction.capitalize()} trusted mean",
            )
            ax.fill_between(
                subset["soc"].to_numpy(),
                subset["r0_ci_low_mohm"].to_numpy(),
                subset["r0_ci_high_mohm"].to_numpy(),
                color=color,
                alpha=0.14,
            )

    ax.set_xlabel("SOC [-]")
    ax.set_ylabel(r"$R_0$ [m$\Omega$]")
    ax.set_title("DCR Estimate vs SOC")
    ax.legend(loc="upper right", ncol=2)
    add_panel_label(ax, "(b)")


def plot_innovation_analysis(ax: plt.Axes, df: pd.DataFrame) -> None:
    plot_df = sample_frame(df.dropna(subset=["innovation_mv"]), max_points=2500)
    ax.plot(
        plot_df["sample_index"],
        plot_df["innovation_mv"],
        color="#1D3557",
        linewidth=0.9,
        label="Innovation",
    )
    if "innovation_std_mv" in plot_df.columns and plot_df["innovation_std_mv"].notna().any():
        ax.plot(
            plot_df["sample_index"],
            plot_df["innovation_std_mv"],
            color="#E76F51",
            linewidth=0.95,
            linestyle="--",
            label=r"$\sqrt{\hat{\sigma}^2_\epsilon}$",
        )
        ax.plot(
            plot_df["sample_index"],
            -plot_df["innovation_std_mv"],
            color="#E76F51",
            linewidth=0.95,
            linestyle="--",
        )

    innovation = df["innovation_mv"].dropna()
    text = ""
    if not innovation.empty:
        rmse = float(np.sqrt(np.mean(np.square(innovation.to_numpy()))))
        mae = float(np.mean(np.abs(innovation.to_numpy())))
        maxae = float(np.max(np.abs(innovation.to_numpy())))
        text = f"Innovation MAE = {mae:.3f} mV\nInnovation RMSE = {rmse:.3f} mV\nInnovation MaxAE = {maxae:.3f} mV"
    if text:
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

    ax.set_xlabel("Sample index")
    ax.set_ylabel("Voltage residual [mV]")
    ax.set_title("Innovation and Residual Scale")
    ax.legend(loc="upper right")
    add_panel_label(ax, "(c)")


def plot_uncertainty_analysis(ax: plt.Axes, df: pd.DataFrame) -> None:
    stable_df = df.loc[df["stable_r0_mask"]].copy()
    plot_df = sample_frame(stable_df, max_points=2500) if not stable_df.empty else sample_frame(df.dropna(subset=["r0_std_mohm"]), max_points=2500)
    ax.plot(
        plot_df["sample_index"],
        plot_df["r0_std_mohm"],
        color="#6A4C93",
        linewidth=1.0,
        label=r"$R_0$ std",
    )

    twin = ax.twinx()
    rel_df = plot_df.dropna(subset=["relative_r0_uncertainty_pct"])
    if not rel_df.empty:
        twin.plot(
            rel_df["sample_index"],
            rel_df["relative_r0_uncertainty_pct"],
            color="#BC6C25",
            linewidth=0.95,
            linestyle="--",
            label="Relative 95% band",
        )

    std_series = stable_df["r0_std_mohm"].dropna() if not stable_df.empty else df["r0_std_mohm"].dropna()
    rel_series = (
        stable_df["relative_r0_uncertainty_pct"].replace([np.inf, -np.inf], np.nan).dropna()
        if not stable_df.empty
        else df["relative_r0_uncertainty_pct"].replace([np.inf, -np.inf], np.nan).dropna()
    )
    if not std_series.empty:
        stats_text = [f"Median std = {float(std_series.median()):.3f} mΩ"]
        if not rel_series.empty:
            stats_text.append(f"Median rel. 95% band = {float(rel_series.median()):.2f} %")
            stats_text.append(f"95th rel. band = {float(rel_series.quantile(0.95)):.2f} %")
        ax.text(
            0.02,
            0.96,
            "\n".join(stats_text),
            transform=ax.transAxes,
            ha="left",
            va="top",
            bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
            fontsize=8.8,
        )

    ax.set_xlabel("Sample index")
    ax.set_ylabel(r"$R_0$ std [m$\Omega$]", color="#6A4C93")
    ax.tick_params(axis="y", colors="#6A4C93")
    twin.set_ylabel("Relative 95% band [%]", color="#BC6C25")
    twin.tick_params(axis="y", colors="#BC6C25")
    handles_1, labels_1 = ax.get_legend_handles_labels()
    handles_2, labels_2 = twin.get_legend_handles_labels()
    ax.legend(handles_1 + handles_2, labels_1 + labels_2, loc="upper right")
    ax.set_title("DCR Uncertainty Quantification")
    add_panel_label(ax, "(d)")


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)
    apply_style()

    params_dir = Path(config["paths"]["params_dir"])
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"

    identification_path = resolve_path(params_dir / "online_identification.csv")
    if not identification_path.exists():
        raise FileNotFoundError(
            f"Missing online identification results at {identification_path}. Run scripts/03_online_identification.py first."
        )

    dcr_summary_path = resolve_path(config["paths"]["dcr_summary_file"])
    identification_df = prepare_identification_frame(read_table(identification_path))
    dcr_summary_df = read_table(dcr_summary_path) if dcr_summary_path.exists() else None

    fig, axes = plt.subplots(2, 2, figsize=(12.8, 8.8), constrained_layout=True)
    axes_flat = axes.flatten()

    plot_r0_trajectory(axes_flat[0], identification_df)
    plot_r0_vs_soc(axes_flat[1], identification_df, dcr_summary_df)
    plot_innovation_analysis(axes_flat[2], identification_df)
    plot_uncertainty_analysis(axes_flat[3], identification_df)

    fig.suptitle("DCR Estimation Result and Error Analysis", fontsize=13, y=1.02)
    outputs = save_figure(fig, figures_dir, "fig_dcr_estimation_error_analysis")
    manifest_path = resolve_path(figures_dir / "figure_manifest_dcr_estimation_error_analysis.txt")
    manifest_path.write_text("\n".join(str(path) for path in outputs) + "\n", encoding="utf-8")

    print("Generated DCR estimation figure:")
    for path in outputs:
        print(path)
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
