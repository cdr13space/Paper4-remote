from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from _common import (
    build_ecm_model,
    build_ocv_lookup,
    build_teacher_constraint,
    build_thermal_model,
    ensure_output_dirs,
    load_config,
    load_dcr_summary_table,
    load_identified_r0_std,
)
from src.ecm_model.second_order_ecm import ECMState
from src.sop.sop_solver import SOPSolver, SOPWarmStart
from src.utils.io_utils import read_table, resolve_path, write_table
from src.utils.smoothing import SafeSOPTrajectorySmoother


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    state_path = resolve_path(Path(config["paths"]["results_dir"]) / "tables" / "state_estimation.csv")
    if not state_path.exists():
        raise FileNotFoundError(
            f"Missing state estimation results at {state_path}. Run scripts/05_state_estimation.py first."
        )

    state_df = read_table(state_path)
    stride = max(1, int(os.getenv("SOP_VALIDATION_STRIDE", "1")))
    max_rows = int(os.getenv("SOP_VALIDATION_MAX_ROWS", "0"))
    progress_every = max(1, int(os.getenv("SOP_VALIDATION_PROGRESS_EVERY", "500")))
    tag = os.getenv("SOP_VALIDATION_TAG", "").strip()
    filename_suffix = "" if not tag else f"_{tag}"
    sampled_state_df = state_df.iloc[::stride].copy()
    if max_rows > 0:
        sampled_state_df = sampled_state_df.head(max_rows).copy()

    model = build_ecm_model(config)
    ocv_lookup = build_ocv_lookup(config, mode="discharge")
    thermal_model = build_thermal_model(config)
    teacher_constraint = build_teacher_constraint(config)
    dcr_summary = load_dcr_summary_table(config)
    solver = SOPSolver(
        model=model,
        ocv_lookup=ocv_lookup,
        thermal_model=thermal_model,
        teacher_constraint=teacher_constraint,
    )
    fallback_r0_std_ohm = load_identified_r0_std(config)
    sop_cfg = config["sop"]

    sequence_rows: list[dict[str, object]] = []
    solver_trace_rows: list[dict[str, object]] = []
    voltage_trace_rows: list[dict[str, object]] = []

    warm_start: SOPWarmStart | None = None
    sop_smoother = None
    sop_smoothing_cfg = config.get("smoothing", {}).get("sop", {})
    if bool(sop_smoothing_cfg.get("enabled", False)):
        sop_smoother = SafeSOPTrajectorySmoother(
            window=int(sop_smoothing_cfg.get("window", 5)),
            alpha=float(sop_smoothing_cfg.get("alpha", 0.45)),
            base_max_step_a=float(sop_smoothing_cfg.get("base_max_step_a", 0.5)),
            max_step_per_second_a=float(sop_smoothing_cfg.get("max_step_per_second_a", 0.02)),
        )
    previous_time_s: float | None = None
    for row_number, (sample_index, sample) in enumerate(sampled_state_df.iterrows(), start=1):
        state = ECMState(
            soc=float(sample["estimated_soc"]),
            v1_v=float(sample["estimated_v1_v"]),
            v2_v=float(sample["estimated_v2_v"]),
        )
        temperature_k = float(sample["temperature_k"])
        discharge_r0_ohm = model.params.r0_ohm
        charge_r0_ohm = model.params.r0_ohm
        discharge_r0_std_ohm = fallback_r0_std_ohm
        charge_r0_std_ohm = fallback_r0_std_ohm
        if dcr_summary is not None:
            discharge_mean = dcr_summary.lookup_r0_mean_ohm(state.soc, temperature_k, "discharge")
            charge_mean = dcr_summary.lookup_r0_mean_ohm(state.soc, temperature_k, "charge")
            discharge_lookup = dcr_summary.lookup_r0_std_ohm(state.soc, temperature_k, "discharge")
            charge_lookup = dcr_summary.lookup_r0_std_ohm(state.soc, temperature_k, "charge")
            if discharge_mean is not None:
                discharge_r0_ohm = discharge_mean
            if charge_mean is not None:
                charge_r0_ohm = charge_mean
            if discharge_lookup is not None:
                discharge_r0_std_ohm = discharge_lookup
            if charge_lookup is not None:
                charge_r0_std_ohm = charge_lookup
        result = solver.solve(
            state=state,
            temperature_k=temperature_k,
            dt_s=float(sop_cfg["dt_s"]),
            horizon_s=float(sop_cfg["horizon_s"]),
            voltage_min_v=float(sop_cfg["voltage_min_v"]),
            voltage_max_v=float(sop_cfg["voltage_max_v"]),
            discharge_current_limit_a=float(sop_cfg["discharge_current_limit_a"]),
            charge_current_limit_a=float(sop_cfg["charge_current_limit_a"]),
            thermal_max_k=float(sop_cfg["thermal_max_k"]),
            ambient_temperature_k=float(sop_cfg["thermal_ambient_k"]),
            warm_start=warm_start,
            discharge_r0_ohm=discharge_r0_ohm,
            charge_r0_ohm=charge_r0_ohm,
            discharge_r0_std_ohm=discharge_r0_std_ohm,
            charge_r0_std_ohm=charge_r0_std_ohm,
        )

        ocv_v = ocv_lookup.voltage(state.soc, temperature_k)
        smoothing_dt_s = 0.0 if previous_time_s is None else float(sample["time_s"]) - previous_time_s
        previous_time_s = float(sample["time_s"])
        smoothed_sop = None
        if sop_smoother is not None:
            smoothed_sop = sop_smoother.update(
                discharge_current_a=result.discharge_current_a,
                charge_current_a=result.charge_current_a,
                ocv_v=ocv_v,
                dt_s=smoothing_dt_s,
            )
        sequence_rows.append(
            {
                "sample_index": sample_index,
                "time_s": float(sample["time_s"]),
                "estimated_soc": state.soc,
                "estimated_v1_v": state.v1_v,
                "estimated_v2_v": state.v2_v,
                "estimated_temperature_k": temperature_k,
                "estimated_terminal_voltage_v": float(sample["estimated_voltage_v"]),
                "ocv_v": ocv_v,
                "discharge_current_a": result.discharge_current_a,
                "charge_current_a": result.charge_current_a,
                "discharge_power_w": result.discharge_power_w,
                "charge_power_w": result.charge_power_w,
                "voltage_limit_discharge_a": result.voltage_limit_discharge_a,
                "voltage_limit_charge_a": result.voltage_limit_charge_a,
                "thermal_limit_discharge_a": result.thermal_limit_discharge_a,
                "thermal_limit_charge_a": result.thermal_limit_charge_a,
                "teacher_limit_discharge_a": result.teacher_limit_discharge_a,
                "teacher_limit_charge_a": result.teacher_limit_charge_a,
                "discharge_active_constraint": result.discharge_active_constraint,
                "charge_active_constraint": result.charge_active_constraint,
                "discharge_iterations": result.discharge_iterations,
                "charge_iterations": result.charge_iterations,
                "discharge_current_conservative_a": result.discharge_current_conservative_a,
                "discharge_current_aggressive_a": result.discharge_current_aggressive_a,
                "charge_current_conservative_a": result.charge_current_conservative_a,
                "charge_current_aggressive_a": result.charge_current_aggressive_a,
                "discharge_current_smoothed_a": None if smoothed_sop is None else smoothed_sop.discharge_current_a,
                "charge_current_smoothed_a": None if smoothed_sop is None else smoothed_sop.charge_current_a,
                "discharge_power_smoothed_w": None if smoothed_sop is None else smoothed_sop.discharge_power_w,
                "charge_power_smoothed_w": None if smoothed_sop is None else smoothed_sop.charge_power_w,
                "discharge_r0_nominal_ohm": result.discharge_r0_nominal_ohm,
                "charge_r0_nominal_ohm": result.charge_r0_nominal_ohm,
                "discharge_r0_std_ohm": result.discharge_r0_std_ohm,
                "charge_r0_std_ohm": result.charge_r0_std_ohm,
                "discharge_r0_lower_ohm": result.discharge_r0_lower_ohm,
                "discharge_r0_upper_ohm": result.discharge_r0_upper_ohm,
                "charge_r0_lower_ohm": result.charge_r0_lower_ohm,
                "charge_r0_upper_ohm": result.charge_r0_upper_ohm,
                "discharge_voltage_limit_conservative_a": result.discharge_voltage_limit_conservative_a,
                "discharge_voltage_limit_aggressive_a": result.discharge_voltage_limit_aggressive_a,
                "charge_voltage_limit_conservative_a": result.charge_voltage_limit_conservative_a,
                "charge_voltage_limit_aggressive_a": result.charge_voltage_limit_aggressive_a,
            }
        )
        solver_trace_rows.extend(
            {
                "sample_index": sample_index,
                "time_s": float(sample["time_s"]),
                "estimated_soc": state.soc,
                "estimated_temperature_k": temperature_k,
                **row,
            }
            for row in result.solver_trace_rows
        )
        voltage_trace_rows.extend(
            {
                "sample_index": sample_index,
                "time_s": float(sample["time_s"]),
                "estimated_soc": state.soc,
                "estimated_temperature_k": temperature_k,
                **row,
            }
            for row in result.voltage_trace_rows
        )

        warm_start = SOPWarmStart(
            previous_state=state,
            previous_temperature_k=temperature_k,
            previous_discharge_current_a=result.discharge_current_a,
            previous_charge_current_a=result.charge_current_a,
        )
        if row_number % progress_every == 0:
            print(f"processed_rows={row_number}")

    results_dir = Path(config["paths"]["results_dir"])
    sequence_path = write_table(
        pd.DataFrame(sequence_rows),
        results_dir / "tables" / f"sop_validation_sequence{filename_suffix}.csv",
    )
    solver_trace_path = write_table(
        pd.DataFrame(solver_trace_rows),
        results_dir / "tables" / f"sop_validation_solver_trace{filename_suffix}.csv",
    )
    voltage_trace_path = write_table(
        pd.DataFrame(voltage_trace_rows),
        results_dir / "tables" / f"sop_validation_voltage_trace{filename_suffix}.csv",
    )

    summary_lines = [
        f"source_samples={len(state_df)}",
        f"sampled_samples={len(sampled_state_df)}",
        f"stride={stride}",
        f"tag={tag}",
        f"solver_trace_rows={len(solver_trace_rows)}",
        f"voltage_trace_rows={len(voltage_trace_rows)}",
        f"sequence_path={sequence_path}",
        f"solver_trace_path={solver_trace_path}",
        f"voltage_trace_path={voltage_trace_path}",
        f"default_r0_std_ohm={fallback_r0_std_ohm}",
        f"teacher_enabled={teacher_constraint is not None}",
        f"sop_smoothing_enabled={sop_smoother is not None}",
    ]
    summary_path = resolve_path(results_dir / "logs" / f"sop_validation_summary{filename_suffix}.txt")
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    print("\n".join(summary_lines))


if __name__ == "__main__":
    main()
