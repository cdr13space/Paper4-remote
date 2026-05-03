from __future__ import annotations

import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[2]
ERROR_ANALYSIS_ROOT = REPO_ROOT / "Simulation" / "noise_injection" / "error_analysis"
IDENTIFICATION_DIR = ERROR_ANALYSIS_ROOT / "identification"
FIGURE_DIR = ERROR_ANALYSIS_ROOT / "figures" / "r0_trajectory"
TABLE_DIR = ERROR_ANALYSIS_ROOT / "tables"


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
            "legend.fontsize": 8.8,
            "xtick.labelsize": 8.8,
            "ytick.labelsize": 8.8,
            "figure.dpi": 160,
            "savefig.dpi": 320,
        }
    )


def _build_title(csv_path: Path) -> str:
    stem = csv_path.stem.replace("_identification", "")
    return stem.replace("_", " | ")


def _compute_ylim(df: pd.DataFrame) -> tuple[float, float] | None:
    true_values = 1000.0 * pd.to_numeric(df["r0_true_ohm"], errors="coerce")
    est_values = 1000.0 * pd.to_numeric(df["r0_ohm"], errors="coerce")
    low_values = 1000.0 * pd.to_numeric(df["r0_ci_low_ohm"], errors="coerce")
    high_values = 1000.0 * pd.to_numeric(df["r0_ci_high_ohm"], errors="coerce")

    stable_mask = pd.to_numeric(df["stable_r0_mask"], errors="coerce").fillna(0).astype(bool)
    stable_low = low_values.loc[stable_mask]
    stable_high = high_values.loc[stable_mask]
    stable_est = est_values.loc[stable_mask]

    candidates = pd.concat(
        [
            true_values.dropna(),
            stable_est.dropna(),
            stable_low.dropna(),
            stable_high.dropna(),
        ],
        ignore_index=True,
    )
    if candidates.empty:
        return None

    y_min = float(candidates.quantile(0.01))
    y_max = float(candidates.quantile(0.99))
    if not np.isfinite(y_min) or not np.isfinite(y_max):
        return None
    if y_max <= y_min:
        center = float(candidates.median())
        return center - 1.0, center + 1.0

    pad = 0.08 * (y_max - y_min)
    return y_min - pad, y_max + pad


def plot_single_trajectory(csv_path: Path, output_path: Path) -> None:
    df = pd.read_csv(csv_path)
    time_s = pd.to_numeric(df["time_s"], errors="coerce")
    r0_true_mohm = 1000.0 * pd.to_numeric(df["r0_true_ohm"], errors="coerce")
    r0_est_mohm = 1000.0 * pd.to_numeric(df["r0_ohm"], errors="coerce")
    r0_ci_low_mohm = 1000.0 * pd.to_numeric(df["r0_ci_low_ohm"], errors="coerce")
    r0_ci_high_mohm = 1000.0 * pd.to_numeric(df["r0_ci_high_ohm"], errors="coerce")
    stable_mask = pd.to_numeric(df["stable_r0_mask"], errors="coerce").fillna(0).astype(bool)

    fig, ax = plt.subplots(figsize=(12.5, 4.6))
    stable_df = df.loc[stable_mask].copy()
    if not stable_df.empty:
        stable_time_s = pd.to_numeric(stable_df["time_s"], errors="coerce").to_numpy(dtype=float)
        stable_low = 1000.0 * pd.to_numeric(stable_df["r0_ci_low_ohm"], errors="coerce").to_numpy(dtype=float)
        stable_high = 1000.0 * pd.to_numeric(stable_df["r0_ci_high_ohm"], errors="coerce").to_numpy(dtype=float)
        ax.fill_between(
            stable_time_s,
            stable_low,
            stable_high,
            color="#A8DADC",
            alpha=0.40,
            label="95% CI",
        )

    ax.plot(
        time_s,
        r0_true_mohm,
        color="#1D3557",
        linewidth=1.6,
        label=r"True $R_0$",
    )
    ax.plot(
        time_s,
        r0_est_mohm,
        color="#D62828",
        linewidth=1.0,
        alpha=0.92,
        label=r"Estimated $R_0$",
    )

    stable_ratio_pct = 100.0 * float(stable_mask.mean())
    median_ci_width = float((r0_ci_high_mohm[stable_mask] - r0_ci_low_mohm[stable_mask]).median()) if stable_mask.any() else np.nan
    mae = float((r0_est_mohm[stable_mask] - r0_true_mohm[stable_mask]).abs().median()) if stable_mask.any() else np.nan
    annotation = (
        f"Stable ratio = {stable_ratio_pct:.1f}%\n"
        f"Median CI width = {median_ci_width:.3f} mΩ\n"
        f"Median |error| = {mae:.3f} mΩ"
    )
    ax.text(
        0.015,
        0.97,
        annotation,
        transform=ax.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#C9CDD3", "boxstyle": "round,pad=0.35"},
        fontsize=8.5,
    )

    ylim = _compute_ylim(df)
    if ylim is not None:
        ax.set_ylim(*ylim)

    ax.set_xlabel("Time [s]")
    ax.set_ylabel(r"$R_0$ [m$\Omega$]")
    ax.set_title(_build_title(csv_path))
    ax.legend(loc="upper right", ncol=3)
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    apply_style()
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    TABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, str]] = []
    for csv_path in sorted(IDENTIFICATION_DIR.glob("*_identification.csv")):
        output_path = FIGURE_DIR / f"{csv_path.stem}.png"
        plot_single_trajectory(csv_path, output_path)
        manifest_rows.append(
            {
                "identification_file": str(csv_path.relative_to(REPO_ROOT)),
                "figure_file": str(output_path.relative_to(REPO_ROOT)),
                "title": _build_title(csv_path),
            }
        )
        print(f"[done] {csv_path.name} -> {output_path.relative_to(REPO_ROOT)}")

    manifest_df = pd.DataFrame(manifest_rows)
    manifest_path = TABLE_DIR / "r0_trajectory_figure_manifest.csv"
    manifest_df.to_csv(manifest_path, index=False)
    print(f"Saved trajectory figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
