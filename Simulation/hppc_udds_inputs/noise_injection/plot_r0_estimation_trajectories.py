from __future__ import annotations

import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[3]
ERROR_ANALYSIS_ROOT = REPO_ROOT / "Simulation" / "hppc_udds_inputs" / "noise_injection" / "error_analysis"
IDENTIFICATION_DIR = ERROR_ANALYSIS_ROOT / "identification"
FIGURE_DIR = ERROR_ANALYSIS_ROOT / "figures" / "r0_trajectory"
TABLE_DIR = ERROR_ANALYSIS_ROOT / "tables"
SOC_DISPLAY_MIN_PCT = 5.0
SOC_DISPLAY_MAX_PCT = 95.0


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
    instant_values = 1000.0 * pd.to_numeric(df["r0_instant_ohm"], errors="coerce") if "r0_instant_ohm" in df.columns else pd.Series(dtype=float)
    raw_values = 1000.0 * pd.to_numeric(df["r0_raw_ohm"], errors="coerce") if "r0_raw_ohm" in df.columns else pd.Series(dtype=float)
    low_values = 1000.0 * pd.to_numeric(df["r0_ci_low_ohm"], errors="coerce")
    high_values = 1000.0 * pd.to_numeric(df["r0_ci_high_ohm"], errors="coerce")

    stable_mask = pd.to_numeric(df["stable_r0_mask"], errors="coerce").fillna(0).astype(bool)
    stable_low = low_values.loc[stable_mask]
    stable_high = high_values.loc[stable_mask]
    stable_est = est_values.loc[stable_mask]
    stable_instant = instant_values.loc[stable_mask] if not instant_values.empty else pd.Series(dtype=float)
    stable_raw = raw_values.loc[stable_mask] if not raw_values.empty else pd.Series(dtype=float)

    candidates = pd.concat(
        [
            true_values.dropna(),
            stable_est.dropna(),
            stable_instant.dropna(),
            stable_raw.dropna(),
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
    soc_pct = 100.0 * pd.to_numeric(df["soc"], errors="coerce")
    display_mask = soc_pct.between(SOC_DISPLAY_MIN_PCT, SOC_DISPLAY_MAX_PCT, inclusive="both")
    df_display = df.loc[display_mask].copy()
    soc_pct_display = soc_pct.loc[display_mask]
    r0_true_mohm = 1000.0 * pd.to_numeric(df["r0_true_ohm"], errors="coerce")
    r0_est_mohm = 1000.0 * pd.to_numeric(df["r0_ohm"], errors="coerce")
    r0_instant_mohm = 1000.0 * pd.to_numeric(df["r0_instant_ohm"], errors="coerce") if "r0_instant_ohm" in df.columns else None
    r0_raw_mohm = 1000.0 * pd.to_numeric(df["r0_raw_ohm"], errors="coerce") if "r0_raw_ohm" in df.columns else None
    r0_ci_low_mohm = 1000.0 * pd.to_numeric(df["r0_ci_low_ohm"], errors="coerce")
    r0_ci_high_mohm = 1000.0 * pd.to_numeric(df["r0_ci_high_ohm"], errors="coerce")
    stable_mask = pd.to_numeric(df["stable_r0_mask"], errors="coerce").fillna(0).astype(bool)
    stable_display_mask = stable_mask & display_mask

    fig, ax = plt.subplots(figsize=(12.5, 4.6))
    stable_df = df.loc[stable_display_mask].copy()
    if not stable_df.empty:
        stable_soc_pct = 100.0 * pd.to_numeric(stable_df["soc"], errors="coerce").to_numpy(dtype=float)
        stable_low = 1000.0 * pd.to_numeric(stable_df["r0_ci_low_ohm"], errors="coerce").to_numpy(dtype=float)
        stable_high = 1000.0 * pd.to_numeric(stable_df["r0_ci_high_ohm"], errors="coerce").to_numpy(dtype=float)
        ax.fill_between(
            stable_soc_pct,
            stable_low,
            stable_high,
            color="#A8DADC",
            alpha=0.40,
            label="Smoothed 95% CI",
        )

    if r0_raw_mohm is not None:
        ax.plot(
            soc_pct_display,
            r0_raw_mohm.loc[display_mask],
            color="#6C757D",
            linewidth=0.8,
            alpha=0.55,
            label="Raw RLS DCR",
        )

    if r0_instant_mohm is not None:
        ax.plot(
            soc_pct_display,
            r0_instant_mohm.loc[display_mask],
            color="#F4A261",
            linewidth=0.85,
            alpha=0.65,
            label="Debiased calibrated DCR",
        )

    ax.scatter(
        soc_pct_display,
        r0_true_mohm.loc[display_mask],
        color="#1D3557",
        s=8,
        alpha=0.45,
        linewidths=0.0,
        label=r"True $R_0$",
    )
    ax.plot(soc_pct_display, r0_est_mohm.loc[display_mask], color="#D62828", linewidth=1.15, alpha=0.95, label="Smoothed DCR")

    stable_ratio_pct = 100.0 * float(stable_display_mask.loc[display_mask].mean()) if display_mask.any() else np.nan
    median_ci_width = float((r0_ci_high_mohm[stable_display_mask] - r0_ci_low_mohm[stable_display_mask]).median()) if stable_display_mask.any() else np.nan
    mae = float((r0_est_mohm[stable_display_mask] - r0_true_mohm[stable_display_mask]).abs().median()) if stable_display_mask.any() else np.nan
    coverage = float(
        100.0
        * (
            (r0_ci_low_mohm[stable_display_mask] <= r0_true_mohm[stable_display_mask])
            & (r0_true_mohm[stable_display_mask] <= r0_ci_high_mohm[stable_display_mask])
        ).mean()
    ) if stable_display_mask.any() else np.nan
    annotation = (
        f"SOC window = {SOC_DISPLAY_MAX_PCT:.0f}–{SOC_DISPLAY_MIN_PCT:.0f}%\n"
        f"Stable ratio = {stable_ratio_pct:.1f}%\n"
        f"CI coverage = {coverage:.1f}%\n"
        f"Median CI width = {median_ci_width:.3f} mΩ\n"
        f"Median |smooth error| = {mae:.3f} mΩ"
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

    ylim = _compute_ylim(df_display)
    if ylim is not None:
        ax.set_ylim(*ylim)

    ax.set_xlim(SOC_DISPLAY_MAX_PCT, SOC_DISPLAY_MIN_PCT)
    ax.set_xlabel("SOC [%]")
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

    manifest_path = TABLE_DIR / "r0_trajectory_figure_manifest.csv"
    pd.DataFrame(manifest_rows).to_csv(manifest_path, index=False)
    print(f"Saved trajectory figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
