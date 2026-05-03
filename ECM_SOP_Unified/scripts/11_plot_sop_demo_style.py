from __future__ import annotations

import os
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd

from _common import ensure_output_dirs, load_config
from src.utils.io_utils import read_table, resolve_path


def apply_sop_demo_style() -> None:
    try:
        import scienceplots  # type: ignore  # noqa: F401

        plt.style.use(["science", "ieee"])
    except Exception:
        pass

    preferred_fonts = ["Times New Roman", "Liberation Serif", "DejaVu Serif"]
    available_fonts = {f.name for f in font_manager.fontManager.ttflist}
    selected_font = next((font for font in preferred_fonts if font in available_fonts), "serif")

    plt.rc("font", family=selected_font)
    plt.rcParams["mathtext.default"] = "regular"
    plt.rcParams.update(
        {
            "font.size": 6,
            "axes.labelsize": 7,
            "legend.fontsize": 5.5,
            "xtick.labelsize": 6,
            "ytick.labelsize": 6,
            "lines.linewidth": 1.0,
            "axes.grid": False,
            "savefig.dpi": 320,
        }
    )


def save_figure(fig: plt.Figure, figures_dir: Path, stem: str) -> list[Path]:
    outputs: list[Path] = []
    for suffix in (".png", ".pdf"):
        path = resolve_path(figures_dir / f"{stem}{suffix}")
        fig.savefig(path, bbox_inches="tight")
        outputs.append(path)
    plt.close(fig)
    return outputs


