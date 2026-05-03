from __future__ import annotations

from pathlib import Path

import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def _fmt(value) -> str:
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "--"
    if isinstance(value, (float, np.floating)):
        return f"{value:.2f}"
    return str(value)


def _latex_text(value) -> str:
    text = _fmt(value)
    return (
        text.replace("\\", "\\textbackslash{}")
        .replace("%", "\\%")
        .replace("&", "\\&")
        .replace("_", "\\_")
    )


def _write_latex_table(path: Path, df: pd.DataFrame, caption: str, label: str) -> None:
    cols = list(df.columns)
    align = "l" * min(3, len(cols)) + "c" * max(0, len(cols) - 3)
    lines = [
        "\\begin{table*}[t]" if len(cols) > 6 else "\\begin{table}[t]",
        "\\centering",
        f"\\caption{{{caption}}}",
        f"\\label{{{label}}}",
        "\\scriptsize",
        f"\\begin{{tabular}}{{{align}}}",
        "\\hline",
        " & ".join(_latex_text(col) for col in cols) + "\\\\",
        "\\hline",
    ]
    for _, row in df.iterrows():
        lines.append(" & ".join(_latex_text(row[col]) for col in cols) + "\\\\")
    lines.extend(["\\hline", "\\end{tabular}", "\\end{table*}" if len(cols) > 6 else "\\end{table}"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_tables(table1: pd.DataFrame, table2: pd.DataFrame, table_dir: str | Path) -> None:
    out = Path(table_dir)
    out.mkdir(parents=True, exist_ok=True)
    table1.to_csv(out / "table1_minimal_baseline.csv", index=False)
    table2.to_csv(out / "table2_light_ablation.csv", index=False)
    _write_latex_table(
        out / "table1_minimal_baseline.tex",
        table1,
        "Proposed method versus plain FF-RLS under minimal validation cases.",
        "tab:minimal_baseline",
    )
    _write_latex_table(
        out / "table2_light_ablation.tex",
        table2,
        "Light ablation study under low-excitation dual-noise validation.",
        "tab:light_ablation",
    )


def _sample(df: pd.DataFrame, n: int = 1600) -> pd.DataFrame:
    if len(df) <= n:
        return df.copy()
    idx = np.linspace(0, len(df) - 1, n).round().astype(int)
    return df.iloc[idx].copy()


def _force_text_size(fig: plt.Figure, ax: plt.Axes, size_pt: float) -> None:
    ax.title.set_size(size_pt)
    ax.xaxis.label.set_size(size_pt)
    ax.yaxis.label.set_size(size_pt)
    ax.tick_params(axis="both", labelsize=size_pt)
    legend = ax.get_legend()
    if legend is not None:
        for text in legend.get_texts():
            text.set_fontsize(size_pt)
    for text in fig.findobj(match=plt.Text):
        text.set_fontsize(size_pt)


def _save(fig: plt.Figure, out: Path, stem: str) -> None:
    fig.savefig(out / f"{stem}.pdf", bbox_inches="tight", pad_inches=0.02)
    fig.savefig(out / f"{stem}.png", bbox_inches="tight", pad_inches=0.02, dpi=400)
    plt.close(fig)


def _draw_pipeline(out: Path, label_size_pt: float) -> None:
    fig, ax = plt.subplots(figsize=(7.15, 2.35), constrained_layout=True)
    ax.set_axis_off()
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    base_fs = label_size_pt - 0.8

    def box(x, y, w, h, text, face="#ffffff", edge="#4f5b66", lw=0.75, fs=None):
        patch = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.010,rounding_size=0.012",
            linewidth=lw,
            edgecolor=edge,
            facecolor=face,
        )
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs or base_fs)
        return patch

    def arrow(x0, y0, x1, y1, color="#4f5b66", lw=0.75, style="-|>"):
        ax.annotate(
            "",
            xy=(x1, y1),
            xytext=(x0, y0),
            arrowprops={"arrowstyle": style, "lw": lw, "color": color, "shrinkA": 0, "shrinkB": 0},
        )

    box(0.04, 0.62, 0.15, 0.15, "Measured\n$\\tilde V_k,\\tilde I_k$", face="#f7f8fa")
    box(0.04, 0.24, 0.15, 0.16, "Calibration\nOCV, pulse-DCR", face="#f7f8fa")

    box(0.25, 0.58, 0.17, 0.20, "FF-RLS ARX\n$\\hat w_k, P_k$\n$\\hat R_o^{raw}=-\\hat b_0$", face="#eaf2f8")
    box(0.25, 0.25, 0.17, 0.14, "Target prior\nDCR$\\to R_o$ bounds", face="#f7f8fa")

    group = patches.FancyBboxPatch(
        (0.46, 0.28),
        0.18,
        0.52,
        boxstyle="round,pad=0.012,rounding_size=0.012",
        linewidth=0.75,
        edgecolor="#6b7480",
        facecolor="#ffffff",
        linestyle="--",
    )
    ax.add_patch(group)
    ax.text(0.55, 0.765, "Propagation terms", ha="center", va="center", fontsize=base_fs)
    box(0.48, 0.62, 0.14, 0.09, "$\\hat\\Delta_{\\mathrm{ocv}}$\nFWL OCV bias", face="#fff4e8", lw=0.6, fs=base_fs - 0.2)
    box(0.48, 0.48, 0.14, 0.09, "$\\hat\\Delta_{\\mathrm{eiv}}$\nEIV bias / $g_k$", face="#f0f6ff", lw=0.6, fs=base_fs - 0.2)
    box(0.48, 0.34, 0.14, 0.09, "$\\sigma_R$\nPE/covariance", face="#eef7ef", lw=0.6, fs=base_fs - 0.2)

    box(
        0.69,
        0.58,
        0.17,
        0.19,
        "$R_o$ synthesis\n$\\hat R_o^{cor}=\\hat R_o^{raw}$\n$+\\hat\\Delta_{\\mathrm{ocv}}+\\hat\\Delta_{\\mathrm{eiv}}$\n$\\pm1.96\\sigma_R$",
        face="#f4f1fb",
        fs=base_fs - 0.2,
    )
    box(0.69, 0.27, 0.17, 0.16, "Validity gate\nPE + EIV +\nDCR bounds", face="#eef7ef")
    box(0.90, 0.43, 0.09, 0.21, "Accepted\n$\\bar R_o$\n95% CI\nor freeze", face="#edf1f7", fs=base_fs - 0.2)

    arrow(0.19, 0.695, 0.25, 0.68)
    arrow(0.42, 0.68, 0.46, 0.54)
    arrow(0.19, 0.32, 0.25, 0.32)
    arrow(0.42, 0.32, 0.69, 0.35, color="#67845f", lw=0.65)
    arrow(0.64, 0.54, 0.69, 0.665)
    arrow(0.775, 0.58, 0.775, 0.43)
    arrow(0.86, 0.35, 0.90, 0.49)

    _save(fig, out, "fig0_ro_estimation_pipeline")


