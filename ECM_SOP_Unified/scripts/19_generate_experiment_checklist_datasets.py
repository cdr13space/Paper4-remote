from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts._common import ensure_output_dirs, load_config
from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM
from src.preprocessing.data_loader import load_dynamic_profile
from src.utils.io_utils import ensure_directory, write_table


@dataclass
class DatasetSpec:
    code: str
    description: str
    profile_type: str
    initial_soc: float
    target_soc_min: float | None = None
    target_soc_max: float | None = None
    current_a: float | None = None
    amplitude_a: float | None = None
    period_s: float | None = None
    duration_s: float | None = None
    source_profile: str | None = None


def _repeat_to_target_soc(
    profile_df: pd.DataFrame,
    capacity_ah: float,
    initial_soc: float,
    target_soc_min: float,
) -> pd.DataFrame:
    dt = np.diff(profile_df["time_s"].to_numpy(dtype=float), prepend=0.0)
    if len(dt) > 1:
        dt[0] = dt[1]
    dt[dt <= 0.0] = 1.0
    per_cycle_soc_drop = float(np.sum(profile_df["current_a"].to_numpy(dtype=float) * dt) / (capacity_ah * 3600.0))
    if per_cycle_soc_drop <= 0.0:
        raise ValueError("Profile must have positive net discharge to reach target SOC.")

    repeats = max(1, int(math.ceil((initial_soc - target_soc_min) / per_cycle_soc_drop)))
    frames: list[pd.DataFrame] = []
    offset = 0.0
    for _ in range(repeats):
        block = profile_df.copy()
        block["time_s"] = block["time_s"] + offset
        frames.append(block)
        offset = float(block["time_s"].iloc[-1]) + 1.0
    return pd.concat(frames, ignore_index=True)


def _build_baseline_profile() -> pd.DataFrame:
    segments: list[tuple[float, float]] = [
        (300.0, 0.0),
        (600.0, 2.5),
        (300.0, 0.0),
        (300.0, -1.25),
        (300.0, 0.0),
        (600.0, 1.0),
        (300.0, 0.0),
    ]
    rows: list[dict[str, float]] = []
    t = 0.0
    for duration_s, current_a in segments:
        steps = int(duration_s)
        for _ in range(steps):
            rows.append({"time_s": t, "current_a": current_a})
            t += 1.0
    return pd.DataFrame(rows)


def _build_small_wave_profile(duration_s: float, amplitude_a: float, period_s: float) -> pd.DataFrame:
    time_s = np.arange(0.0, duration_s, 1.0, dtype=float)
    current_a = amplitude_a * np.sin(2.0 * np.pi * time_s / period_s)
    return pd.DataFrame({"time_s": time_s, "current_a": current_a})


