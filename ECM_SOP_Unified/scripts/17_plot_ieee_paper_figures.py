from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT_DIR / "docs" / "paper_figures"

SIM_DCR_SUMMARY = ROOT_DIR / "Simulation" / "hppc_udds_inputs" / "noise_injection" / "error_analysis" / "tables" / "noise_error_case_summary.csv"
SIM_DCR_IDENT_DIR = ROOT_DIR / "Simulation" / "hppc_udds_inputs" / "noise_injection" / "error_analysis" / "identification"
SIM_SOP_FIG_DIR = ROOT_DIR / "Simulation" / "hppc_udds_inputs" / "noise_injection" / "error_analysis" / "sop" / "figures"
SIM_DATASET_DIR = ROOT_DIR / "Simulation" / "hppc_udds_inputs" / "datasets"
DCR_TRUSTED_FILE = ROOT_DIR / "ECM_SOP_Unified" / "data" / "params" / "dcr_r0_summary.csv"
STATE_FILE = ROOT_DIR / "ECM_SOP_Unified" / "results" / "tables" / "state_estimation.csv"
SOP_SEQ_FILE = ROOT_DIR / "ECM_SOP_Unified" / "results" / "tables" / "sop_validation_sequence.csv"
BENCH_CASE_FILE = ROOT_DIR / "ECM_SOP_Unified" / "results" / "experiments" / "sop_experiment_cases_pilot_core.csv"
BENCH_POINT_FILE = ROOT_DIR / "ECM_SOP_Unified" / "results" / "experiments" / "sop_experiment_points_pilot_core.csv"

DATASET_LABELS = {
    "UDDS_c_rate_mapped": "UDDS",
    "HPPC_standard": "HPPC",
}

DATASET_STYLES = {
    "UDDS_c_rate_mapped": {"color": "#1f4e79", "marker": "o", "linestyle": "-"},
    "HPPC_standard": {"color": "#b03a2e", "marker": "s", "linestyle": "--"},
}

CYCLE_COLORS = {
    "UDDS": "#1f4e79",
    "HWFET": "#2e8b57",
    "US06": "#b03a2e",
}

CASE_ORDER = ["CLEAN", "U_HIGH", "DUAL_ASYM", "I_HIGH"]
CASE_LABELS = {
    "CLEAN": "Clean",
    "U_HIGH": "U high",
    "DUAL_ASYM": "Dual asym",
    "I_HIGH": "I high",
}
SOP_V_MIN_V = 2.0
SOP_R0_FLOOR_OHM = 1.0e-5
SOP_SOC_MIN = 0.05
SOP_SOC_MAX = 0.95
SINGLE_COLUMN_LABEL_SIZE_PT = 9.0


def apply_ieee_style() -> None:
    preferred_fonts = ["Times New Roman", "Nimbus Roman", "Liberation Serif", "DejaVu Serif"]
    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    selected_font = next((font for font in preferred_fonts if font in available_fonts), "DejaVu Serif")

    plt.rcParams.update(
        {
            "font.family": selected_font,
            "font.size": 9.0,
            "axes.titlesize": 9.0,
            "axes.labelsize": 9.0,
            "axes.linewidth": 0.7,
            "axes.grid": True,
            "grid.color": "#D5D9E0",
            "grid.linewidth": 0.45,
            "grid.alpha": 0.75,
            "legend.frameon": True,
            "legend.framealpha": 0.96,
            "legend.edgecolor": "#D0D4DA",
            "legend.fontsize": 8.0,
            "xtick.labelsize": 9.0,
            "ytick.labelsize": 9.0,
            "lines.linewidth": 1.2,
            "savefig.dpi": 400,
            "figure.dpi": 180,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "mathtext.fontset": "dejavuserif",
        }
    )