def _ro_mae_mohm(df: pd.DataFrame) -> float:
    mask = df["soc"].between(0.05, 0.95, inclusive="both") & df["valid_mask"].fillna(False).astype(bool)
    if not mask.any():
        mask = df["valid_mask"].fillna(False).astype(bool)
    err = df.loc[mask, "estimated_Ro_ohm"] - df.loc[mask, "true_Ro_ohm"]
    return 1000.0 * float(np.nanmean(np.abs(err)))


def _ro_coverage_pct(df: pd.DataFrame) -> float:
    mask = df["soc"].between(0.05, 0.95, inclusive="both") & df["valid_mask"].fillna(False).astype(bool)
    if not mask.any() or "coverage_mask" not in df:
        return float("nan")
    coverage = df.loc[mask, "coverage_mask"].fillna(False).astype(bool)
    return 100.0 * float(coverage.mean())


def _display_window(df: pd.DataFrame, n: int = 1200) -> pd.DataFrame:
    window = df[df["soc"].between(0.12, 0.92, inclusive="both") & df["valid_mask"].fillna(False).astype(bool)]
    if window.empty:
        window = df[df["soc"].between(0.05, 0.95, inclusive="both") & df["valid_mask"].fillna(False).astype(bool)]
    if window.empty:
        window = df[df["valid_mask"].fillna(False).astype(bool)]
    return _sample(window, n=n)


