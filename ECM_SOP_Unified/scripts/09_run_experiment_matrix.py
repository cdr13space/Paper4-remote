from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from _common import build_ecm_model, build_ocv_lookup, build_thermal_model, ensure_output_dirs, load_config
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM
from src.preprocessing.data_loader import load_voltage_timeseries
from src.sop.sop_solver import SOPWarmStart, SOPSolver
from src.utils.io_utils import ensure_directory, resolve_path, write_table


REAL_DATA_ROOT = Path("../SOP_estimation_demo/data/real_data")
REAL_DATA_PREFIX = {
    "UDDS": "UDDS",
    "HWFET": "HWFT",
    "US06": "US06",
}


@dataclass
class LegacyConstraintResult:
    current_a: float
    iterations: int
    model_evaluations: int


@dataclass
class LegacySOPResult:
    discharge_current_a: float
    charge_current_a: float
    discharge_voltage_limit_a: float
    charge_voltage_limit_a: float
    discharge_thermal_limit_a: float | None
    charge_thermal_limit_a: float | None
    discharge_iterations: int
    charge_iterations: int
    model_evaluations: int


def _parse_list_env(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_float_list_env(name: str, default: str) -> list[float]:
    return [float(item) for item in _parse_list_env(name, default)]


def _profile_path(cycle: str, temp_tag: str) -> Path:
    prefix = REAL_DATA_PREFIX[cycle]
    filename = f"{prefix}_simulation_data.csv" if temp_tag == "nominal" else f"{prefix}_{temp_tag}_simulation_data.csv"
    path = REAL_DATA_ROOT / filename
    resolved = resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Profile file not found for cycle={cycle}, temp_tag={temp_tag}: {resolved}")
    return resolved


def _simulate_state_sequence(
    model: SecondOrderECM,
    profile_df: pd.DataFrame,
    initial_soc: float,
    default_temperature_k: float,
) -> pd.DataFrame:
    state = ECMState(soc=float(initial_soc), v1_v=0.0, v2_v=0.0)
    rows: list[dict[str, float]] = []

    for idx, sample in profile_df.iterrows():
        time_s = float(sample["time_s"])
        current_a = float(sample["current_a"])
        temperature_k = float(sample["temperature_k"]) if "temperature_k" in profile_df.columns else default_temperature_k
        rows.append(
            {
                "sample_index": idx,
                "time_s": time_s,
                "current_a": current_a,
                "temperature_k": temperature_k,
                "soc": state.soc,
                "v1_v": state.v1_v,
                "v2_v": state.v2_v,
            }
        )
        if idx < len(profile_df) - 1:
            dt_s = float(profile_df.iloc[idx + 1]["time_s"]) - time_s
            if dt_s > 0.0:
                state = model.step(state, current_a=current_a, dt_s=dt_s)

    return pd.DataFrame(rows)


def _sample_case_states(sequence_df: pd.DataFrame, sample_stride: int, max_samples_per_case: int) -> pd.DataFrame:
    sampled = sequence_df.iloc[:: max(1, sample_stride)].copy()
    if max_samples_per_case > 0:
        sampled = sampled.head(max_samples_per_case).copy()
    return sampled.reset_index(drop=True)


def _legacy_voltage_constraint(
    model: SecondOrderECM,
    state: ECMState,
    ocv_lookup,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    voltage_limit_v: float,
    mode: str,
    temperature_k: float,
    iterations: int = 40,
) -> LegacyConstraintResult:
    steps = model.horizon_steps(dt_s, horizon_s)
    low, high = 0.0, abs(current_limit_a)
    evaluations = 0

    def is_feasible(magnitude: float) -> bool:
        nonlocal evaluations
        current_a = magnitude if mode == "discharge" else -magnitude
        test_state = ECMState(soc=state.soc, v1_v=state.v1_v, v2_v=state.v2_v)
        for _ in range(steps):
            ocv_v = ocv_lookup.voltage(test_state.soc, temperature_k)
            terminal_voltage = model.terminal_voltage(test_state, current_a, ocv_v)
            evaluations += 1
            if mode == "discharge" and terminal_voltage < voltage_limit_v:
                return False
            if mode == "charge" and terminal_voltage > voltage_limit_v:
                return False
            test_state = model.step(test_state, current_a, dt_s)
        return True

    for _ in range(iterations):
        midpoint = 0.5 * (low + high)
        if is_feasible(midpoint):
            low = midpoint
        else:
            high = midpoint

    current_a = low if mode == "discharge" else -low
    return LegacyConstraintResult(current_a=current_a, iterations=iterations, model_evaluations=evaluations)


def _legacy_thermal_constraint(
    thermal_model,
    initial_temperature_k: float,
    ambient_temperature_k: float,
    resistance_ohm: float,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    max_temperature_k: float,
    mode: str,
    iterations: int = 40,
) -> LegacyConstraintResult:
    steps = max(1, int(math.ceil(horizon_s / max(dt_s, 1e-12))))
    low, high = 0.0, abs(current_limit_a)
    evaluations = 0

    def is_feasible(magnitude: float) -> bool:
        nonlocal evaluations
        current_a = magnitude if mode == "discharge" else -magnitude
        temperature_k = initial_temperature_k
        for _ in range(steps):
            temperature_k = thermal_model.step(temperature_k, current_a, resistance_ohm, ambient_temperature_k, dt_s)
            evaluations += 1
            if temperature_k > max_temperature_k:
                return False
        return True

    for _ in range(iterations):
        midpoint = 0.5 * (low + high)
        if is_feasible(midpoint):
            low = midpoint
        else:
            high = midpoint

    current_a = low if mode == "discharge" else -low
    return LegacyConstraintResult(current_a=current_a, iterations=iterations, model_evaluations=evaluations)


def _legacy_sop_solve(
    solver: SOPSolver,
    state: ECMState,
    temperature_k: float,
    dt_s: float,
    horizon_s: float,
    voltage_min_v: float,
    voltage_max_v: float,
    discharge_current_limit_a: float,
    charge_current_limit_a: float,
    thermal_max_k: float | None,
    ambient_temperature_k: float | None,
) -> LegacySOPResult:
    voltage_discharge = _legacy_voltage_constraint(
        model=solver.model,
        state=state,
        ocv_lookup=solver.ocv_lookup,
        dt_s=dt_s,
        horizon_s=horizon_s,
        current_limit_a=discharge_current_limit_a,
        voltage_limit_v=voltage_min_v,
        mode="discharge",
        temperature_k=temperature_k,
    )
    voltage_charge = _legacy_voltage_constraint(
        model=solver.model,
        state=state,
        ocv_lookup=solver.ocv_lookup,
        dt_s=dt_s,
        horizon_s=horizon_s,
        current_limit_a=abs(charge_current_limit_a),
        voltage_limit_v=voltage_max_v,
        mode="charge",
        temperature_k=temperature_k,
    )

    thermal_discharge = None
    thermal_charge = None
    total_evaluations = voltage_discharge.model_evaluations + voltage_charge.model_evaluations
    if solver.thermal_model is not None and thermal_max_k is not None and ambient_temperature_k is not None:
        resistance = solver.model.params.r0_ohm + solver.model.params.r1_ohm + solver.model.params.r2_ohm
        thermal_discharge = _legacy_thermal_constraint(
            thermal_model=solver.thermal_model,
            initial_temperature_k=temperature_k,
            ambient_temperature_k=ambient_temperature_k,
            resistance_ohm=resistance,
            dt_s=dt_s,
            horizon_s=horizon_s,
            current_limit_a=discharge_current_limit_a,
            max_temperature_k=thermal_max_k,
            mode="discharge",
        )
        thermal_charge = _legacy_thermal_constraint(
            thermal_model=solver.thermal_model,
            initial_temperature_k=temperature_k,
            ambient_temperature_k=ambient_temperature_k,
            resistance_ohm=resistance,
            dt_s=dt_s,
            horizon_s=horizon_s,
            current_limit_a=abs(charge_current_limit_a),
            max_temperature_k=thermal_max_k,
            mode="charge",
        )
        total_evaluations += thermal_discharge.model_evaluations + thermal_charge.model_evaluations

    discharge_candidates = [voltage_discharge.current_a, abs(discharge_current_limit_a)]
    charge_candidates = [voltage_charge.current_a, -abs(charge_current_limit_a)]
    if thermal_discharge is not None:
        discharge_candidates.append(thermal_discharge.current_a)
    if thermal_charge is not None:
        charge_candidates.append(thermal_charge.current_a)

    return LegacySOPResult(
        discharge_current_a=min(discharge_candidates),
        charge_current_a=max(charge_candidates),
        discharge_voltage_limit_a=voltage_discharge.current_a,
        charge_voltage_limit_a=voltage_charge.current_a,
        discharge_thermal_limit_a=None if thermal_discharge is None else thermal_discharge.current_a,
        charge_thermal_limit_a=None if thermal_charge is None else thermal_charge.current_a,
        discharge_iterations=voltage_discharge.iterations,
        charge_iterations=voltage_charge.iterations,
        model_evaluations=total_evaluations,
    )


def _group_share(series: pd.Series, value: str) -> float:
    if len(series) == 0:
        return 0.0
    return float((series == value).mean())


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)
    ensure_directory(Path(config["paths"]["results_dir"]) / "experiments")
    ensure_directory(Path(config["paths"]["results_dir"]) / "logs")

    cycles = _parse_list_env("EXP_CYCLES", "UDDS,HWFET,US06")
    temp_tags = _parse_list_env("EXP_TEMP_TAGS", "nominal,35deg,38deg")
    initial_socs = _parse_float_list_env("EXP_INITIAL_SOCS", "0.2,0.5,0.8")
    horizons_s = _parse_float_list_env("EXP_HORIZONS_S", "10,30,60")
    sample_stride = int(os.getenv("EXP_SAMPLE_STRIDE", "300"))
    max_samples_per_case = int(os.getenv("EXP_MAX_SAMPLES_PER_CASE", "60"))
    limit_cases = int(os.getenv("EXP_LIMIT_CASES", "0"))
    experiment_tag = os.getenv("EXP_TAG", "pilot").strip() or "pilot"

    model = build_ecm_model(config)
    ocv_lookup = build_ocv_lookup(config, mode="discharge")
    thermal_model = build_thermal_model(config)
    solver = SOPSolver(model=model, ocv_lookup=ocv_lookup, thermal_model=thermal_model)

    case_rows: list[dict[str, object]] = []
    point_rows: list[dict[str, object]] = []
    overall_start = time.perf_counter()
    case_counter = 0

    for cycle in cycles:
        for temp_tag in temp_tags:
            profile_path = _profile_path(cycle, temp_tag)
            profile_df = load_voltage_timeseries(profile_path)
            default_temperature_k = (
                float(profile_df["temperature_k"].iloc[0]) if "temperature_k" in profile_df.columns else float(config["battery"]["nominal_temperature_k"])
            )

            for initial_soc in initial_socs:
                sequence_df = _simulate_state_sequence(
                    model=model,
                    profile_df=profile_df,
                    initial_soc=initial_soc,
                    default_temperature_k=default_temperature_k,
                )
                sampled_df = _sample_case_states(
                    sequence_df=sequence_df,
                    sample_stride=sample_stride,
                    max_samples_per_case=max_samples_per_case,
                )

                for horizon_s in horizons_s:
                    case_counter += 1
                    if limit_cases > 0 and case_counter > limit_cases:
                        break

                    case_start = time.perf_counter()
                    warm_start: SOPWarmStart | None = None

                    for _, sample in sampled_df.iterrows():
                        state = ECMState(
                            soc=float(sample["soc"]),
                            v1_v=float(sample["v1_v"]),
                            v2_v=float(sample["v2_v"]),
                        )
                        temperature_k = float(sample["temperature_k"])

                        legacy_start = time.perf_counter()
                        legacy_result = _legacy_sop_solve(
                            solver=solver,
                            state=state,
                            temperature_k=temperature_k,
                            dt_s=float(config["sop"]["dt_s"]),
                            horizon_s=horizon_s,
                            voltage_min_v=float(config["sop"]["voltage_min_v"]),
                            voltage_max_v=float(config["sop"]["voltage_max_v"]),
                            discharge_current_limit_a=float(config["sop"]["discharge_current_limit_a"]),
                            charge_current_limit_a=float(config["sop"]["charge_current_limit_a"]),
                            thermal_max_k=float(config["sop"]["thermal_max_k"]),
                            ambient_temperature_k=float(config["sop"]["thermal_ambient_k"]),
                        )
                        legacy_runtime_ms = 1000.0 * (time.perf_counter() - legacy_start)

                        accelerated_start = time.perf_counter()
                        accelerated_result = solver.solve(
                            state=state,
                            temperature_k=temperature_k,
                            dt_s=float(config["sop"]["dt_s"]),
                            horizon_s=horizon_s,
                            voltage_min_v=float(config["sop"]["voltage_min_v"]),
                            voltage_max_v=float(config["sop"]["voltage_max_v"]),
                            discharge_current_limit_a=float(config["sop"]["discharge_current_limit_a"]),
                            charge_current_limit_a=float(config["sop"]["charge_current_limit_a"]),
                            thermal_max_k=float(config["sop"]["thermal_max_k"]),
                            ambient_temperature_k=float(config["sop"]["thermal_ambient_k"]),
                            warm_start=warm_start,
                        )
                        accelerated_runtime_ms = 1000.0 * (time.perf_counter() - accelerated_start)

                        point_rows.append(
                            {
                                "cycle": cycle,
                                "temp_tag": temp_tag,
                                "initial_soc": initial_soc,
                                "horizon_s": horizon_s,
                                "sample_index": int(sample["sample_index"]),
                                "time_s": float(sample["time_s"]),
                                "state_soc": state.soc,
                                "state_v1_v": state.v1_v,
                                "state_v2_v": state.v2_v,
                                "temperature_k": temperature_k,
                                "legacy_discharge_current_a": legacy_result.discharge_current_a,
                                "legacy_charge_current_a": legacy_result.charge_current_a,
                                "legacy_model_evaluations": legacy_result.model_evaluations,
                                "legacy_runtime_ms": legacy_runtime_ms,
                                "accelerated_discharge_current_a": accelerated_result.discharge_current_a,
                                "accelerated_charge_current_a": accelerated_result.charge_current_a,
                                "accelerated_discharge_iterations": accelerated_result.discharge_iterations,
                                "accelerated_charge_iterations": accelerated_result.charge_iterations,
                                "accelerated_runtime_ms": accelerated_runtime_ms,
                                "accelerated_discharge_active_constraint": accelerated_result.discharge_active_constraint,
                                "accelerated_charge_active_constraint": accelerated_result.charge_active_constraint,
                                "discharge_abs_error_a": abs(accelerated_result.discharge_current_a - legacy_result.discharge_current_a),
                                "charge_abs_error_a": abs(accelerated_result.charge_current_a - legacy_result.charge_current_a),
                                "runtime_speedup": legacy_runtime_ms / max(accelerated_runtime_ms, 1e-9),
                            }
                        )

                        warm_start = SOPWarmStart(
                            previous_state=state,
                            previous_temperature_k=temperature_k,
                            previous_discharge_current_a=accelerated_result.discharge_current_a,
                            previous_charge_current_a=accelerated_result.charge_current_a,
                        )

                    case_df = pd.DataFrame(point_rows)
                    case_mask = (
                        (case_df["cycle"] == cycle)
                        & (case_df["temp_tag"] == temp_tag)
                        & (case_df["initial_soc"] == initial_soc)
                        & (case_df["horizon_s"] == horizon_s)
                    )
                    current_case_df = case_df.loc[case_mask].copy()
                    case_runtime_s = time.perf_counter() - case_start
                    case_rows.append(
                        {
                            "cycle": cycle,
                            "temp_tag": temp_tag,
                            "initial_soc": initial_soc,
                            "horizon_s": horizon_s,
                            "profile_path": str(profile_path),
                            "samples_evaluated": len(current_case_df),
                            "state_soc_min": float(current_case_df["state_soc"].min()),
                            "state_soc_max": float(current_case_df["state_soc"].max()),
                            "legacy_runtime_ms_mean": float(current_case_df["legacy_runtime_ms"].mean()),
                            "accelerated_runtime_ms_mean": float(current_case_df["accelerated_runtime_ms"].mean()),
                            "runtime_speedup_mean": float(current_case_df["runtime_speedup"].mean()),
                            "runtime_speedup_median": float(current_case_df["runtime_speedup"].median()),
                            "discharge_abs_error_mae_a": float(current_case_df["discharge_abs_error_a"].mean()),
                            "charge_abs_error_mae_a": float(current_case_df["charge_abs_error_a"].mean()),
                            "discharge_abs_error_max_a": float(current_case_df["discharge_abs_error_a"].max()),
                            "charge_abs_error_max_a": float(current_case_df["charge_abs_error_a"].max()),
                            "accelerated_discharge_iterations_mean": float(current_case_df["accelerated_discharge_iterations"].mean()),
                            "accelerated_charge_iterations_mean": float(current_case_df["accelerated_charge_iterations"].mean()),
                            "accelerated_voltage_share_discharge": _group_share(
                                current_case_df["accelerated_discharge_active_constraint"], "voltage"
                            ),
                            "accelerated_voltage_share_charge": _group_share(
                                current_case_df["accelerated_charge_active_constraint"], "voltage"
                            ),
                            "case_runtime_s": case_runtime_s,
                        }
                    )
                    print(
                        f"completed case cycle={cycle} temp={temp_tag} soc0={initial_soc:.2f} horizon={horizon_s:.0f}s "
                        f"samples={len(current_case_df)} speedup_mean={current_case_df['runtime_speedup'].mean():.2f}"
                    )
                if limit_cases > 0 and case_counter >= limit_cases:
                    break
            if limit_cases > 0 and case_counter >= limit_cases:
                break
        if limit_cases > 0 and case_counter >= limit_cases:
            break

    point_df = pd.DataFrame(point_rows)
    case_df = pd.DataFrame(case_rows)

    results_dir = Path(config["paths"]["results_dir"]) / "experiments"
    point_path = write_table(point_df, results_dir / f"sop_experiment_points_{experiment_tag}.csv")
    case_path = write_table(case_df, results_dir / f"sop_experiment_cases_{experiment_tag}.csv")

    summary_lines = [
        f"experiment_tag={experiment_tag}",
        f"cycles={cycles}",
        f"temp_tags={temp_tags}",
        f"initial_socs={initial_socs}",
        f"horizons_s={horizons_s}",
        f"sample_stride={sample_stride}",
        f"max_samples_per_case={max_samples_per_case}",
        f"cases_completed={len(case_df)}",
        f"points_evaluated={len(point_df)}",
        f"overall_runtime_s={time.perf_counter() - overall_start:.3f}",
        f"point_path={resolve_path(point_path)}",
        f"case_path={resolve_path(case_path)}",
    ]
    if not case_df.empty:
        summary_lines.extend(
            [
                f"mean_runtime_speedup={case_df['runtime_speedup_mean'].mean():.4f}",
                f"mean_discharge_mae_a={case_df['discharge_abs_error_mae_a'].mean():.6f}",
                f"mean_charge_mae_a={case_df['charge_abs_error_mae_a'].mean():.6f}",
                f"mean_discharge_iterations={case_df['accelerated_discharge_iterations_mean'].mean():.6f}",
                f"mean_charge_iterations={case_df['accelerated_charge_iterations_mean'].mean():.6f}",
            ]
        )

    summary_path = resolve_path(Path(config["paths"]["results_dir"]) / "logs" / f"sop_experiment_summary_{experiment_tag}.txt")
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    print("\n".join(summary_lines))


if __name__ == "__main__":
    main()