def ensure_output_dir() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def save_figure(fig: plt.Figure, stem: str) -> list[Path]:
    outputs: list[Path] = []
    for suffix in (".pdf", ".png"):
        path = OUTPUT_DIR / f"{stem}{suffix}"
        fig.savefig(path, bbox_inches="tight", pad_inches=0.02)
        outputs.append(path)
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
        fontsize=9.0,
        fontweight="bold",
        color="#16212b",
    )


def sample_frame(df: pd.DataFrame, max_points: int = 1400) -> pd.DataFrame:
    if len(df) <= max_points:
        return df.copy()
    indices = np.linspace(0, len(df) - 1, max_points).round().astype(int)
    return df.iloc[indices].copy()


def aggregate_by_soc(df: pd.DataFrame, columns: list[str], bin_width_pct: float = 1.0) -> pd.DataFrame:
    working = df.copy()
    working["soc_bin"] = (np.round((100.0 * working["soc"]) / bin_width_pct) * bin_width_pct).astype(float)
    grouped = working.groupby("soc_bin", as_index=False)[["soc"] + columns].median(numeric_only=True)
    return grouped.sort_values("soc", ascending=False).reset_index(drop=True)


def light_spines(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def set_single_column_label_size(ax: plt.Axes, size_pt: float = SINGLE_COLUMN_LABEL_SIZE_PT) -> None:
    ax.xaxis.label.set_size(size_pt)
    ax.yaxis.label.set_size(size_pt)
    ax.tick_params(axis="both", labelsize=size_pt)


def plot_dcr_trajectory(ax: plt.Axes, ident_file: Path, summary_row: pd.Series, title: str, label: str) -> None:
    df = pd.read_csv(ident_file).replace([np.inf, -np.inf], np.nan)
    df = df.sort_values("sample_index").copy()
    stable_mask = pd.to_numeric(df.get("stable_r0_mask"), errors="coerce").fillna(False).astype(bool)
    if stable_mask.any():
        df = df.loc[stable_mask].copy()
    soc_pct_full = 100.0 * pd.to_numeric(df["soc"], errors="coerce")
    df = df.loc[soc_pct_full.between(5.0, 95.0, inclusive="both")].copy()
    df = df.dropna(subset=["soc", "r0_true_ohm", "r0_ohm", "r0_ci_low_ohm", "r0_ci_high_ohm"])
    df = aggregate_by_soc(df, ["r0_true_ohm", "r0_ohm", "r0_ci_low_ohm", "r0_ci_high_ohm"], bin_width_pct=1.0)

    soc_pct = 100.0 * df["soc"].to_numpy(dtype=float)
    true_mohm = 1000.0 * df["r0_true_ohm"].to_numpy(dtype=float)
    est_mohm = 1000.0 * df["r0_ohm"].to_numpy(dtype=float)
    ci_low = 1000.0 * df["r0_ci_low_ohm"].to_numpy(dtype=float)
    ci_high = 1000.0 * df["r0_ci_high_ohm"].to_numpy(dtype=float)

    ax.fill_between(soc_pct, ci_low, ci_high, color="#8fb9dd", alpha=0.28, linewidth=0.0, label="95% CI")
    ax.plot(soc_pct, est_mohm, color="#1f4e79", linewidth=1.15, label="Est.")
    ax.plot(soc_pct, true_mohm, color="#4d4d4d", linewidth=1.0, linestyle="--", label="True")

    all_values = np.concatenate([true_mohm, est_mohm, ci_low, ci_high])
    finite_values = all_values[np.isfinite(all_values)]
    if finite_values.size > 0:
        y_low = np.percentile(finite_values, 1.0)
        y_high = np.percentile(finite_values, 99.0)
        if y_high > y_low:
            pad = 0.10 * (y_high - y_low)
            ax.set_ylim(y_low - pad, y_high + pad)

    text = (
        f"MAE = {summary_row['mae_mohm']:.3f} m$\\Omega$\n"
        f"CIW = {summary_row['median_ci_width_mohm']:.3f} m$\\Omega$\n"
        f"Stab. = {summary_row['stable_ratio_pct']:.1f}%"
    )
    ax.text(
        0.98,
        0.04,
        text,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )

    ax.set_title(title)
    ax.set_xlabel("SOC (%)")
    ax.set_ylabel(r"$R_0$ (m$\Omega$)")
    ax.invert_xaxis()
    ax.xaxis.set_major_locator(MaxNLocator(5))
    light_spines(ax)
    add_panel_label(ax, label)


def plot_selected_case_metric(
    ax: plt.Axes,
    summary_df: pd.DataFrame,
    metric: str,
    ylabel: str,
    title: str,
    label: str,
    log_scale: bool = False,
) -> None:
    x = np.arange(len(CASE_ORDER))
    for dataset, style in DATASET_STYLES.items():
        subset = (
            summary_df.loc[
                (summary_df["base_dataset_code"] == dataset) & (summary_df["noise_case_code"].isin(CASE_ORDER)),
                ["noise_case_code", metric],
            ]
            .drop_duplicates("noise_case_code")
            .set_index("noise_case_code")
            .reindex(CASE_ORDER)
        )
        ax.plot(
            x,
            subset[metric].to_numpy(dtype=float),
            color=style["color"],
            marker=style["marker"],
            linestyle=style["linestyle"],
            markersize=4.0,
            label=DATASET_LABELS[dataset],
        )

    ax.set_xticks(x, [CASE_LABELS[case] for case in CASE_ORDER])
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if log_scale:
        ax.set_yscale("log")
    light_spines(ax)
    add_panel_label(ax, label)


def generate_dcr_validation_figure() -> list[Path]:
    summary_df = pd.read_csv(SIM_DCR_SUMMARY)
    fig, axes = plt.subplots(2, 2, figsize=(7.05, 4.35), constrained_layout=True)
    axes = axes.ravel()

    panel_cases = [
        ("CLEAN", "UDDS clean"),
        ("U_HIGH", "UDDS high voltage noise"),
        ("I_HIGH", "UDDS high current noise"),
        ("DUAL_ASYM", "UDDS dual asymmetric noise"),
    ]
    for ax, (case_code, title), label in zip(axes, panel_cases, ["(a)", "(b)", "(c)", "(d)"]):
        summary_row = summary_df.loc[
            (summary_df["base_dataset_code"] == "UDDS_c_rate_mapped")
            & (summary_df["noise_case_code"] == case_code)
        ].iloc[0]
        plot_dcr_trajectory(
            ax,
            SIM_DCR_IDENT_DIR / f"UDDS_c_rate_mapped_{case_code}_identification.csv",
            summary_row,
            title,
            label,
        )
    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        axes[0].legend(handles, labels, loc="upper right", ncol=1)

    return save_figure(fig, "fig_ieee_dcr_validation")


def generate_dcr_error_band_single_figure() -> list[Path]:
    summary_df = pd.read_csv(SIM_DCR_SUMMARY)
    summary_row = summary_df.loc[
        (summary_df["base_dataset_code"] == "UDDS_c_rate_mapped")
        & (summary_df["noise_case_code"] == "DUAL_ASYM")
    ].iloc[0]

    fig, ax = plt.subplots(1, 1, figsize=(3.45, 2.35), constrained_layout=True)
    plot_dcr_trajectory(
        ax,
        SIM_DCR_IDENT_DIR / "UDDS_c_rate_mapped_DUAL_ASYM_identification.csv",
        summary_row,
        "UDDS dual-noise DCR error band",
        "",
    )
    ax.set_title("")
    set_single_column_label_size(ax)
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="upper left", ncol=3, fontsize=SINGLE_COLUMN_LABEL_SIZE_PT)
    return save_figure(fig, "fig_ieee_dcr_error_band_single")


