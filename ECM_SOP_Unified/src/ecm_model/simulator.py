from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM


@dataclass
class ECMProfileSimulationResult:
    trajectory: pd.DataFrame
    final_state: ECMState


def build_constant_current_profile(current_a: float, duration_s: float, dt_s: float) -> pd.DataFrame:
    if dt_s <= 0.0:
        raise ValueError("dt_s must be positive.")
    if duration_s <= 0.0:
        raise ValueError("duration_s must be positive.")

    steps = max(1, int(np.ceil(duration_s / dt_s)))
    times = np.arange(steps, dtype=float) * float(dt_s)
    return pd.DataFrame({"time_s": times, "current_a": float(current_a)})


def _prepare_profile(
    profile_df: pd.DataFrame,
    default_dt_s: float,
    default_temperature_k: float,
) -> pd.DataFrame:
    required = {"time_s", "current_a"}
    missing = required.difference(profile_df.columns)
    if missing:
        raise KeyError(f"Simulation profile missing columns: {sorted(missing)}")

    working = profile_df.copy()
    numeric_columns = [column for column in ("time_s", "current_a", "temperature_k", "voltage_v", "soc") if column in working.columns]
    for column in numeric_columns:
        working[column] = pd.to_numeric(working[column], errors="coerce")

    working = working.dropna(subset=["time_s", "current_a"]).sort_values("time_s").reset_index(drop=True)
    if working.empty:
        raise ValueError("Simulation profile is empty after numeric cleanup.")

    if "temperature_k" not in working.columns:
        working["temperature_k"] = float(default_temperature_k)
    else:
        working["temperature_k"] = working["temperature_k"].fillna(float(default_temperature_k))

    if len(working) == 1:
        dt_forward = np.array([float(default_dt_s)], dtype=float)
    else:
        dt_forward = np.diff(working["time_s"].to_numpy(dtype=float))
        if np.any(dt_forward <= 0.0):
            raise ValueError("Simulation profile time_s must be strictly increasing.")
        dt_forward = np.append(dt_forward, dt_forward[-1])

    working["dt_s"] = dt_forward
    working["time_end_s"] = working["time_s"] + working["dt_s"]
    return working


def simulate_profile(
    profile_df: pd.DataFrame,
    parameter_lookup: ECMParameterLookupTable,
    ocv_discharge_lookup: OCVLookupTable,
    initial_state: ECMState,
    capacity_ah: float,
    coulombic_efficiency: float = 1.0,
    ocv_charge_lookup: OCVLookupTable | None = None,
    default_dt_s: float = 1.0,
    default_temperature_k: float = 298.15,
    voltage_min_v: float | None = None,
    voltage_max_v: float | None = None,
) -> ECMProfileSimulationResult:
    profile = _prepare_profile(
        profile_df,
        default_dt_s=default_dt_s,
        default_temperature_k=default_temperature_k,
    )

    rows: list[dict[str, float]] = []
    state = ECMState(soc=float(initial_state.soc), v1_v=float(initial_state.v1_v), v2_v=float(initial_state.v2_v))
    charge_lookup = ocv_charge_lookup or ocv_discharge_lookup

    for sample in profile.itertuples(index=False):
        current_a = float(sample.current_a)
        temperature_k = float(sample.temperature_k)
        params = parameter_lookup.parameters(
            soc=state.soc,
            capacity_ah=capacity_ah,
            coulombic_efficiency=coulombic_efficiency,
            current_a=current_a,
        )
        model = SecondOrderECM(params)
        ocv_lookup = ocv_discharge_lookup if current_a >= 0.0 else charge_lookup
        ocv_v = ocv_lookup.voltage(state.soc, temperature_k=temperature_k)
        terminal_voltage_v = model.terminal_voltage(state, current_a=current_a, ocv_v=ocv_v)
        if voltage_min_v is not None and terminal_voltage_v < float(voltage_min_v) - 1e-12:
            break
        if voltage_max_v is not None and terminal_voltage_v > float(voltage_max_v) + 1e-12:
            break
        next_state = model.step(state, current_a=current_a, dt_s=float(sample.dt_s))

        row = {
            "time_s": float(sample.time_s),
            "time_end_s": float(sample.time_end_s),
            "dt_s": float(sample.dt_s),
            "current_a": current_a,
            "temperature_k": temperature_k,
            "soc": float(state.soc),
            "soc_next": float(next_state.soc),
            "ocv_v": float(ocv_v),
            "v1_v": float(state.v1_v),
            "v1_next_v": float(next_state.v1_v),
            "v2_v": float(state.v2_v),
            "v2_next_v": float(next_state.v2_v),
            "terminal_voltage_v": float(terminal_voltage_v),
            "r0_ohm": float(params.r0_ohm),
            "r1_ohm": float(params.r1_ohm),
            "r2_ohm": float(params.r2_ohm),
            "c1_f": float(params.c1_f),
            "c2_f": float(params.c2_f),
        }
        source_row = parameter_lookup.interpolate_row(state.soc)
        if "r0_discharge_ohm" in source_row:
            row["r0_discharge_ohm"] = float(source_row["r0_discharge_ohm"])
        if "r0_charge_ohm" in source_row:
            row["r0_charge_ohm"] = float(source_row["r0_charge_ohm"])

        if hasattr(sample, "voltage_v"):
            row["measured_voltage_v"] = float(sample.voltage_v) if pd.notna(sample.voltage_v) else np.nan
        if hasattr(sample, "soc"):
            row["reference_soc"] = float(sample.soc) if pd.notna(sample.soc) else np.nan

        rows.append(row)
        state = next_state

    return ECMProfileSimulationResult(trajectory=pd.DataFrame(rows), final_state=state)
