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
SOP_ROOT = NOISE_ROOT / "error_analysis" / "sop"
SOP_TABLE_DIR = SOP_ROOT / "tables"
SOP_FIGURE_DIR = SOP_ROOT / "figures"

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

V_MIN_V = 2.0
V_MAX_V = 3.65
Z_SCORE_95 = 1.959963984540054
NOMINAL_CAPACITY_AH = 150.0
SOC_LOWER_CUTOFF = 0.05
SOC_UPPER_CUTOFF = 0.95
R0_FLOOR_OHM = 1.0e-5
DISCHARGE_CURRENT_CAP_A = np.inf
SOC_BIN_EDGES_PCT = [5.0, 30.0, 70.0, 95.0 + 1e-6]
SOC_BIN_LABELS = ["5-30%", "30-70%", "70-95%"]
CRATE_BIN_EDGES = [0.0, 0.5, 2.0, np.inf]
CRATE_BIN_LABELS = ["<0.5C", "0.5-2C", ">2C"]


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


def _safe_positive_sop(ocv: np.ndarray, r_ohm: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return discharge SOP [W] from the DCR-limited voltage constraint."""
    driving = ocv - V_MIN_V
    r_floor = np.where((r_ohm >= R0_FLOOR_OHM) & np.isfinite(r_ohm), r_ohm, R0_FLOOR_OHM)
    i_max_unsat = np.where(driving > 0, driving / r_floor, 0.0)
    i_max = np.minimum(i_max_unsat, DISCHARGE_CURRENT_CAP_A)
    sop = V_MIN_V * np.where(driving > 0, i_max, 0.0)
    saturated = ((i_max_unsat > DISCHARGE_CURRENT_CAP_A) | (r_ohm < R0_FLOOR_OHM)).astype(float)
    return sop, saturated


def _augment_sop_columns(df: pd.DataFrame) -> pd.DataFrame:
    ocv = pd.to_numeric(df["ocv_v"], errors="coerce").to_numpy(dtype=float)
    r0_est_col = "r0_smooth_ohm" if "r0_smooth_ohm" in df.columns else "r0_ohm"
    r0_std_col = "r0_smooth_std_ohm" if "r0_smooth_std_ohm" in df.columns else "r0_std_ohm"
    r0_ci_low_col = "r0_smooth_ci_low_ohm" if "r0_smooth_ci_low_ohm" in df.columns else "r0_ci_low_ohm"
    r0_ci_high_col = "r0_smooth_ci_high_ohm" if "r0_smooth_ci_high_ohm" in df.columns else "r0_ci_high_ohm"
    r0_scale_col = "r0_smooth_ci_calibration_scale" if "r0_smooth_ci_calibration_scale" in df.columns else "r0_ci_calibration_scale"

    r0_est = pd.to_numeric(df[r0_est_col], errors="coerce").to_numpy(dtype=float)
    r0_true = pd.to_numeric(df["r0_true_ohm"], errors="coerce").to_numpy(dtype=float)
    r0_std = pd.to_numeric(df[r0_std_col], errors="coerce").to_numpy(dtype=float)

    r0_std_cal = r0_std
    r0_ci_lo = np.clip(pd.to_numeric(df[r0_ci_low_col], errors="coerce").to_numpy(dtype=float), 1.0e-6, None)
    r0_ci_hi = pd.to_numeric(df[r0_ci_high_col], errors="coerce").to_numpy(dtype=float)
    r0_ci_scale = (
        pd.to_numeric(df[r0_scale_col], errors="coerce").to_numpy(dtype=float)
        if r0_scale_col in df.columns
        else np.ones(len(df), dtype=float)
    )

    sop_true, sop_true_saturated = _safe_positive_sop(ocv, r0_true)
    sop_est, sop_est_saturated = _safe_positive_sop(ocv, r0_est)
    sop_ci_hi, sop_ci_hi_saturated = _safe_positive_sop(ocv, r0_ci_lo)
    sop_ci_lo, sop_ci_lo_saturated = _safe_positive_sop(ocv, r0_ci_hi)

    sop_err = sop_est - sop_true
    with np.errstate(divide="ignore", invalid="ignore"):
        sop_rel_err_pct = 100.0 * np.where(sop_true > 0, sop_err / sop_true, np.nan)

    sop_ci_contains_true = ((sop_ci_lo <= sop_true) & (sop_true <= sop_ci_hi)).astype(int)
    sop_ci_width = sop_ci_hi - sop_ci_lo

    # Expected propagated SOP std via first-order: dP/dR0 = -V_min*(OCV-V_min)/R0^2
    with np.errstate(divide="ignore", invalid="ignore"):
        dp_dr = -V_MIN_V * (ocv - V_MIN_V) / np.where(r0_est > 0, r0_est ** 2, np.nan)
    sop_propagated_std = np.abs(dp_dr) * r0_std_cal

    return df.assign(
        sop_true_w=sop_true,
        sop_est_w=sop_est,
        sop_err_w=sop_err,
        sop_rel_err_pct=sop_rel_err_pct,
        sop_ci_lo_w=sop_ci_lo,
        sop_ci_hi_w=sop_ci_hi,
        sop_ci_width_w=sop_ci_width,
        sop_ci_contains_true=sop_ci_contains_true,
        sop_propagated_std_w=sop_propagated_std,
        sop_true_saturated_flag=sop_true_saturated,
        sop_est_saturated_flag=sop_est_saturated,
        sop_ci_lo_saturated_flag=sop_ci_lo_saturated,
        sop_ci_hi_saturated_flag=sop_ci_hi_saturated,
        r0_std_cal_ohm=r0_std_cal,
        r0_ci_low_cal_ohm=r0_ci_lo,
        r0_ci_high_cal_ohm=r0_ci_hi,
        z_std_calibration=r0_ci_scale,
        z_mean_calibration=0.0,
        calibration_ok=np.isfinite(r0_ci_lo) & np.isfinite(r0_ci_hi) & (r0_ci_hi >= r0_ci_lo),
        sop_r0_source=r0_est_col,
    )


def _assign_soc_bin(soc_series: pd.Series) -> pd.Series:
    soc_pct = 100.0 * pd.to_numeric(soc_series, errors="coerce").clip(lower=0.0, upper=1.0)
    binned = pd.cut(soc_pct, bins=SOC_BIN_EDGES_PCT, labels=SOC_BIN_LABELS, right=False, include_lowest=True)
    return binned.astype(object).where(binned.notna(), "unknown")


def _assign_crate_bin(current_a: pd.Series) -> pd.Series:
    crate = pd.to_numeric(current_a, errors="coerce").abs() / NOMINAL_CAPACITY_AH
    binned = pd.cut(crate, bins=CRATE_BIN_EDGES, labels=CRATE_BIN_LABELS, right=False, include_lowest=True)
    return binned.astype(object).where(binned.notna(), "unknown")


def _build_sop_frame() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for id_path in sorted(IDENTIFICATION_DIR.glob("*_identification.csv")):
        iden = pd.read_csv(id_path)
        if iden.empty:
            continue
        base_code = str(iden["base_dataset_code"].iloc[0])
        case_code = str(iden["noise_case_code"].iloc[0])
        dataset_rel = str(iden["dataset_file"].iloc[0])
        dataset_path = REPO_ROOT / dataset_rel
        ocv_df = pd.read_csv(dataset_path, usecols=["sample_index", "ocv_v"])
        merged = iden.merge(ocv_df, on="sample_index", how="left")
        enriched = _augment_sop_columns(merged)
        frames.append(enriched)
    return pd.concat(frames, ignore_index=True)


def _stable_sop_mask(df: pd.DataFrame) -> pd.Series:
    return (
        df["stable_r0_mask"].astype(bool)
        & (pd.to_numeric(df["soc"], errors="coerce") >= SOC_LOWER_CUTOFF)
        & (pd.to_numeric(df["soc"], errors="coerce") <= SOC_UPPER_CUTOFF)
        & (pd.to_numeric(df["sop_true_w"], errors="coerce") > 0.0)
        & (pd.to_numeric(df["r0_ohm"], errors="coerce") > 0.0)
    )


def _case_summary(df: pd.DataFrame) -> pd.DataFrame:
    subset = df.loc[_stable_sop_mask(df)].copy()
    rows: list[dict[str, object]] = []
    for (base_code, case_code), group in subset.groupby(["base_dataset_code", "noise_case_code"], sort=False):
        err = pd.to_numeric(group["sop_err_w"], errors="coerce").dropna().to_numpy(dtype=float)
        rel = pd.to_numeric(group["sop_rel_err_pct"], errors="coerce").dropna().to_numpy(dtype=float)
        rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "count": int(len(group)),
            "sop_mean_true_w": float(pd.to_numeric(group["sop_true_w"], errors="coerce").mean()),
            "sop_mean_est_w": float(pd.to_numeric(group["sop_est_w"], errors="coerce").mean()),
            "sop_mae_w": float(np.mean(np.abs(err))) if err.size else np.nan,
            "sop_rmse_w": float(np.sqrt(np.mean(err ** 2))) if err.size else np.nan,
            "sop_signed_bias_w": float(np.mean(err)) if err.size else np.nan,
            "sop_rel_err_mae_pct": float(np.mean(np.abs(rel))) if rel.size else np.nan,
            "sop_rel_err_bias_pct": float(np.mean(rel)) if rel.size else np.nan,
            "sop_ci_coverage_pct": 100.0 * float(pd.to_numeric(group["sop_ci_contains_true"], errors="coerce").mean()),
            "sop_ci_median_width_w": float(pd.to_numeric(group["sop_ci_width_w"], errors="coerce").median()),
            "z_std_calibration": float(pd.to_numeric(group["z_std_calibration"], errors="coerce").median()),
            "calibration_ok": bool(group["calibration_ok"].astype(bool).all()),
            "sop_r0_source": str(group["sop_r0_source"].iloc[0]),
        })
    result = pd.DataFrame(rows)
    result["base_order"] = result["base_dataset_code"].map({c: i for i, c in enumerate(BASE_ORDER)}).fillna(999)
    result["noise_order"] = result["noise_case_code"].map({c: i for i, c in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    return result.sort_values(["base_order", "noise_order"]).drop(columns=["base_order", "noise_order"])


def _segment_summary(df: pd.DataFrame, bin_col: str, bin_labels: list[str]) -> pd.DataFrame:
    subset = df.loc[_stable_sop_mask(df)].copy()
    rows: list[dict[str, object]] = []
    for (base_code, case_code, bin_value), group in subset.groupby(["base_dataset_code", "noise_case_code", bin_col], sort=False):
        err = pd.to_numeric(group["sop_err_w"], errors="coerce").dropna().to_numpy(dtype=float)
        rel = pd.to_numeric(group["sop_rel_err_pct"], errors="coerce").dropna().to_numpy(dtype=float)
        rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "bin_label": str(bin_value),
            "count": int(len(group)),
            "sop_mae_w": float(np.mean(np.abs(err))) if err.size else np.nan,
            "sop_signed_bias_w": float(np.mean(err)) if err.size else np.nan,
            "sop_rel_err_mae_pct": float(np.mean(np.abs(rel))) if rel.size else np.nan,
            "sop_rel_err_bias_pct": float(np.mean(rel)) if rel.size else np.nan,
            "sop_ci_coverage_pct": 100.0 * float(pd.to_numeric(group["sop_ci_contains_true"], errors="coerce").mean()),
        })
    result = pd.DataFrame(rows)
    if result.empty:
        return result
    result["bin_order"] = result["bin_label"].map({l: i for i, l in enumerate(bin_labels)}).fillna(999)
    result["base_order"] = result["base_dataset_code"].map({c: i for i, c in enumerate(BASE_ORDER)}).fillna(999)
    result["noise_order"] = result["noise_case_code"].map({c: i for i, c in enumerate(NOISE_CASE_ORDER)}).fillna(999)
    return result.sort_values(["base_order", "noise_order", "bin_order"]).drop(columns=["bin_order", "base_order", "noise_order"])


def _propagation_check(df: pd.DataFrame) -> pd.DataFrame:
    subset = df.loc[_stable_sop_mask(df)].copy()
    rows: list[dict[str, object]] = []
    for (base_code, case_code), group in subset.groupby(["base_dataset_code", "noise_case_code"], sort=False):
        err = pd.to_numeric(group["sop_err_w"], errors="coerce").dropna().to_numpy(dtype=float)
        prop_std = pd.to_numeric(group["sop_propagated_std_w"], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna().to_numpy(dtype=float)
        emp_std = float(np.std(err, ddof=1)) if err.size > 1 else np.nan
        prop_mean = float(np.mean(prop_std)) if prop_std.size else np.nan
        ratio = emp_std / prop_mean if prop_mean and prop_mean > 0 and np.isfinite(emp_std) else np.nan
        rows.append({
            "base_dataset_code": base_code,
            "noise_case_code": case_code,
            "count": int(len(group)),
            "empirical_sop_err_std_w": emp_std,
            "propagated_sop_std_mean_w": prop_mean,
            "ratio_empirical_over_propagated": ratio,
            "calibration_ok": bool(group["calibration_ok"].astype(bool).all()),
        })
    return pd.DataFrame(rows)


def _direction_risk(case_df: pd.DataFrame) -> pd.DataFrame:
    df = case_df.copy()
    df["risk_direction"] = np.where(
        df["sop_signed_bias_w"] > 0, "optimistic (over-discharge risk)",
        np.where(df["sop_signed_bias_w"] < 0, "conservative (safe)", "neutral"),
    )
    df["abs_signed_bias_w"] = df["sop_signed_bias_w"].abs()
    df = df.sort_values(["base_dataset_code", "abs_signed_bias_w"], ascending=[True, False])
    return df[[
        "base_dataset_code", "noise_case_code", "risk_direction",
        "sop_signed_bias_w", "abs_signed_bias_w", "sop_rel_err_bias_pct",
        "sop_mae_w", "sop_ci_coverage_pct", "calibration_ok",
        "sop_r0_source",
    ]]


def _plot_case_heatmap(case_df: pd.DataFrame) -> Path:
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.0), constrained_layout=True)
    specs = [
        ("sop_mae_w", "SOP MAE [W]", "viridis", False),
        ("sop_signed_bias_w", "SOP signed bias [W]", "RdBu_r", True),
        ("sop_rel_err_mae_pct", "SOP |relative error| [%]", "viridis", False),
        ("sop_ci_coverage_pct", "SOP 95% CI coverage [%]", "magma", False),
    ]
    for ax, (col, label, cmap, center_zero) in zip(axes.flatten(), specs):
        pivot = case_df.pivot(index="base_dataset_code", columns="noise_case_code", values=col)
        pivot = pivot.reindex(index=BASE_ORDER, columns=NOISE_CASE_ORDER)
        data = pivot.to_numpy(dtype=float)
        vmax_candidate = np.nanmax(np.abs(data)) if np.any(np.isfinite(data)) else 1.0
        vmax = float(vmax_candidate) if np.isfinite(vmax_candidate) and vmax_candidate > 0 else 1.0
        if center_zero:
            im = ax.imshow(data, aspect="auto", cmap=cmap, vmin=-vmax, vmax=vmax)
        else:
            im = ax.imshow(data, aspect="auto", cmap=cmap, vmin=0.0, vmax=vmax)
        ax.set_xticks(range(len(pivot.columns))); ax.set_xticklabels(pivot.columns, rotation=45, ha="right")
        ax.set_yticks(range(len(pivot.index))); ax.set_yticklabels(pivot.index)
        ax.set_title(label)
        for i in range(pivot.shape[0]):
            for j in range(pivot.shape[1]):
                v = pivot.iloc[i, j]
                if np.isfinite(v):
                    ax.text(j, i, f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}", ha="center", va="center", color="white" if abs(v) > 0.4 * vmax else "black", fontsize=7.0)
        cb = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cb.set_label(label)
    out = SOP_FIGURE_DIR / "sop_case_heatmap.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_segment_heatmap(segment_df: pd.DataFrame, value_col: str, bin_labels: list[str], cbar_label: str, cmap: str, center_zero: bool, filename: str) -> Path:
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
        ax.set_title(f"{base_code}: {cbar_label}")
        for i in range(pivot.shape[0]):
            for j in range(pivot.shape[1]):
                v = pivot.iloc[i, j]
                if np.isfinite(v):
                    fmt = f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}"
                    ax.text(j, i, fmt, ha="center", va="center", color="white" if abs(v) > 0.4 * vmax else "black", fontsize=7.0)
        cb = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cb.set_label(cbar_label)
    out = SOP_FIGURE_DIR / filename
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_direction_risk(case_df: pd.DataFrame) -> Path:
    apply_style()
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 6.0), constrained_layout=True)
    for ax, base_code in zip(axes, BASE_ORDER):
        sub = case_df.loc[case_df["base_dataset_code"] == base_code].copy()
        sub = sub.sort_values("sop_signed_bias_w")
        y = np.arange(len(sub))
        colors = np.where(sub["sop_signed_bias_w"] > 0, "#E63946", "#457B9D")
        bars = ax.barh(y, sub["sop_signed_bias_w"].to_numpy(dtype=float), color=colors)
        ax.set_yticks(y); ax.set_yticklabels(sub["noise_case_code"].to_numpy())
        ax.axvline(0.0, color="#333333", lw=0.8)
        ax.set_xlabel("SOP signed bias [W]  (positive = optimistic / risky)")
        ax.set_title(f"{base_code}: SOP directional risk by noise case")
        for bar, ok in zip(bars, sub["calibration_ok"].to_numpy()):
            if not ok:
                bar.set_hatch("///")
                bar.set_edgecolor("#333333")
    handles = [
        plt.Rectangle((0, 0), 1, 1, color="#E63946", label="Optimistic (over-discharge)"),
        plt.Rectangle((0, 0), 1, 1, color="#457B9D", label="Conservative (safe)"),
        plt.Rectangle((0, 0), 1, 1, facecolor="white", edgecolor="#333333", hatch="///", label="Calibration unreliable"),
    ]
    axes[0].legend(handles=handles, loc="lower right")
    out = SOP_FIGURE_DIR / "sop_direction_risk.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_propagation_check(prop_df: pd.DataFrame) -> Path:
    apply_style()
    fig, ax = plt.subplots(figsize=(7.5, 6.0), constrained_layout=True)
    colors = {"HPPC_standard": "#BC4749", "UDDS_c_rate_mapped": "#1D3557"}
    markers = {"HPPC_standard": "o", "UDDS_c_rate_mapped": "s"}
    finite = prop_df.loc[prop_df[["empirical_sop_err_std_w", "propagated_sop_std_mean_w"]].notna().all(axis=1) & prop_df["calibration_ok"]]
    if not finite.empty:
        vmin = max(float(finite[["empirical_sop_err_std_w", "propagated_sop_std_mean_w"]].min().min()) * 0.5, 1e-2)
        vmax = float(finite[["empirical_sop_err_std_w", "propagated_sop_std_mean_w"]].max().max()) * 2.0
        ref = np.array([vmin, vmax])
        ax.plot(ref, ref, "k--", lw=0.9, label="y = x (ideal)")
        for base_code in BASE_ORDER:
            sub = finite[finite["base_dataset_code"] == base_code]
            if sub.empty:
                continue
            ax.scatter(sub["propagated_sop_std_mean_w"], sub["empirical_sop_err_std_w"],
                       color=colors[base_code], marker=markers[base_code], label=base_code, s=48, edgecolor="white", linewidth=0.6)
            for _, row in sub.iterrows():
                ax.annotate(row["noise_case_code"], (row["propagated_sop_std_mean_w"], row["empirical_sop_err_std_w"]),
                            fontsize=7.5, xytext=(4, 2), textcoords="offset points")
        ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Propagated SOP std (mean) [W]")
    ax.set_ylabel("Empirical SOP error std [W]")
    ax.set_title("SOP CI propagation consistency (calibration_ok cases)")
    ax.legend(loc="upper left")
    out = SOP_FIGURE_DIR / "sop_propagation_check.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def _compute_sop_ylim(subset: pd.DataFrame) -> tuple[float, float] | None:
    series_list = [
        pd.to_numeric(subset["sop_true_w"], errors="coerce"),
        pd.to_numeric(subset["sop_est_w"], errors="coerce"),
        pd.to_numeric(subset["sop_ci_lo_w"], errors="coerce"),
        pd.to_numeric(subset["sop_ci_hi_w"], errors="coerce"),
    ]
    values = pd.concat([series.dropna() for series in series_list], ignore_index=True)
    if values.empty:
        return None

    y_min = float(values.quantile(0.01))
    y_max = float(values.quantile(0.99))
    if not np.isfinite(y_min) or not np.isfinite(y_max):
        return None
    if y_max <= y_min:
        center = float(values.median())
        span = max(abs(center) * 0.1, 1.0)
        return center - span, center + span

    pad = 0.08 * (y_max - y_min)
    lower = max(0.0, y_min - pad)
    upper = y_max + pad
    return lower, upper


def _plot_sop_trajectory(df: pd.DataFrame, base_code: str, case_code: str, filename: str) -> Path | None:
    subset = df.loc[(df["base_dataset_code"] == base_code) & (df["noise_case_code"] == case_code)].copy()
    mask = _stable_sop_mask(subset)
    subset = subset.loc[mask]
    if subset.empty:
        return None
    subset = subset.sort_values("time_s", ascending=True).reset_index(drop=True)
    time_h = pd.to_numeric(subset["time_s"], errors="coerce").to_numpy(dtype=float) / 3600.0
    apply_style()
    fig, ax = plt.subplots(figsize=(9.0, 4.6), constrained_layout=True)
    ax.plot(time_h, subset["sop_true_w"], color="#2A9D8F", lw=1.2, label="SOP true")
    ax.plot(time_h, subset["sop_est_w"], color="#E63946", lw=1.0, alpha=0.9, label="SOP est")
    ax.fill_between(time_h, subset["sop_ci_lo_w"], subset["sop_ci_hi_w"], color="#E63946", alpha=0.18, label="SOP 95% CI (calibrated)")
    ylim = _compute_sop_ylim(subset)
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.set_xlabel("Time [h]")
    ax.set_ylabel("Discharge SOP [W]")
    ax.set_title(f"{base_code} + {case_code}: SOP trajectory (calibration_ok={bool(subset['calibration_ok'].iloc[0])})")
    ax.legend(loc="best")
    out = SOP_FIGURE_DIR / filename
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    return out


def main() -> None:
    SOP_TABLE_DIR.mkdir(parents=True, exist_ok=True)
    SOP_FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    df = _build_sop_frame()
    df["soc_bin"] = _assign_soc_bin(df["soc"])
    df["crate_bin"] = _assign_crate_bin(df["current_true_a"])

    case_df = _case_summary(df)
    soc_df = _segment_summary(df, "soc_bin", SOC_BIN_LABELS)
    crate_df = _segment_summary(df, "crate_bin", CRATE_BIN_LABELS)
    prop_df = _propagation_check(df)
    risk_df = _direction_risk(case_df)

    case_df.to_csv(SOP_TABLE_DIR / "sop_case_summary.csv", index=False)
    soc_df.to_csv(SOP_TABLE_DIR / "sop_soc_segment.csv", index=False)
    crate_df.to_csv(SOP_TABLE_DIR / "sop_crate_segment.csv", index=False)
    prop_df.to_csv(SOP_TABLE_DIR / "sop_propagation_check.csv", index=False)
    risk_df.to_csv(SOP_TABLE_DIR / "sop_direction_risk.csv", index=False)

    fig_paths: list[Path] = []
    fig_paths.append(_plot_case_heatmap(case_df))
    fig_paths.append(_plot_segment_heatmap(soc_df, "sop_signed_bias_w", SOC_BIN_LABELS, "SOC signed bias [W]", "RdBu_r", True, "sop_soc_segment_signed_bias.png"))
    fig_paths.append(_plot_segment_heatmap(soc_df, "sop_mae_w", SOC_BIN_LABELS, "SOC MAE [W]", "viridis", False, "sop_soc_segment_mae.png"))
    fig_paths.append(_plot_segment_heatmap(crate_df, "sop_mae_w", CRATE_BIN_LABELS, "C-rate MAE [W]", "viridis", False, "sop_crate_segment_mae.png"))
    fig_paths.append(_plot_segment_heatmap(crate_df, "sop_signed_bias_w", CRATE_BIN_LABELS, "C-rate signed bias [W]", "RdBu_r", True, "sop_crate_segment_signed_bias.png"))
    fig_paths.append(_plot_direction_risk(case_df))
    fig_paths.append(_plot_propagation_check(prop_df))
    for base_code, case_code, fname in [
        ("UDDS_c_rate_mapped", "CLEAN",       "sop_trajectory_UDDS_CLEAN.png"),
        ("UDDS_c_rate_mapped", "DUAL_ASYM",   "sop_trajectory_UDDS_DUAL_ASYM.png"),
        ("HPPC_standard",      "CLEAN",       "sop_trajectory_HPPC_CLEAN.png"),
        ("HPPC_standard",      "I_HIGH",      "sop_trajectory_HPPC_I_HIGH.png"),
        ("HPPC_standard",      "STRESS_ASYM", "sop_trajectory_HPPC_STRESS_ASYM.png"),
    ]:
        p = _plot_sop_trajectory(df, base_code, case_code, fname)
        if p is not None:
            fig_paths.append(p)

    pd.DataFrame({"figure_file": [str(p.relative_to(REPO_ROOT)) for p in fig_paths]}).to_csv(
        SOP_TABLE_DIR / "sop_figure_manifest.csv", index=False
    )

    print(f"case rows:        {len(case_df)}")
    print(f"soc segment rows: {len(soc_df)}")
    print(f"crate seg rows:   {len(crate_df)}")
    print(f"prop check rows:  {len(prop_df)}")
    print(f"risk rows:        {len(risk_df)}")
    for p in fig_paths:
        print(f"figure: {p.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