def _build_pulse_profile(duration_s: float, amplitude_a: float, period_s: float) -> pd.DataFrame:
    time_s = np.arange(0.0, duration_s, 1.0, dtype=float)
    half_period = max(1, int(round(period_s / 2.0)))
    current_a = np.where(((time_s.astype(int) // half_period) % 2) == 0, amplitude_a, -amplitude_a)
    return pd.DataFrame({"time_s": time_s, "current_a": current_a})


def _build_constant_current_profile(initial_soc: float, target_soc_min: float, current_a: float, capacity_ah: float) -> pd.DataFrame:
    delta_soc = max(0.0, initial_soc - target_soc_min)
    duration_s = int(math.ceil(delta_soc * capacity_ah * 3600.0 / max(current_a, 1e-12)))
    time_s = np.arange(0.0, max(duration_s, 1), 1.0, dtype=float)
    return pd.DataFrame({"time_s": time_s, "current_a": float(current_a)})


def _scale_profile_by_reference_capacity(profile_df: pd.DataFrame, reference_capacity_ah: float, target_capacity_ah: float) -> pd.DataFrame:
    scaled_df = profile_df.copy()
    scaled_df["current_a"] = scaled_df["current_a"].to_numpy(dtype=float) / reference_capacity_ah * target_capacity_ah
    return scaled_df


def _ocv_main_and_slope(
    soc: float,
    current_a: float,
    temperature_k: float,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
) -> tuple[float, float, float, float]:
    ocv_charge_v = ocv_charge.voltage(soc, temperature_k=temperature_k)
    ocv_discharge_v = ocv_discharge.voltage(soc, temperature_k=temperature_k)
    slope_charge = ocv_charge.slope(soc, temperature_k=temperature_k)
    slope_discharge = ocv_discharge.slope(soc, temperature_k=temperature_k)
    if current_a < 0.0:
        return ocv_charge_v, slope_charge, ocv_charge_v, ocv_discharge_v
    return ocv_discharge_v, slope_discharge, ocv_charge_v, ocv_discharge_v


def _rolling_autocorr(values: np.ndarray, lag: int, window: int) -> np.ndarray:
    result = np.full(values.shape, np.nan, dtype=float)
    for idx in range(len(values)):
        start = max(0, idx - window + 1)
        segment = values[start : idx + 1]
        if len(segment) <= lag + 2:
            continue
        x = segment[lag:]
        y = segment[:-lag]
        x = x - np.mean(x)
        y = y - np.mean(y)
        denom = float(np.sqrt(np.sum(x * x) * np.sum(y * y)))
        if denom <= 1e-12:
            continue
        result[idx] = float(np.sum(x * y) / denom)
    return result


def _simulate_reference_dataset(
    profile_df: pd.DataFrame,
    dataset_code: str,
    description: str,
    parameter_lookup: ECMParameterLookupTable,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
    capacity_ah: float,
    coulombic_efficiency: float,
    initial_state: ECMState,
    temperature_k: float,
    hysteresis_delta: float,
    stop_soc_min: float | None = None,
    stop_soc_max: float | None = None,
    rolling_window: int = 120,
) -> pd.DataFrame:
    state = ECMState(soc=initial_state.soc, v1_v=initial_state.v1_v, v2_v=initial_state.v2_v)
    time_values = profile_df["time_s"].to_numpy(dtype=float)
    current_values = profile_df["current_a"].to_numpy(dtype=float)
    dt_values = np.diff(time_values, append=time_values[-1] + 1.0)
    dt_values[dt_values <= 0.0] = 1.0

    ocv_h_prev = None
    rows: list[dict[str, float | str]] = []

    for idx, (time_s, current_a, dt_s) in enumerate(zip(time_values, current_values, dt_values, strict=True)):
        if stop_soc_min is not None and state.soc <= stop_soc_min:
            break
        if stop_soc_max is not None and state.soc >= stop_soc_max:
            break

        params = parameter_lookup.parameters(
            soc=state.soc,
            capacity_ah=capacity_ah,
            coulombic_efficiency=coulombic_efficiency,
            current_a=current_a,
        )
        model = SecondOrderECM(params)

        soc_next = float(np.clip(state.soc - coulombic_efficiency * dt_s * current_a / (capacity_ah * 3600.0), 0.0, 1.0))
        ocv_main_v, s_z_v_per_soc, ocv_charge_v, ocv_discharge_v = _ocv_main_and_slope(
            soc=state.soc,
            current_a=current_a,
            temperature_k=temperature_k,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )
        ocv_main_next_v, _, _, _ = _ocv_main_and_slope(
            soc=soc_next,
            current_a=current_a,
            temperature_k=temperature_k,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )

        if ocv_h_prev is None:
            ocv_h_v = ocv_main_v
        else:
            delta_z = soc_next - state.soc
            beta_k = float(np.clip(1.0 - hysteresis_delta * abs(delta_z), 0.0, 1.0))
            ocv_h_v = beta_k * ocv_h_prev + ocv_main_next_v - beta_k * ocv_main_v

        terminal_voltage_v = model.terminal_voltage(state, current_a=current_a, ocv_v=ocv_h_v)
        next_state = model.step(state, current_a=current_a, dt_s=float(dt_s))

        rows.append(
            {
                "dataset_code": dataset_code,
                "description": description,
                "sample_index": idx,
                "time_s": float(time_s),
                "dt_s": float(dt_s),
                "temperature_k": float(temperature_k),
                "I_true_a": float(current_a),
                "U_true_v": float(terminal_voltage_v),
                "SOC": float(state.soc),
                "SOC_next": float(next_state.soc),
                "OCVh_v": float(ocv_h_v),
                "OCV_main_v": float(ocv_main_v),
                "OCV_charge_v": float(ocv_charge_v),
                "OCV_discharge_v": float(ocv_discharge_v),
                "s_z_v_per_soc": float(s_z_v_per_soc),
                "Ro_true_ohm": float(params.r0_ohm),
                "R1_true_ohm": float(params.r1_ohm),
                "R2_true_ohm": float(params.r2_ohm),
                "C1_true_f": float(params.c1_f),
                "C2_true_f": float(params.c2_f),
                "tau1_true_s": float(model.tau1_s),
                "tau2_true_s": float(model.tau2_s),
                "U1_true_v": float(state.v1_v),
                "U2_true_v": float(state.v2_v),
            }
        )

        state = next_state
        ocv_h_prev = ocv_h_v

    dataset_df = pd.DataFrame(rows)
    current_series = dataset_df["I_true_a"].to_numpy(dtype=float)
    dataset_df["rho1"] = _rolling_autocorr(current_series, lag=1, window=rolling_window)
    dataset_df["rho2"] = _rolling_autocorr(current_series, lag=2, window=rolling_window)
    return dataset_df


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    output_dir = ensure_directory("../Simulation/experiment_checklist/datasets")
    params_file = "../Simulation/data/RC_params_new.xlsx"
    ocv_file = "../Simulation/data/OCV_Loop_Redo.xlsx"

    parameter_lookup = ECMParameterLookupTable.from_file(params_file, sheet_name="Sheet1")
    ocv_charge = OCVLookupTable.from_file(ocv_file, sheet_name="0-100")
    ocv_discharge = OCVLookupTable.from_file(ocv_file, sheet_name="100-0")

    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])
    temperature_k = 298.15
    hysteresis_delta = 6.0
    udds_reference_capacity_ah = 5.0

    udds_profile = load_dynamic_profile("../SOP_estimation_demo/input/UDDS.csv")
    udds_profile = _scale_profile_by_reference_capacity(
        udds_profile,
        reference_capacity_ah=udds_reference_capacity_ah,
        target_capacity_ah=capacity_ah,
    )
    udds_profile = _repeat_to_target_soc(
        udds_profile,
        capacity_ah=capacity_ah,
        initial_soc=0.95,
        target_soc_min=0.0,
    )

    specs = [
        DatasetSpec(
            code="baseline",
            description="2.1 无噪声基准仿真：基础理论验证数据集",
            profile_type="baseline",
            initial_soc=0.8,
            source_profile="synthetic_mixed_step",
        ),
        DatasetSpec(
            code="B1",
            description="2.2 工况 B1：标准动态工况（UDDS C-rate 轨迹映射到目标容量，SOC 95% -> 0%）",
            profile_type="udds",
            initial_soc=0.95,
            target_soc_min=0.0,
            source_profile="../SOP_estimation_demo/input/UDDS.csv (scaled from 5Ah reference C-rate)",
        ),
        DatasetSpec(
            code="B2",
            description="2.3 工况 B2：低激励工况（±0.1C，小幅波动，50%±5%）",
            profile_type="small_wave",
            initial_soc=0.5,
            amplitude_a=0.1 * capacity_ah,
            period_s=120.0,
            duration_s=3600.0,
            target_soc_min=0.45,
            target_soc_max=0.55,
        ),
        DatasetSpec(
            code="B3",
            description="2.4 工况 B3：高激励脉冲工况（±1C，20s 周期，中部 SOC）",
            profile_type="pulse",
            initial_soc=0.5,
            amplitude_a=1.0 * capacity_ah,
            period_s=20.0,
            duration_s=2400.0,
            target_soc_min=0.35,
            target_soc_max=0.65,
        ),
        DatasetSpec(
            code="B4",
            description="2.5 工况 B4：恒流跨斜坡工况（0.5C 放电）",
            profile_type="constant_discharge",
            initial_soc=0.9,
            current_a=0.5 * capacity_ah,
            target_soc_min=0.1,
        ),
    ]

    manifest_rows: list[dict[str, object]] = []

    for spec in specs:
        if spec.profile_type == "baseline":
            profile_df = _build_baseline_profile()
        elif spec.profile_type == "udds":
            profile_df = udds_profile.copy()
        elif spec.profile_type == "small_wave":
            profile_df = _build_small_wave_profile(
                duration_s=float(spec.duration_s),
                amplitude_a=float(spec.amplitude_a),
                period_s=float(spec.period_s),
            )
        elif spec.profile_type == "pulse":
            profile_df = _build_pulse_profile(
                duration_s=float(spec.duration_s),
                amplitude_a=float(spec.amplitude_a),
                period_s=float(spec.period_s),
            )
        elif spec.profile_type == "constant_discharge":
            profile_df = _build_constant_current_profile(
                initial_soc=float(spec.initial_soc),
                target_soc_min=float(spec.target_soc_min),
                current_a=float(spec.current_a),
                capacity_ah=capacity_ah,
            )
        else:
            raise KeyError(f"Unsupported profile type: {spec.profile_type}")

        dataset_df = _simulate_reference_dataset(
            profile_df=profile_df,
            dataset_code=spec.code,
            description=spec.description,
            parameter_lookup=parameter_lookup,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
            capacity_ah=capacity_ah,
            coulombic_efficiency=coulombic_efficiency,
            initial_state=ECMState(soc=spec.initial_soc, v1_v=0.0, v2_v=0.0),
            temperature_k=temperature_k,
            hysteresis_delta=hysteresis_delta,
            stop_soc_min=spec.target_soc_min,
            stop_soc_max=spec.target_soc_max if spec.profile_type in {"small_wave", "pulse"} else None,
        )

        output_path = write_table(dataset_df, output_dir / f"{spec.code}_simulation_dataset.csv", index=False)
        manifest_rows.append(
            {
                "dataset_code": spec.code,
                "description": spec.description,
                "output_file": str(output_path),
                "profile_type": spec.profile_type,
                "source_profile": spec.source_profile or "synthetic",
                "initial_soc": spec.initial_soc,
                "target_soc_min": spec.target_soc_min,
                "target_soc_max": spec.target_soc_max,
                "num_rows": len(dataset_df),
                "soc_min_observed": float(dataset_df["SOC"].min()),
                "soc_max_observed": float(dataset_df["SOC"].max()),
                "current_abs_max_a": float(dataset_df["I_true_a"].abs().max()),
            }
        )
        print(f"[done] {spec.code} -> {output_path}")

    manifest_df = pd.DataFrame(manifest_rows)
    manifest_path = write_table(manifest_df, output_dir / "simulation_manifest.csv", index=False)
    print(f"Saved manifest to: {manifest_path}")


if __name__ == "__main__":
    main()