def plot_trusted_dcr(ax: plt.Axes, dcr_df: pd.DataFrame, label: str) -> None:
    styles = {
        "discharge": {"color": "#1f4e79", "linestyle": "-", "label": "Discharge"},
        "charge": {"color": "#b03a2e", "linestyle": "--", "label": "Charge"},
    }
    for direction, style in styles.items():
        subset = (
            dcr_df.loc[dcr_df["direction"] == direction]
            .sort_values("soc")
            .groupby("soc", as_index=False)[["r0_mean_ohm", "r0_ci_low_ohm", "r0_ci_high_ohm", "r0_std_ohm"]]
            .median(numeric_only=True)
        )
        if subset.empty:
            continue
        for column in ["r0_mean_ohm", "r0_ci_low_ohm", "r0_ci_high_ohm"]:
            subset[column] = subset[column].rolling(window=5, center=True, min_periods=1).median()
        x = 100.0 * subset["soc"].to_numpy(dtype=float)
        mean = 1000.0 * subset["r0_mean_ohm"].to_numpy(dtype=float)
        low = 1000.0 * subset["r0_ci_low_ohm"].to_numpy(dtype=float)
        high = 1000.0 * subset["r0_ci_high_ohm"].to_numpy(dtype=float)
        ax.fill_between(x, low, high, color=style["color"], alpha=0.15, linewidth=0.0)
        ax.plot(x, mean, color=style["color"], linestyle=style["linestyle"], label=style["label"])

    text = (
        f"Rows = {len(dcr_df)}\n"
        f"Median mean = {1000.0 * dcr_df['r0_mean_ohm'].median():.3f} m$\\Omega$\n"
        f"Median std = {1000.0 * dcr_df['r0_std_ohm'].median():.3f} m$\\Omega$"
    )
    ax.text(
        0.98,
        0.04,
        text,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )
    ax.set_xlabel("SOC (%)")
    ax.set_ylabel(r"$R_0$ (m$\Omega$)")
    ax.set_title("Trusted DCR statistics")
    ax.invert_xaxis()
    ax.xaxis.set_major_locator(MaxNLocator(5))
    light_spines(ax)
    add_panel_label(ax, label)


