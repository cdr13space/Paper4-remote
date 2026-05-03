from __future__ import annotations

from pathlib import Path

import pandas as pd

from _common import (
    build_ecm_model,
    build_initial_state,
    build_ocv_lookup,
    build_teacher_constraint,
    build_thermal_model,
    ensure_output_dirs,
    load_config,
    load_dcr_summary_table,
    load_identified_r0_std,
)
from src.sop.sop_solver import SOPSolver
from src.utils.io_utils import resolve_path, write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    state_path = resolve_path(Path(config["paths"]["results_dir"]) / "tables" / "state_estimation.csv")
    if state_path.exists():
        state_df = pd.read_csv(state_path)
        last = state_df.iloc[-1]
        state = build_initial_state(config, soc=float(last["estimated_soc"]))
        state.v1_v = float(last["estimated_v1_v"])
        state.v2_v = float(last["estimated_v2_v"])
        temperature_k = float(last["temperature_k"])
    else:
        state = build_initial_state(config)
        temperature_k = float(config["battery"]["nominal_temperature_k"])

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

    sop_cfg = config["sop"]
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
        discharge_r0_ohm=discharge_r0_ohm,
        charge_r0_ohm=charge_r0_ohm,
        discharge_r0_std_ohm=discharge_r0_std_ohm,
        charge_r0_std_ohm=charge_r0_std_ohm,
    )

    result_df = pd.DataFrame(
        [
            {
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
                "discharge_power_conservative_w": result.discharge_power_conservative_w,
                "discharge_power_aggressive_w": result.discharge_power_aggressive_w,
                "charge_power_conservative_w": result.charge_power_conservative_w,
                "charge_power_aggressive_w": result.charge_power_aggressive_w,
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
        ]
    )
    write_table(result_df, Path(config["paths"]["results_dir"]) / "tables" / "sop_estimation.csv")
    print("Saved SOP estimation results.")


if __name__ == "__main__":
    main()