def _evaluation_window(df: pd.DataFrame, n: int = 1600) -> pd.DataFrame:
    window = df[df["soc"].between(0.05, 0.95, inclusive="both") & df["valid_mask"].fillna(False).astype(bool)]
    if window.empty:
        window = df[df["valid_mask"].fillna(False).astype(bool)]
    return _sample(window, n=n)


def export_figures(results: dict[tuple[str, str, str], pd.DataFrame], figure_dir: str | Path) -> None:
    out = Path(figure_dir)
    out.mkdir(parents=True, exist_ok=True)
    label_size_pt = 7.0
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": label_size_pt,
            "axes.labelsize": label_size_pt,
            "axes.titlesize": label_size_pt,
            "xtick.labelsize": label_size_pt,
            "ytick.labelsize": label_size_pt,
            "legend.fontsize": label_size_pt,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )

    _draw_pipeline(out, label_size_pt)

    def profile_window(df: pd.DataFrame, n: int = 1300) -> pd.DataFrame:
        mask = df["soc"].between(0.05, 0.95, inclusive="both")
        return _sample(df.loc[mask].copy(), n=n)

    def metric_text(plain_df: pd.DataFrame, prop_df: pd.DataFrame) -> str:
        plain_err = 1000.0 * (plain_df["estimated_Ro_ohm"] - plain_df["true_Ro_ohm"])
        prop_err = 1000.0 * (prop_df["estimated_Ro_ohm"] - prop_df["true_Ro_ohm"])
        stable = 100.0 * float(prop_df["stable_mask"].fillna(False).astype(bool).mean())
        coverage = _ro_coverage_pct(prop_df)
        return (
            f"MAE plain/prop = {np.nanmean(np.abs(plain_err)):.2f}/{np.nanmean(np.abs(prop_err)):.2f} m$\\Omega$\n"
            f"Stable = {stable:.1f}%, cov. = {_fmt(coverage)}%"
        )

    fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.15), sharex=False, constrained_layout=True)
    profile_specs = [
        ("UDDS", "dual_noise", "(a)"),
        ("Low-excitation", "dual_noise", "(b)"),
    ]
    for ax, (profile_name, case_name, panel) in zip(axes, profile_specs):
        plain = profile_window(results[(profile_name, case_name, "plain_ffrls")])
        prop = profile_window(results[(profile_name, case_name, "full_proposed")])
        x_plain = 100.0 * plain["soc"].to_numpy(dtype=float)
        x_prop = 100.0 * prop["soc"].to_numpy(dtype=float)
        ax.fill_between(
            x_prop,
            1000.0 * prop["Ro_CI_lower_ohm"].to_numpy(dtype=float),
            1000.0 * prop["Ro_CI_upper_ohm"].to_numpy(dtype=float),
            color="#8fb9dd",
            alpha=0.28,
            linewidth=0.0,
            label="Prop. 95% CI",
        )
        ax.plot(x_prop, 1000.0 * prop["true_Ro_ohm"].to_numpy(dtype=float), color="#4d4d4d", linestyle="--", label="Ref.")
        ax.plot(x_plain, 1000.0 * plain["estimated_Ro_ohm"].to_numpy(dtype=float), color="#b03a2e", linewidth=0.75, label="Plain")
        ax.plot(x_prop, 1000.0 * prop["estimated_Ro_ohm"].to_numpy(dtype=float), color="#1f4e79", linewidth=1.0, label="Prop.")
        ax.set_ylabel(r"$R_o$ (m$\Omega$)")
        ax.invert_xaxis()
        ax.grid(True, color="#D5D9E0", linewidth=0.45)
        ax.text(-0.075, 1.02, panel, transform=ax.transAxes, ha="left", va="bottom", fontsize=label_size_pt, clip_on=False)
        ax.text(
            0.03,
            0.07,
            metric_text(plain, prop),
            transform=ax.transAxes,
            ha="left",
            va="bottom",
            fontsize=label_size_pt - 1.0,
            bbox={"facecolor": "white", "edgecolor": "#D0D4DA", "boxstyle": "round,pad=0.20"},
        )
        _force_text_size(fig, ax, label_size_pt)
    axes[-1].set_xlabel("SOC (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].legend(handles, labels, loc="upper right", ncol=2, fontsize=label_size_pt - 0.7)
    _save(fig, out, "fig1_ro_estimation_dynamic_profile")

    comp = _display_window(results[("UDDS", "dual_noise", "full_proposed")], n=1400)
    comp_time_min = (comp["time_s"] - float(comp["time_s"].iloc[0])) / 60.0
    fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.0), constrained_layout=True)
    delta_ocv_uohm = 1.0e6 * comp["delta_ocv_ohm"].to_numpy(dtype=float)
    delta_eiv_uohm = 1.0e6 * comp["delta_eiv_ohm"].to_numpy(dtype=float)
    delta_total_uohm = 1.0e6 * comp["delta_total_ohm"].to_numpy(dtype=float)
    ci_half_uohm = 0.5e6 * (
        comp["Ro_CI_upper_ohm"].to_numpy(dtype=float) - comp["Ro_CI_lower_ohm"].to_numpy(dtype=float)
    )

    axes[0].axhline(0.0, color="#4d4d4d", linestyle="--", linewidth=0.75)
    axes[0].plot(comp_time_min, delta_ocv_uohm, color="#8a4f1d", linewidth=0.85, label=r"$\Delta_{\mathrm{ocv}}$")
    axes[0].plot(comp_time_min, delta_total_uohm, color="#1f4e79", linewidth=1.0, label=r"$\Delta_{\mathrm{total}}$")
    axes[0].set_ylabel(r"Correction ($\mu\Omega$)")
    axes[0].legend(loc="upper right", fontsize=label_size_pt - 0.8)
    axes[0].grid(True, color="#D5D9E0", linewidth=0.45)
    axes[0].text(-0.075, 1.02, "(a)", transform=axes[0].transAxes, ha="left", va="bottom", fontsize=label_size_pt, clip_on=False)

    summary_labels = [r"$|\Delta_{\mathrm{ocv}}|$", r"$|\Delta_{\mathrm{eiv}}|$", r"CI half-width"]
    medians = [
        float(np.nanmedian(np.abs(delta_ocv_uohm))),
        float(np.nanmedian(np.abs(delta_eiv_uohm))),
        float(np.nanmedian(np.abs(ci_half_uohm))),
    ]
    p95 = [
        float(np.nanpercentile(np.abs(delta_ocv_uohm), 95.0)),
        float(np.nanpercentile(np.abs(delta_eiv_uohm), 95.0)),
        float(np.nanpercentile(np.abs(ci_half_uohm), 95.0)),
    ]
    x = np.arange(len(summary_labels))
    width = 0.34
    axes[1].bar(x - width / 2, medians, width=width, color="#6c8ebf", edgecolor="#334", linewidth=0.45, label="Median")
    axes[1].bar(x + width / 2, p95, width=width, color="#e1a95f", edgecolor="#334", linewidth=0.45, label="P95")
    axes[1].set_yscale("log")
    axes[1].set_xticks(x, summary_labels)
    axes[1].set_ylabel(r"Magnitude ($\mu\Omega$)")
    axes[1].grid(True, axis="y", color="#D5D9E0", linewidth=0.45)
    axes[1].legend(loc="upper left", fontsize=label_size_pt - 0.8)
    axes[1].text(-0.075, 1.02, "(b)", transform=axes[1].transAxes, ha="left", va="bottom", fontsize=label_size_pt, clip_on=False)
    axes[0].set_xlabel("Time (min)")
    for ax in axes:
        _force_text_size(fig, ax, label_size_pt)
    _save(fig, out, "fig2_error_component_evolution")