def plot_state_uncertainty(ax: plt.Axes, state_df: pd.DataFrame, seq_df: pd.DataFrame, label: str) -> None:
    sample_indices = seq_df["sample_index"].astype(int).clip(lower=0, upper=len(state_df) - 1)
    sampled_state = state_df.iloc[sample_indices].reset_index(drop=True)
    time_h = sampled_state["time_s"].to_numpy(dtype=float) / 3600.0

    ax.plot(
        time_h,
        100.0 * sampled_state["soc_abs_error"].to_numpy(dtype=float),
        color="#1f4e79",
        label="SOC abs. error",
    )
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("SOC error (%)", color="#1f4e79")
    ax.tick_params(axis="y", labelcolor="#1f4e79")
    light_spines(ax)

    twin = ax.twinx()
    twin.plot(
        time_h,
        1000.0 * seq_df["discharge_r0_std_ohm"].to_numpy(dtype=float),
        color="#2e8b57",
        linestyle="-",
        label="Discharge $R_0$ std",
    )
    twin.plot(
        time_h,
        1000.0 * seq_df["charge_r0_std_ohm"].to_numpy(dtype=float),
        color="#b03a2e",
        linestyle="--",
        label="Charge $R_0$ std",
    )
    twin.set_ylabel(r"$R_0$ std (m$\Omega$)", color="#2e8b57")
    twin.tick_params(axis="y", labelcolor="#2e8b57")
    twin.spines["top"].set_visible(False)

    metrics = (
        f"SOC MAE = {100.0 * state_df['soc_abs_error'].mean():.3f}%\n"
        f"SOC MaxAE = {100.0 * state_df['soc_abs_error'].max():.3f}%"
    )
    ax.text(
        0.02,
        0.96,
        metrics,
        transform=ax.transAxes,
        ha="left",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )

    handles_1, labels_1 = ax.get_legend_handles_labels()
    handles_2, labels_2 = twin.get_legend_handles_labels()
    ax.legend(handles_1 + handles_2, labels_1 + labels_2, loc="upper right", ncol=1)
    ax.set_title("SOC error and injected DCR uncertainty")
    add_panel_label(ax, label)


