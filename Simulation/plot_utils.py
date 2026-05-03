from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def plot_voltage_current_curves(
    csv_path: str | Path,
    output_path: str | Path | None = None,
    title: str | None = None,
    current_col: str = "I_true_a",
    voltage_col: str = "U_true_v",
    time_col: str = "time_s",
) -> plt.Figure:
    df = pd.read_csv(csv_path)
    required = {time_col, current_col, voltage_col}
    missing = required.difference(df.columns)
    if missing:
        raise KeyError(f"Missing required columns: {sorted(missing)}")

    fig, ax_voltage = plt.subplots(figsize=(12, 5))
    ax_current = ax_voltage.twinx()

    ax_voltage.plot(df[time_col], df[voltage_col], color="#1f77b4", linewidth=1.3, label="Voltage")
    ax_current.plot(df[time_col], df[current_col], color="#d62728", linewidth=1.0, alpha=0.85, label="Current")

    ax_voltage.set_xlabel("Time [s]")
    ax_voltage.set_ylabel("Voltage [V]", color="#1f77b4")
    ax_current.set_ylabel("Current [A]", color="#d62728")
    ax_voltage.tick_params(axis="y", colors="#1f77b4")
    ax_current.tick_params(axis="y", colors="#d62728")
    ax_voltage.grid(True, alpha=0.25)

    if title is None:
        title = Path(csv_path).stem
    ax_voltage.set_title(title)

    lines_1, labels_1 = ax_voltage.get_legend_handles_labels()
    lines_2, labels_2 = ax_current.get_legend_handles_labels()
    ax_voltage.legend(lines_1 + lines_2, labels_1 + labels_2, loc="upper right")

    fig.tight_layout()
    if output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=200, bbox_inches="tight")
    return fig


def plot_sop_calibration_curve(
    csv_path: str | Path,
    output_path: str | Path | None = None,
    title: str | None = None,
    soc_col: str = "soc",
    discharge_power_col: str = "sop_ref_discharge_w",
    charge_power_abs_col: str = "sop_ref_charge_abs_w",
) -> plt.Figure:
    df = pd.read_csv(csv_path)
    required = {soc_col, discharge_power_col, charge_power_abs_col}
    missing = required.difference(df.columns)
    if missing:
        raise KeyError(f"Missing required columns: {sorted(missing)}")

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(df[soc_col], df[discharge_power_col], marker="o", linewidth=1.6, color="#1f77b4", label="Discharge SOP")
    ax.plot(df[soc_col], df[charge_power_abs_col], marker="s", linewidth=1.6, color="#d62728", label="Charge SOP")
    ax.set_xlabel("SOC")
    ax.set_ylabel("SOP [W]")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    if title is None:
        title = "SOP Calibration Curve"
    ax.set_title(title)
    fig.tight_layout()
    if output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=200, bbox_inches="tight")
    return fig
