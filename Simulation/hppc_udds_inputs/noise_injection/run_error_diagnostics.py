from __future__ import annotations

import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

NOISE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = NOISE_ROOT.parents[2]
IDENTIFICATION_DIR = NOISE_ROOT / "error_analysis" / "identification"
DIAG_ROOT = NOISE_ROOT / "error_analysis" / "diagnostics"
DIAG_TABLE_DIR = DIAG_ROOT / "tables"
DIAG_FIGURE_DIR = DIAG_ROOT / "figures"

NOISE_CASE_ORDER = [
    "CLEAN",
    "U_LOW", "U_MID", "U_HIGH",
    "I_LOW", "I_MID", "I_HIGH",
    "U_ASYM", "I_ASYM",
    "DUAL_MID", "DUAL_ASYM",
    "BIAS", "OUTLIER",
    "STRESS", "STRESS_ASYM",
]
BASE_ORDER = ["HPPC_standard", "UDDS_c_rate_mapped"]

NOMINAL_CAPACITY_AH = 150.0
SOC_BIN_EDGES_PCT = [0.0, 10.0, 30.0, 70.0, 100.0 + 1e-6]
SOC_BIN_LABELS = ["0-10%", "10-30%", "30-70%", "70-100%"]
CRATE_BIN_EDGES = [0.0, 0.5, 2.0, np.inf]
CRATE_BIN_LABELS = ["<0.5C", "0.5-2C", ">2C"]

Z_1SIGMA_NOMINAL_PCT = 68.27
Z_2SIGMA_NOMINAL_PCT = 95.45
CI95_NOMINAL_PCT = 95.0


def apply_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Serif",
        "font.size": 10.0,
        "axes.titlesize": 11.0,
        "axes.labelsize": 9.6,
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "grid.color": "#D0D4DA",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.7,
        "legend.frameon": False,
        "legend.fontsize": 8.4,
        "xtick.labelsize": 8.4,
        "ytick.labelsize": 8.4,
        "figure.dpi": 160,
        "savefig.dpi": 320,
    })


def _load_all_identifications() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in sorted(IDENTIFICATION_DIR.glob("*_identification.csv")):
        frames.append(pd.read_csv(path))
    return pd.concat(frames, ignore_index=True)


def _stable_subset(df: pd.DataFrame) -> pd.DataFrame:
    mask = df["stable_r0_mask"].astype(bool)
    subset = df.loc[mask].copy()
    subset = subset.loc[pd.to_numeric(subset["r0_std_ohm"], errors="coerce") > 0.0]
    return subset


def _fraction_within(z: pd.Series, threshold: float) -> float:
    finite = z.replace([np.inf, -np.inf], np.nan).dropna()
    if finite.empty:
        return np.nan
    return 100.0 * float((finite.abs() <= threshold).mean())


def _assign_soc_bin(soc_series: pd.Series) -> pd.Series:
    soc_pct = 100.0 * pd.to_numeric(soc_series, errors="coerce").clip(lower=0.0, upper=1.0)
    binned = pd.cut(soc_pct, bins=SOC_BIN_EDGES_PCT, labels=SOC_BIN_LABELS, right=False)
    return binned.astype(object).where(binned.notna(), "unknown")


def _assign_crate_bin(current_a: pd.Series) -> pd.Series:
    crate = pd.to_numeric(current_a, errors="coerce").abs() / NOMINAL_CAPACITY_AH
    binned = pd.cut(crate, bins=CRATE_BIN_EDGES, labels=CRATE_BIN_LABELS, right=False, include_lowest=True)
    return binned.astype(object).where(binned.notna(), "unknown")