def plot_current_envelope(ax: plt.Axes, seq_df: pd.DataFrame, label: str) -> None:
    seq = seq_df.sort_values("time_s").copy()
    time_h = seq["time_s"].to_numpy(dtype=float) / 3600.0

    discharge_nom = seq["discharge_current_smoothed_a"].to_numpy(dtype=float)
    discharge_cons = seq["discharge_current_conservative_a"].to_numpy(dtype=float)
    discharge_aggr = seq["discharge_current_aggressive_a"].to_numpy(dtype=float)
    charge_nom = np.abs(seq["charge_current_smoothed_a"].to_numpy(dtype=float))
    charge_cons = np.abs(seq["charge_current_conservative_a"].to_numpy(dtype=float))
    charge_aggr = np.abs(seq["charge_current_aggressive_a"].to_numpy(dtype=float))

    ax.fill_between(time_h, discharge_cons, discharge_aggr, color="#1f4e79", alpha=0.16, linewidth=0.0)
    ax.plot(time_h, discharge_nom, color="#1f4e79", label="Discharge nominal")
    ax.fill_between(time_h, np.minimum(charge_cons, charge_aggr), np.maximum(charge_cons, charge_aggr), color="#b03a2e", alpha=0.16, linewidth=0.0)
    ax.plot(time_h, charge_nom, color="#b03a2e", linestyle="--", label="Charge magnitude")

    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Current limit (A)")
    ax.set_title("Direct SOP current envelopes")
    ax.legend(loc="upper right", ncol=1)
    light_spines(ax)
    add_panel_label(ax, label)


def plot_power_envelope(ax: plt.Axes, seq_df: pd.DataFrame, label: str) -> None:
    seq = seq_df.sort_values("time_s").copy()
    time_h = seq["time_s"].to_numpy(dtype=float) / 3600.0
    voltage = seq["estimated_terminal_voltage_v"].abs().to_numpy(dtype=float)

    discharge_nom = np.abs(seq["discharge_power_smoothed_w"].to_numpy(dtype=float))
    charge_nom = np.abs(seq["charge_power_smoothed_w"].to_numpy(dtype=float))
    discharge_cons = voltage * np.abs(seq["discharge_current_conservative_a"].to_numpy(dtype=float))
    discharge_aggr = voltage * np.abs(seq["discharge_current_aggressive_a"].to_numpy(dtype=float))
    charge_cons = voltage * np.abs(seq["charge_current_conservative_a"].to_numpy(dtype=float))
    charge_aggr = voltage * np.abs(seq["charge_current_aggressive_a"].to_numpy(dtype=float))

    ax.fill_between(time_h, np.minimum(discharge_cons, discharge_aggr), np.maximum(discharge_cons, discharge_aggr), color="#1f4e79", alpha=0.16, linewidth=0.0)
    ax.plot(time_h, discharge_nom, color="#1f4e79", label="Discharge nominal")
    ax.fill_between(time_h, np.minimum(charge_cons, charge_aggr), np.maximum(charge_cons, charge_aggr), color="#b03a2e", alpha=0.16, linewidth=0.0)
    ax.plot(time_h, charge_nom, color="#b03a2e", linestyle="--", label="Charge magnitude")

    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Power (W)")
    ax.set_title("Direct SOP power envelopes")
    ax.legend(loc="upper right", ncol=1)
    light_spines(ax)
    add_panel_label(ax, label)


