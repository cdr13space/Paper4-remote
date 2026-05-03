from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from _common import (
    build_ecm_model,
    build_initial_state,
    build_ocv_lookup,
    ensure_output_dirs,
    load_config,
    load_dcr_summary_table,
    load_identified_r0_std,
)
from src.estimation.adaptive_filter import AdaptiveNoiseTuner
from src.estimation.ekf import ECMEKF
from src.utils.smoothing import EngineeringStateSmoother
from src.preprocessing.data_loader import load_voltage_timeseries
from src.utils.io_utils import write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    profile_df = load_voltage_timeseries(config["paths"]["dynamic_profile_file"])
    ocv_lookup = build_ocv_lookup(config, mode="discharge")
    model = build_ecm_model(config)
    dcr_summary = load_dcr_summary_table(config)
    fallback_r0_std_ohm = load_identified_r0_std(config)
    noise_tuner = AdaptiveNoiseTuner(
        base_measurement_noise_var=float(config["estimation"]["measurement_noise_var"]),
        gain=float(config["estimation"].get("adaptive_measurement_noise_gain", 0.0)),
    )
    smoothing_cfg = config.get("smoothing", {}).get("state", {})
    state_smoother = None
    if bool(smoothing_cfg.get("enabled", False)):
        state_smoother = EngineeringStateSmoother(
            capacity_ah=float(config["battery"]["capacity_ah"]),
            coulombic_efficiency=float(config["battery"]["coulombic_efficiency"]),
            soc_window=int(smoothing_cfg.get("soc_window", 9)),
            soc_alpha=float(smoothing_cfg.get("soc_alpha", 0.35)),
            soc_base_max_step=float(smoothing_cfg.get("soc_base_max_step", 0.001)),
            soc_current_gain=float(smoothing_cfg.get("soc_current_gain", 8.0)),
            polarization_window=int(smoothing_cfg.get("polarization_window", 5)),
            polarization_alpha=float(smoothing_cfg.get("polarization_alpha", 0.45)),
            polarization_max_step_v=float(smoothing_cfg.get("polarization_max_step_v", 0.03)),
        )

    initial_soc = float(profile_df["soc"].iloc[0]) if "soc" in profile_df.columns else None
    ekf = ECMEKF(
        model=model,
        ocv_lookup=ocv_lookup,
        initial_state=build_initial_state(config, soc=initial_soc),
        initial_covariance=np.diag(config["estimation"]["initial_covariance_diag"]),
        process_noise=np.diag(config["estimation"]["process_noise_diag"]),
        measurement_noise_var=float(config["estimation"]["measurement_noise_var"]),
    )

    rows: list[dict[str, float]] = []
    previous_time = float(profile_df["time_s"].iloc[0])
    for idx, sample in profile_df.iterrows():
        current = float(sample["current_a"])
        voltage = float(sample["voltage_v"])
        temperature = float(sample["temperature_k"]) if "temperature_k" in sample else float(config["battery"]["nominal_temperature_k"])
        dt_s = 0.0 if idx == 0 else float(sample["time_s"]) - previous_time
        previous_time = float(sample["time_s"])

        if dt_s > 0.0:
            ekf.predict(current_a=current, dt_s=dt_s)
        direction = "discharge" if current >= 0.0 else "charge"
        r0_std_ohm = fallback_r0_std_ohm
        if dcr_summary is not None:
            lookup = dcr_summary.lookup_r0_std_ohm(
                soc=ekf.state.soc,
                temperature_k=temperature,
                direction=direction,
            )
            if lookup is not None:
                r0_std_ohm = lookup
        ekf.measurement_noise_var = noise_tuner.measurement_noise_var(r0_std_ohm)
        ekf.update(measured_voltage_v=voltage, current_a=current, temperature_k=temperature)
        teacher_soc_anchor = float(sample["soc"]) if "soc" in profile_df.columns else None
        if (
            teacher_soc_anchor is not None
            and bool(config["estimation"].get("use_teacher_soc_anchor", False))
        ):
            ekf.update_soc_measurement(
                measured_soc=teacher_soc_anchor,
                measurement_noise_var=float(config["estimation"]["teacher_soc_measurement_noise_var"]),
            )
        raw_state = build_initial_state(config, soc=ekf.state.soc)
        raw_state.v1_v = ekf.state.v1_v
        raw_state.v2_v = ekf.state.v2_v
        smoothed_state = raw_state
        if state_smoother is not None:
            smoothed_output = state_smoother.update(raw_state=raw_state, current_a=current, dt_s=dt_s)
            smoothed_state = smoothed_output.state
        raw_ocv_v = ocv_lookup.voltage(raw_state.soc, temperature)
        raw_predicted_voltage = model.terminal_voltage(raw_state, current, raw_ocv_v)
        ocv_v = ocv_lookup.voltage(smoothed_state.soc, temperature)
        predicted_voltage = model.terminal_voltage(smoothed_state, current, ocv_v)

        record = {
            "time_s": float(sample["time_s"]),
            "current_a": current,
            "measured_voltage_v": voltage,
            "raw_estimated_soc": raw_state.soc,
            "raw_estimated_v1_v": raw_state.v1_v,
            "raw_estimated_v2_v": raw_state.v2_v,
            "raw_estimated_voltage_v": raw_predicted_voltage,
            "estimated_soc": smoothed_state.soc,
            "estimated_v1_v": smoothed_state.v1_v,
            "estimated_v2_v": smoothed_state.v2_v,
            "estimated_voltage_v": predicted_voltage,
            "temperature_k": temperature,
            "measurement_noise_var": ekf.measurement_noise_var,
            "r0_std_ohm": r0_std_ohm,
        }
        if teacher_soc_anchor is not None:
            record["teacher_soc_anchor"] = teacher_soc_anchor
        if "soc" in profile_df.columns:
            record["reference_soc"] = float(sample["soc"])
            record["soc_abs_error"] = abs(record["estimated_soc"] - record["reference_soc"])
        rows.append(record)

    result_df = pd.DataFrame(rows)
    write_table(result_df, Path(config["paths"]["results_dir"]) / "tables" / "state_estimation.csv")
    if "soc_abs_error" in result_df.columns:
        print(f"Saved state estimation results. Mean |SOC error| = {result_df['soc_abs_error'].mean():.6f}")
    else:
        print("Saved state estimation results.")


if __name__ == "__main__":
    main()