def sample_df(df: pd.DataFrame, max_points: int = 2500) -> pd.DataFrame:
    if len(df) <= max_points:
        return df.copy()
    stride = max(1, len(df) // max_points)
    return df.iloc[::stride].copy()


def plot_validation_figure(state_df: pd.DataFrame, sop_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    merged = pd.DataFrame(
        {
            "time_s": state_df["time_s"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "current_a": state_df["current_a"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "voltage_v": state_df["measured_voltage_v"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "temperature_c": state_df["temperature_k"].iloc[: min(len(state_df), len(sop_df))].to_numpy() - 273.15,
            "discharge_current_a": sop_df["discharge_current_a"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "charge_current_a": sop_df["charge_current_a"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "discharge_power_w": sop_df["discharge_power_w"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "charge_power_w": sop_df["charge_power_w"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "discharge_iterations": sop_df["discharge_iterations"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
            "charge_iterations": sop_df["charge_iterations"].iloc[: min(len(state_df), len(sop_df))].to_numpy(),
        }
    )
    plot_df = sample_df(merged, max_points=2400)

    fig, axes = plt.subplots(3, 2, figsize=(3.6, 5.0), tight_layout=True)

    axes[0, 0].plot(plot_df["time_s"], plot_df["current_a"], color="blue", ls="-")
    axes[0, 0].set_xlabel("Time (s)")
    axes[0, 0].set_ylabel("Current (A)")

    axes[0, 1].plot(plot_df["time_s"], plot_df["voltage_v"], color="black", ls="-")
    axes[0, 1].set_xlabel("Time (s)")
    axes[0, 1].set_ylabel("Voltage (V)")

    axes[1, 0].plot(plot_df["time_s"], plot_df["temperature_c"], color="purple", ls="-")
    axes[1, 0].set_xlabel("Time (s)")
    axes[1, 0].set_ylabel("Temperature (°C)")

    axes[1, 1].plot(plot_df["time_s"], plot_df["discharge_current_a"], color="red", label="Discharge SOP", ls="-")
    axes[1, 1].plot(plot_df["time_s"], plot_df["charge_current_a"], color="black", label="Charge SOP", ls="--")
    axes[1, 1].set_xlabel("Time (s)")
    axes[1, 1].set_ylabel("SOP current (A)")
    axes[1, 1].legend()

    axes[2, 0].plot(plot_df["time_s"], plot_df["discharge_power_w"], color="red", label="Discharge power", ls="-")
    axes[2, 0].plot(plot_df["time_s"], np.abs(plot_df["charge_power_w"]), color="black", label="Charge power", ls="--")
    axes[2, 0].set_xlabel("Time (s)")
    axes[2, 0].set_ylabel("Power (W)")
    axes[2, 0].legend()

    axes[2, 1].plot(plot_df["time_s"], plot_df["discharge_iterations"], color="red", label="Discharge iter", ls="-")
    axes[2, 1].plot(plot_df["time_s"], plot_df["charge_iterations"], color="black", label="Charge iter", ls="--")
    axes[2, 1].set_xlabel("Time (s)")
    axes[2, 1].set_ylabel("Iterations (-)")
    axes[2, 1].legend()

    return save_figure(fig, figures_dir, "fig_sop_demo_style_validation")


def choose_case(case_df: pd.DataFrame, cycle: str, temp_tag: str, initial_soc: float, horizon_s: float) -> pd.Series:
    mask = (
        (case_df["cycle"] == cycle)
        & (case_df["temp_tag"] == temp_tag)
        & (np.isclose(case_df["initial_soc"], initial_soc))
        & (np.isclose(case_df["horizon_s"], horizon_s))
    )
    selected = case_df.loc[mask]
    if selected.empty:
        raise ValueError(
            f"No case found for cycle={cycle}, temp_tag={temp_tag}, initial_soc={initial_soc}, horizon_s={horizon_s}"
        )
    return selected.iloc[0]


def plot_benchmark_figure(case_df: pd.DataFrame, point_df: pd.DataFrame, figures_dir: Path) -> list[Path]:
    cycle = os.getenv("SOP_DEMO_CASE_CYCLE", "UDDS").strip() or "UDDS"
    temp_tag = os.getenv("SOP_DEMO_CASE_TEMP", "nominal").strip() or "nominal"
    initial_soc = float(os.getenv("SOP_DEMO_CASE_SOC", "0.8"))
    horizon_s = float(os.getenv("SOP_DEMO_CASE_HORIZON", "10"))
    choose_case(case_df, cycle=cycle, temp_tag=temp_tag, initial_soc=initial_soc, horizon_s=horizon_s)

    case_points = point_df.loc[
        (point_df["cycle"] == cycle)
        & (point_df["temp_tag"] == temp_tag)
        & (np.isclose(point_df["initial_soc"], initial_soc))
        & (np.isclose(point_df["horizon_s"], horizon_s))
    ].copy()
    case_points = case_points.sort_values("time_s").reset_index(drop=True)

    fig, axes = plt.subplots(3, 2, figsize=(3.6, 5.0), tight_layout=True)

    axes[0, 0].plot(case_points["time_s"], case_points["state_soc"], color="blue", ls="-")
    axes[0, 0].set_xlabel("Time (s)")
    axes[0, 0].set_ylabel("SOC (-)")

    axes[0, 1].plot(case_points["time_s"], case_points["temperature_k"] - 273.15, color="purple", ls="-")
    axes[0, 1].set_xlabel("Time (s)")
    axes[0, 1].set_ylabel("Temperature (°C)")

    axes[1, 0].plot(case_points["time_s"], case_points["accelerated_discharge_current_a"], color="red", label="Accelerated", ls="-")
    axes[1, 0].plot(case_points["time_s"], case_points["legacy_discharge_current_a"], color="black", label="Legacy", ls="--")
    axes[1, 0].set_xlabel("Time (s)")
    axes[1, 0].set_ylabel("Discharge SOP (A)")
    axes[1, 0].legend()

    axes[1, 1].plot(case_points["time_s"], case_points["accelerated_charge_current_a"], color="red", label="Accelerated", ls="-")
    axes[1, 1].plot(case_points["time_s"], case_points["legacy_charge_current_a"], color="black", label="Legacy", ls="--")
    axes[1, 1].set_xlabel("Time (s)")
    axes[1, 1].set_ylabel("Charge SOP (A)")
    axes[1, 1].legend()

    axes[2, 0].plot(case_points["time_s"], case_points["discharge_abs_error_a"], color="blue", label="Discharge error", ls="-")
    axes[2, 0].set_xlabel("Time (s)")
    axes[2, 0].set_ylabel("Error (A)")
    axes[2, 0].legend()

    axes[2, 1].plot(case_points["time_s"], case_points["legacy_runtime_ms"], color="black", label="Legacy time", ls="--")
    axes[2, 1].plot(case_points["time_s"], case_points["accelerated_runtime_ms"], color="red", label="Accelerated time", ls="-")
    axes[2, 1].set_xlabel("Time (s)")
    axes[2, 1].set_ylabel("Time (ms)")
    axes[2, 1].legend()

    stem = f"fig_sop_demo_style_benchmark_{cycle.lower()}_{temp_tag}_soc{initial_soc:.1f}_h{int(horizon_s)}"
    stem = stem.replace(".", "p")
    return save_figure(fig, figures_dir, stem)


def write_manifest(paths: list[Path], figures_dir: Path) -> Path:
    manifest_path = resolve_path(figures_dir / "figure_manifest_sop_demo_style.txt")
    manifest_path.write_text("\n".join(str(path) for path in paths) + "\n", encoding="utf-8")
    return manifest_path


def main() -> None:
    apply_sop_demo_style()
    experiment_tag = os.getenv("EXP_PLOT_TAG", "pilot_core").strip() or "pilot_core"

    config = load_config()
    ensure_output_dirs(config)
    results_dir = Path(config["paths"]["results_dir"])
    figures_dir = Path(config["paths"]["results_dir"]) / "figures"

    state_df = read_table(results_dir / "tables" / "state_estimation.csv")
    sop_df = read_table(results_dir / "tables" / "sop_validation_sequence.csv")
    case_df = read_table(results_dir / "experiments" / f"sop_experiment_cases_{experiment_tag}.csv")
    point_df = read_table(results_dir / "experiments" / f"sop_experiment_points_{experiment_tag}.csv")

    outputs: list[Path] = []
    outputs.extend(plot_validation_figure(state_df, sop_df, figures_dir))
    outputs.extend(plot_benchmark_figure(case_df, point_df, figures_dir))
    manifest = write_manifest(outputs, figures_dir)

    print("Generated SOP-demo-style figures:")
    for path in outputs:
        print(path)
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()