def generate_integrated_pipeline_figure() -> list[Path]:
    dcr_df = pd.read_csv(DCR_TRUSTED_FILE)
    state_df = pd.read_csv(STATE_FILE)
    seq_df = pd.read_csv(SOP_SEQ_FILE)

    fig, axes = plt.subplots(2, 2, figsize=(7.05, 4.45), constrained_layout=True)
    axes = axes.ravel()

    plot_trusted_dcr(axes[0], dcr_df, "(a)")
    plot_state_uncertainty(axes[1], state_df, seq_df, "(b)")
    plot_current_envelope(axes[2], seq_df, "(c)")
    plot_power_envelope(axes[3], seq_df, "(d)")
    axes[0].legend(loc="upper right", ncol=1)

    return save_figure(fig, "fig_ieee_integrated_pipeline")


def _compute_discharge_sop(ocv_v: pd.Series, r0_ohm: pd.Series) -> np.ndarray:
    ocv = pd.to_numeric(ocv_v, errors="coerce").to_numpy(dtype=float)
    r0 = pd.to_numeric(r0_ohm, errors="coerce").to_numpy(dtype=float)
    r0 = np.where((r0 >= SOP_R0_FLOOR_OHM) & np.isfinite(r0), r0, SOP_R0_FLOOR_OHM)
    driving_voltage = ocv - SOP_V_MIN_V
    current = np.where(driving_voltage > 0.0, driving_voltage / r0, 0.0)
    return SOP_V_MIN_V * current


def _load_sop_case(base_code: str, case_code: str) -> pd.DataFrame:
    ident_file = SIM_DCR_IDENT_DIR / f"{base_code}_{case_code}_identification.csv"
    df = pd.read_csv(ident_file).replace([np.inf, -np.inf], np.nan)
    dataset_path = ROOT_DIR / str(df["dataset_file"].iloc[0])
    ocv_df = pd.read_csv(dataset_path, usecols=["sample_index", "ocv_v"])
    df = df.merge(ocv_df, on="sample_index", how="left")
    stable = pd.to_numeric(df["stable_r0_mask"], errors="coerce").fillna(False).astype(bool)
    soc = pd.to_numeric(df["soc"], errors="coerce")
    df = df.loc[stable & soc.between(SOP_SOC_MIN, SOP_SOC_MAX, inclusive="both")].copy()
    df = df.sort_values("time_s", ascending=True).reset_index(drop=True)

    df["sop_true_w"] = _compute_discharge_sop(df["ocv_v"], df["r0_true_ohm"])
    df["sop_est_w"] = _compute_discharge_sop(df["ocv_v"], df["r0_smooth_ohm"])
    df["sop_ci_lo_w"] = _compute_discharge_sop(df["ocv_v"], df["r0_smooth_ci_high_ohm"])
    df["sop_ci_hi_w"] = _compute_discharge_sop(df["ocv_v"], df["r0_smooth_ci_low_ohm"].clip(lower=SOP_R0_FLOOR_OHM))
    return sample_frame(df.dropna(subset=["time_s", "sop_true_w", "sop_est_w", "sop_ci_lo_w", "sop_ci_hi_w"]), 1800)


def _plot_sop_case(ax: plt.Axes, base_code: str, case_code: str, title: str, label: str) -> None:
    df = _load_sop_case(base_code, case_code)
    time_h = pd.to_numeric(df["time_s"], errors="coerce").to_numpy(dtype=float) / 3600.0
    true_w = pd.to_numeric(df["sop_true_w"], errors="coerce").to_numpy(dtype=float)
    est_w = pd.to_numeric(df["sop_est_w"], errors="coerce").to_numpy(dtype=float)
    ci_low = pd.to_numeric(df["sop_ci_lo_w"], errors="coerce").to_numpy(dtype=float)
    ci_high = pd.to_numeric(df["sop_ci_hi_w"], errors="coerce").to_numpy(dtype=float)

    ax.fill_between(time_h, ci_low, ci_high, color="#e76f51", alpha=0.18, linewidth=0.0, label="95% SOP band")
    ax.plot(time_h, true_w, color="#2a9d8f", linewidth=1.05, label="True SOP")
    ax.plot(time_h, est_w, color="#b03a2e", linewidth=0.95, label="Estimated SOP")

    finite_values = np.concatenate([true_w, est_w, ci_low, ci_high])
    finite_values = finite_values[np.isfinite(finite_values)]
    if finite_values.size:
        y_low, y_high = np.percentile(finite_values, [1.0, 99.0])
        if y_high > y_low:
            pad = 0.08 * (y_high - y_low)
            ax.set_ylim(y_low - pad, y_high + pad)

    err = est_w - true_w
    mae = np.nanmean(np.abs(err))
    coverage = np.nanmean((ci_low <= true_w) & (true_w <= ci_high)) * 100.0
    ax.text(
        0.02,
        0.04,
        f"MAE = {mae:.1f} W\nCoverage = {coverage:.1f}%",
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=8.0,
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )
    ax.set_title(title)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Discharge SOP (W)")
    ax.xaxis.set_major_locator(MaxNLocator(5))
    light_spines(ax)
    add_panel_label(ax, label)