def _build_ci_calibration(df: pd.DataFrame) -> pd.DataFrame:
    subset = _stable_subset(df)
    z_score = pd.to_numeric(subset["r0_error_ohm"], errors="coerce") / pd.to_numeric(subset["r0_std_ohm"], errors="coerce")
    subset = subset.assign(z_score=z_score)
    rows: list[dict[str, object]] = []
    for (base_code, case_code), group in subset.groupby(["base_dataset_code", "noise_case_code"], sort=False):
        z = group["z_score"].replace([np.inf, -np.inf], np.nan).dropna()
        rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "stable_count": int(len(group)),
            "z_mean": float(z.mean()) if not z.empty else np.nan,
            "z_std": float(z.std(ddof=1)) if z.size > 1 else np.nan,
            "z_p025": float(z.quantile(0.025)) if not z.empty else np.nan,
            "z_p975": float(z.quantile(0.975)) if not z.empty else np.nan,
            "abs_z_median": float(z.abs().median()) if not z.empty else np.nan,
            "coverage_1sigma_pct": _fraction_within(z, 1.0),
            "coverage_2sigma_pct": _fraction_within(z, 2.0),
            "coverage_ci95_pct": 100.0 * float(pd.to_numeric(group["ci_contains_true"], errors="coerce").mean()),
            "median_ci_width_mohm": 1000.0 * float(pd.to_numeric(group["ci_width_ohm"], errors="coerce").median()),
            "nominal_1sigma_pct": Z_1SIGMA_NOMINAL_PCT,
            "nominal_2sigma_pct": Z_2SIGMA_NOMINAL_PCT,
            "nominal_ci95_pct": CI95_NOMINAL_PCT,
        })
    return pd.DataFrame(rows)