def export_noise_sweep_figure(
    reference_results: dict[str, pd.DataFrame],
    sweep_results: dict[tuple[str, str, int], pd.DataFrame],
    level_titles: list[tuple[str, str]],
    figure_dir: str | Path,
) -> None:
    out = Path(figure_dir)
    out.mkdir(parents=True, exist_ok=True)
    label_size_pt = 8.0
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": label_size_pt,
            "axes.labelsize": label_size_pt,
            "axes.titlesize": label_size_pt,
            "xtick.labelsize": label_size_pt,
            "ytick.labelsize": label_size_pt,
            "legend.fontsize": label_size_pt,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )

    fig, axes = plt.subplots(2, 2, figsize=(7.1, 2.65), sharex=True, sharey=True, constrained_layout=True)
    panel_labels = ["(a)", "(b)", "(c)", "(d)"]
    for ax, panel_label, (level_name, title) in zip(axes.ravel(), panel_labels, level_titles):
        mode = "full_proposed"
        base = reference_results[mode]
        mask = base["soc"].between(0.12, 0.92, inclusive="both") & base["valid_mask"].fillna(False).astype(bool)
        idx = np.flatnonzero(mask.to_numpy())
        if len(idx) > 1000:
            idx = idx[np.linspace(0, len(idx) - 1, 1000).round().astype(int)]
        x_soc = base["soc"].to_numpy(dtype=float)[idx] * 100.0
        ref_err = (
            base["estimated_Ro_ohm"].to_numpy(dtype=float)[idx]
            - base["true_Ro_ohm"].to_numpy(dtype=float)[idx]
        ) * 1000.0

        samples = []
        seeds = sorted(key[2] for key in sweep_results if key[0] == level_name and key[1] == mode)
        for seed in seeds:
            result = sweep_results[(level_name, mode, seed)]
            err = (
                result["estimated_Ro_ohm"].to_numpy(dtype=float)[idx]
                - result["true_Ro_ohm"].to_numpy(dtype=float)[idx]
            ) * 1000.0
            samples.append(err - ref_err)
        arr = np.vstack(samples)
        for sample in arr:
            ax.plot(x_soc, sample, color="#7aa6c8", alpha=0.20, linewidth=0.45)
        q10 = np.nanpercentile(arr, 10.0, axis=0)
        q90 = np.nanpercentile(arr, 90.0, axis=0)
        median = np.nanmedian(arr, axis=0)
        ax.fill_between(x_soc, q10, q90, color="#8fb9dd", alpha=0.34, label="P10-P90 band")
        ax.plot(x_soc, median, color="#1f4e79", linewidth=1.0, label="Median")
        width_text = f"P90-P10={np.nanmean(q90 - q10):.3f} m$\\Omega$"

        ax.axhline(0.0, color="#4d4d4d", linestyle="--", linewidth=0.85, label="Ref.")
        ax.text(-0.075, 1.02, panel_label, transform=ax.transAxes, ha="left", va="bottom", fontsize=label_size_pt, clip_on=False)
        ax.set_xlim(92.0, 12.0)
        ax.set_ylim(-0.17, 0.04)
        ax.grid(True, color="#D5D9E0", linewidth=0.45)
        ax.text(0.03, 0.08, width_text, transform=ax.transAxes, fontsize=label_size_pt - 1.4)
        _force_text_size(fig, ax, label_size_pt)
    axes[0, 0].legend(loc="lower right", fontsize=label_size_pt - 1.4)
    for ax in axes[:, 0]:
        ax.set_ylabel(r"$R_o$ err. (m$\Omega$)")
    for ax in axes[-1, :]:
        ax.set_xlabel("SOC (%)")
    _save(fig, out, "fig2_noise_error_bands")