def generate_sop_validation_figure() -> list[Path]:
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.35), constrained_layout=True)
    _plot_sop_case(axes[0], "UDDS_c_rate_mapped", "CLEAN", "UDDS clean SOP trajectory", "(a)")
    _plot_sop_case(axes[1], "UDDS_c_rate_mapped", "DUAL_ASYM", "UDDS dual-noise SOP trajectory", "(b)")
    axes[0].legend(loc="upper right", ncol=1)

    return save_figure(fig, "fig_ieee_sop_validation")


def prepare_case_labels(case_df: pd.DataFrame) -> pd.DataFrame:
    prepared = case_df.copy()
    prepared["case_label"] = prepared.apply(
        lambda row: f"{row['cycle']}\nSOC$_0$={row['initial_soc']:.1f}",
        axis=1,
    )
    return prepared.sort_values(["cycle", "initial_soc"]).reset_index(drop=True)


def plot_speedup(ax: plt.Axes, case_df: pd.DataFrame, label: str) -> None:
    prepared = prepare_case_labels(case_df)
    x = np.arange(len(prepared))
    colors = [CYCLE_COLORS.get(cycle, "#4d4d4d") for cycle in prepared["cycle"]]
    hatches = ["//" if np.isclose(soc, 0.2) else "" for soc in prepared["initial_soc"]]
    bars = ax.bar(x, prepared["runtime_speedup_mean"], color=colors, width=0.62, edgecolor="#334", linewidth=0.5)
    for bar, hatch in zip(bars, hatches):
        bar.set_hatch(hatch)
    ax.axhline(prepared["runtime_speedup_mean"].mean(), color="#555555", linestyle="--", linewidth=0.9)
    ax.set_xticks(x, prepared["case_label"])
    ax.set_ylabel("Mean speedup (-)")
    ax.set_title("Runtime speedup by case")
    ax.text(
        0.98,
        0.96,
        f"Overall mean = {prepared['runtime_speedup_mean'].mean():.1f}$\\times$",
        transform=ax.transAxes,
        ha="right",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )
    light_spines(ax)
    add_panel_label(ax, label)


def plot_parity(ax: plt.Axes, point_df: pd.DataFrame, label: str) -> None:
    marker_map = {0.2: "o", 0.8: "^"}
    for cycle, cycle_group in point_df.groupby("cycle"):
        for initial_soc, group in cycle_group.groupby("initial_soc"):
            ax.scatter(
                group["legacy_discharge_current_a"],
                group["accelerated_discharge_current_a"],
                s=16,
                alpha=0.72,
                color=CYCLE_COLORS.get(cycle, "#4d4d4d"),
                marker=marker_map.get(round(float(initial_soc), 1), "o"),
                label=f"{cycle}, SOC$_0$={initial_soc:.1f}",
            )
    max_current = float(
        max(point_df["legacy_discharge_current_a"].max(), point_df["accelerated_discharge_current_a"].max())
    )
    ax.plot([0.0, max_current], [0.0, max_current], color="#555555", linestyle="--", linewidth=0.9)
    ax.set_xlabel("Legacy discharge SOP (A)")
    ax.set_ylabel("Accelerated discharge SOP (A)")
    ax.set_title("Discharge SOP parity")
    handles, labels = ax.get_legend_handles_labels()
    unique: dict[str, object] = {}
    for handle, item in zip(handles, labels):
        if item not in unique:
            unique[item] = handle
    ax.legend(unique.values(), unique.keys(), loc="upper left", ncol=2, fontsize=5.8)
    light_spines(ax)
    add_panel_label(ax, label)