def _build_segment_summary(df: pd.DataFrame, bin_column: str, bin_labels: list[str]) -> pd.DataFrame:
    subset = _stable_subset(df)
    rows: list[dict[str, object]] = []
    for (base_code, case_code, bin_value), group in subset.groupby(["base_dataset_code", "noise_case_code", bin_column], sort=False):
        err = pd.to_numeric(group["r0_error_ohm"], errors="coerce").dropna()
        rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "bin_label": str(bin_value),
            "count": int(len(group)),
            "mae_mohm": 1000.0 * float(err.abs().mean()) if not err.empty else np.nan,
            "signed_bias_mohm": 1000.0 * float(err.mean()) if not err.empty else np.nan,
            "rmse_mohm": 1000.0 * float(np.sqrt(np.mean(np.square(err.to_numpy(dtype=float))))) if not err.empty else np.nan,
            "ci_coverage_pct": 100.0 * float(pd.to_numeric(group["ci_contains_true"], errors="coerce").mean()),
            "median_ci_width_mohm": 1000.0 * float(pd.to_numeric(group["ci_width_ohm"], errors="coerce").median()),
        })
    result = pd.DataFrame(rows)
    if result.empty:
        return result
    result["bin_order"] = result["bin_label"].map({lbl: idx for idx, lbl in enumerate(bin_labels)}).fillna(999)
    result["noise_case_order"] = result["noise_case_code"].map({c: idx for idx, c in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    result = result.sort_values(["base_dataset_code", "noise_case_order", "bin_order"]).drop(columns=["bin_order", "noise_case_order"])
    return result


def _build_bias_attribution(df: pd.DataFrame) -> pd.DataFrame:
    subset = _stable_subset(df)
    per_case_rows: list[dict[str, object]] = []
    for (base_code, case_code), group in subset.groupby(["base_dataset_code", "noise_case_code"], sort=False):
        err = pd.to_numeric(group["r0_error_ohm"], errors="coerce").dropna()
        per_case_rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "signed_bias_mohm": 1000.0 * float(err.mean()) if not err.empty else np.nan,
            "rmse_mohm": 1000.0 * float(np.sqrt(np.mean(np.square(err.to_numpy(dtype=float))))) if not err.empty else np.nan,
            "mae_mohm": 1000.0 * float(err.abs().mean()) if not err.empty else np.nan,
        })
    per_case = pd.DataFrame(per_case_rows)

    clean_df = per_case.loc[per_case["noise_case_code"] == "CLEAN"].rename(columns={
        "signed_bias_mohm": "signed_bias_struct_mohm",
        "rmse_mohm": "rmse_struct_mohm",
        "mae_mohm": "mae_struct_mohm",
    })[["base_dataset_code", "signed_bias_struct_mohm", "rmse_struct_mohm", "mae_struct_mohm"]]

    merged = per_case.merge(clean_df, on="base_dataset_code", how="left")
    merged = merged.loc[merged["noise_case_code"] != "CLEAN"].copy()
    merged["signed_bias_eiv_mohm"] = merged["signed_bias_mohm"] - merged["signed_bias_struct_mohm"]
    merged["rmse_eiv_mohm"] = merged["rmse_mohm"] - merged["rmse_struct_mohm"]
    merged["mae_eiv_mohm"] = merged["mae_mohm"] - merged["mae_struct_mohm"]
    merged["eiv_over_total_signed_pct"] = np.where(
        np.isfinite(merged["signed_bias_mohm"]) & (merged["signed_bias_mohm"].abs() > 1e-9),
        100.0 * merged["signed_bias_eiv_mohm"].abs() / merged["signed_bias_mohm"].abs(),
        np.nan,
    )
    merged["noise_case_order"] = merged["noise_case_code"].map({c: idx for idx, c in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    merged = merged.sort_values(["base_dataset_code", "noise_case_order"]).drop(columns=["noise_case_order"])
    return merged


def _plot_ci_calibration(calibration_df: pd.DataFrame) -> Path:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.0), constrained_layout=True, sharey=True)
    for ax, base_code in zip(axes, BASE_ORDER):
        sub = calibration_df.loc[calibration_df["base_dataset_code"] == base_code]
        sub = sub.set_index("noise_case_code").reindex(NOISE_CASE_ORDER).dropna(subset=["coverage_ci95_pct"])
        x = np.arange(len(sub.index))
        width = 0.28
        ax.bar(x - width, sub["coverage_1sigma_pct"].to_numpy(dtype=float), width=width, color="#457B9D", label="1σ empirical")
        ax.bar(x,         sub["coverage_2sigma_pct"].to_numpy(dtype=float), width=width, color="#1D3557", label="2σ empirical")
        ax.bar(x + width, sub["coverage_ci95_pct"].to_numpy(dtype=float),    width=width, color="#BC4749", label="95% CI empirical")
        ax.axhline(Z_1SIGMA_NOMINAL_PCT, color="#457B9D", ls="--", lw=0.8, alpha=0.7)
        ax.axhline(Z_2SIGMA_NOMINAL_PCT, color="#1D3557", ls="--", lw=0.8, alpha=0.7)
        ax.axhline(CI95_NOMINAL_PCT,     color="#BC4749", ls="--", lw=0.8, alpha=0.7)
        ax.set_xticks(x); ax.set_xticklabels(sub.index, rotation=45, ha="right")
        ax.set_ylabel("Empirical coverage [%]")
        ax.set_ylim(0, 105)
        ax.set_title(f"{base_code}: nominal vs empirical coverage")
        ax.legend(loc="lower right", ncol=1)
    out = DIAG_FIGURE_DIR / "ci_calibration.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_segment_heatmap(segment_df: pd.DataFrame, value_col: str, bin_labels: list[str], title_fmt: str, cbar_label: str, cmap: str, center_zero: bool, filename: str) -> Path:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(15.0, 4.8), constrained_layout=True)
    values = pd.to_numeric(segment_df[value_col], errors="coerce").to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    vmax = float(np.max(np.abs(finite))) if finite.size else 1.0
    if not np.isfinite(vmax) or vmax == 0.0:
        vmax = 1.0
    for ax, base_code in zip(axes, BASE_ORDER):
        sub = segment_df.loc[segment_df["base_dataset_code"] == base_code]
        if sub.empty:
            ax.set_visible(False)
            continue
        pivot = sub.pivot(index="bin_label", columns="noise_case_code", values=value_col)
        pivot = pivot.reindex(index=bin_labels, columns=NOISE_CASE_ORDER)
        data = pivot.to_numpy(dtype=float)
        if center_zero:
            im = ax.imshow(data, aspect="auto", cmap=cmap, vmin=-vmax, vmax=vmax)
        else:
            im = ax.imshow(data, aspect="auto", cmap=cmap, vmin=0.0, vmax=vmax)
        ax.set_xticks(range(len(pivot.columns))); ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
        ax.set_yticks(range(len(pivot.index))); ax.set_yticklabels(pivot.index)
        ax.set_title(title_fmt.format(base=base_code))
        for i in range(pivot.shape[0]):
            for j in range(pivot.shape[1]):
                v = pivot.iloc[i, j]
                if np.isfinite(v):
                    text_color = "white" if not center_zero else ("white" if abs(v) > 0.5 * vmax else "black")
                    ax.text(j, i, f"{v:.2f}", ha="center", va="center", color=text_color, fontsize=6.8)
        cb = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cb.set_label(cbar_label)
    out = DIAG_FIGURE_DIR / filename
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_bias_attribution(attribution_df: pd.DataFrame) -> Path:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.6), constrained_layout=True)
    case_order = [c for c in NOISE_CASE_ORDER if c != "CLEAN"]
    for ax, base_code in zip(axes, BASE_ORDER):
        sub = attribution_df.loc[attribution_df["base_dataset_code"] == base_code].copy()
        sub = sub.set_index("noise_case_code").reindex(case_order).dropna(subset=["signed_bias_mohm"])
        y = np.arange(len(sub.index))
        struct = sub["signed_bias_struct_mohm"].to_numpy(dtype=float)
        eiv = sub["signed_bias_eiv_mohm"].to_numpy(dtype=float)
        ax.barh(y, struct, color="#A8DADC", label="Δ_struct (clean baseline)")
        ax.barh(y, eiv, left=struct, color="#E63946", label="Δ_EIV (noise − clean)")
        ax.set_yticks(y); ax.set_yticklabels(sub.index)
        ax.invert_yaxis()
        ax.axvline(0.0, color="#333333", lw=0.8)
        ax.set_xlabel("Signed bias [mΩ]")
        ax.set_title(f"{base_code}: signed bias decomposition")
        ax.legend(loc="lower right")
    out = DIAG_FIGURE_DIR / "bias_attribution.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def main() -> None:
    DIAG_TABLE_DIR.mkdir(parents=True, exist_ok=True)
    DIAG_FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    df = _load_all_identifications()
    df["soc_bin"] = _assign_soc_bin(df["soc"])
    df["crate_bin"] = _assign_crate_bin(df["current_true_a"])

    calibration_df = _build_ci_calibration(df)
    soc_df = _build_segment_summary(df, "soc_bin", SOC_BIN_LABELS)
    crate_df = _build_segment_summary(df, "crate_bin", CRATE_BIN_LABELS)
    attribution_df = _build_bias_attribution(df)

    calibration_df.to_csv(DIAG_TABLE_DIR / "ci_calibration.csv", index=False)
    soc_df.to_csv(DIAG_TABLE_DIR / "soc_segment_summary.csv", index=False)
    crate_df.to_csv(DIAG_TABLE_DIR / "crate_segment_summary.csv", index=False)
    attribution_df.to_csv(DIAG_TABLE_DIR / "bias_attribution.csv", index=False)

    fig_paths = [
        _plot_ci_calibration(calibration_df),
        _plot_segment_heatmap(soc_df, "signed_bias_mohm", SOC_BIN_LABELS, "{base}: SOC-binned signed bias", "Signed bias [mΩ]", "RdBu_r", True, "soc_segment_signed_bias.png"),
        _plot_segment_heatmap(soc_df, "mae_mohm", SOC_BIN_LABELS, "{base}: SOC-binned MAE", "MAE [mΩ]", "viridis", False, "soc_segment_mae.png"),
        _plot_segment_heatmap(crate_df, "mae_mohm", CRATE_BIN_LABELS, "{base}: C-rate-binned MAE", "MAE [mΩ]", "viridis", False, "crate_segment_mae.png"),
        _plot_segment_heatmap(crate_df, "signed_bias_mohm", CRATE_BIN_LABELS, "{base}: C-rate-binned signed bias", "Signed bias [mΩ]", "RdBu_r", True, "crate_segment_signed_bias.png"),
        _plot_bias_attribution(attribution_df),
    ]
    pd.DataFrame({"figure_file": [str(p.relative_to(REPO_ROOT)) for p in fig_paths]}).to_csv(
        DIAG_TABLE_DIR / "diagnostics_figure_manifest.csv", index=False
    )

    print(f"CI calibration rows: {len(calibration_df)}")
    print(f"SOC segment rows:    {len(soc_df)}")
    print(f"C-rate segment rows: {len(crate_df)}")
    print(f"Attribution rows:    {len(attribution_df)}")
    for p in fig_paths:
        print(f"figure: {p.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