def plot_case_error(ax: plt.Axes, case_df: pd.DataFrame, label: str) -> None:
    prepared = prepare_case_labels(case_df)
    x = np.arange(len(prepared))
    colors = [CYCLE_COLORS.get(cycle, "#4d4d4d") for cycle in prepared["cycle"]]
    hatches = ["//" if np.isclose(soc, 0.2) else "" for soc in prepared["initial_soc"]]
    bars = ax.bar(x, prepared["discharge_abs_error_mae_a"], color=colors, width=0.62, edgecolor="#334", linewidth=0.5)
    for bar, hatch in zip(bars, hatches):
        bar.set_hatch(hatch)
    ax.set_xticks(x, prepared["case_label"])
    ax.set_ylabel("Discharge MAE (A)")
    ax.set_title("Residual discharge mismatch")
    ax.text(
        0.98,
        0.96,
        f"Overall mean = {prepared['discharge_abs_error_mae_a'].mean():.1f} A",
        transform=ax.transAxes,
        ha="right",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.25"},
    )
    light_spines(ax)
    add_panel_label(ax, label)


def plot_iteration_summary(ax: plt.Axes, case_df: pd.DataFrame, label: str) -> None:
    prepared = prepare_case_labels(case_df)
    x = np.arange(len(prepared))
    width = 0.34
    ax.bar(
        x - width / 2,
        prepared["accelerated_discharge_iterations_mean"],
        width=width,
        color="#1f4e79",
        edgecolor="#334",
        linewidth=0.5,
        label="Discharge",
    )
    ax.bar(
        x + width / 2,
        prepared["accelerated_charge_iterations_mean"],
        width=width,
        color="#b03a2e",
        edgecolor="#334",
        linewidth=0.5,
        label="Charge",
    )
    ax.axhline(prepared["accelerated_discharge_iterations_mean"].mean(), color="#555555", linestyle="--", linewidth=0.9)
    ax.set_xticks(x, prepared["case_label"])
    ax.set_ylabel("Mean iterations (-)")
    ax.set_title("Accelerated solver iterations")
    ax.legend(loc="upper right", ncol=1)
    light_spines(ax)
    add_panel_label(ax, label)


def generate_solver_benchmark_figure() -> list[Path]:
    case_df = pd.read_csv(BENCH_CASE_FILE)
    point_df = pd.read_csv(BENCH_POINT_FILE)

    fig, axes = plt.subplots(2, 2, figsize=(7.05, 4.35), constrained_layout=True)
    axes = axes.ravel()

    plot_speedup(axes[0], case_df, "(a)")
    plot_parity(axes[1], point_df, "(b)")
    plot_case_error(axes[2], case_df, "(c)")
    plot_iteration_summary(axes[3], case_df, "(d)")

    return save_figure(fig, "fig_ieee_solver_benchmark")


def main() -> None:
    apply_ieee_style()
    ensure_output_dir()

    outputs: list[Path] = []
    outputs.extend(generate_dcr_validation_figure())
    outputs.extend(generate_dcr_error_band_single_figure())
    outputs.extend(generate_sop_validation_figure())

    manifest = OUTPUT_DIR / "figure_manifest.txt"
    manifest.write_text("\n".join(str(path) for path in outputs) + "\n", encoding="utf-8")

    print("Generated IEEE-style paper figures:")
    for path in outputs:
        print(path)
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()
