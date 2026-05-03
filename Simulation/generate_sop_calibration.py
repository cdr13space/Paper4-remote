from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

SIMULATION_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SIMULATION_ROOT.parent
ECM_ROOT = REPO_ROOT / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from plot_utils import plot_sop_calibration_curve
from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM


@dataclass
class CalibrationConfig:
    dt_s: float
    horizon_s: float
    temperature_k: float
    soc_points: list[float]
    current_limit_a: float
    voltage_min_v: float
    voltage_max_v: float
    soc_min: float
    soc_max: float


@dataclass
class CandidateResult:
    feasible: bool
    trace_df: pd.DataFrame
    average_power_w: float
    terminal_voltage_min_v: float
    terminal_voltage_max_v: float
    final_soc: float


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate offline SOP calibration tables and curves.")
    parser.add_argument("--params-file", default="data/RC_params_new.xlsx")
    parser.add_argument("--params-sheet", default="Sheet1")
    parser.add_argument("--ocv-file", default="data/OCV_Loop_Redo.xlsx")
    parser.add_argument("--ocv-discharge-sheet", default="100-0")
    parser.add_argument("--ocv-charge-sheet", default="0-100")
    parser.add_argument("--horizon-s", type=float, default=10.0)
    parser.add_argument("--dt-s", type=float, default=1.0)
    parser.add_argument("--temperature-k", type=float, default=298.15)
    parser.add_argument("--capacity-ah", type=float, default=5.0)
    parser.add_argument("--c-rate-limit", type=float, default=3.0)
    parser.add_argument("--voltage-min-v", type=float, default=2.0)
    parser.add_argument("--voltage-max-v", type=float, default=3.65)
    parser.add_argument("--soc-points", default="0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9")
    parser.add_argument("--output-dir", default="sop_calibration")
    return parser.parse_args()


def _parse_soc_points(raw: str) -> list[float]:
    values = [float(item.strip()) for item in raw.split(",") if item.strip()]
    if not values:
        raise ValueError("At least one SOC point is required.")
    return values


def _simulate_constant_current(
    initial_soc: float,
    current_a: float,
    cfg: CalibrationConfig,
    capacity_ah: float,
    parameter_lookup: ECMParameterLookupTable,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
) -> CandidateResult:
    steps = max(1, int(math.ceil(cfg.horizon_s / cfg.dt_s)))
    state = ECMState(soc=float(initial_soc), v1_v=0.0, v2_v=0.0)
    rows: list[dict[str, float | str]] = []
    feasible = True

    for step_idx in range(steps):
        params = parameter_lookup.parameters(
            soc=state.soc,
            capacity_ah=capacity_ah,
            coulombic_efficiency=1.0,
            current_a=current_a,
        )
        model = SecondOrderECM(params)
        ocv_lookup = ocv_discharge if current_a >= 0.0 else ocv_charge
        ocv_v = ocv_lookup.voltage(state.soc, temperature_k=cfg.temperature_k)
        terminal_voltage_v = model.terminal_voltage(state, current_a=current_a, ocv_v=ocv_v)
        next_state = model.step(state, current_a=current_a, dt_s=cfg.dt_s)
        avg_power_w = current_a * terminal_voltage_v

        row = {
            "soc_init": float(initial_soc),
            "direction": "discharge" if current_a >= 0.0 else "charge",
            "step_index": step_idx,
            "time_s": float(step_idx * cfg.dt_s),
            "dt_s": float(cfg.dt_s),
            "current_a": float(current_a),
            "soc": float(state.soc),
            "soc_next": float(next_state.soc),
            "ocv_v": float(ocv_v),
            "terminal_voltage_v": float(terminal_voltage_v),
            "instantaneous_power_w": float(avg_power_w),
            "r0_ohm": float(params.r0_ohm),
            "r1_ohm": float(params.r1_ohm),
            "r2_ohm": float(params.r2_ohm),
            "c1_f": float(params.c1_f),
            "c2_f": float(params.c2_f),
            "v1_v": float(state.v1_v),
            "v2_v": float(state.v2_v),
        }
        rows.append(row)

        if terminal_voltage_v < cfg.voltage_min_v - 1e-12 or terminal_voltage_v > cfg.voltage_max_v + 1e-12:
            feasible = False
        if next_state.soc < cfg.soc_min - 1e-12 or next_state.soc > cfg.soc_max + 1e-12:
            feasible = False

        state = next_state

    trace_df = pd.DataFrame(rows)
    return CandidateResult(
        feasible=feasible,
        trace_df=trace_df,
        average_power_w=float(trace_df["instantaneous_power_w"].mean()),
        terminal_voltage_min_v=float(trace_df["terminal_voltage_v"].min()),
        terminal_voltage_max_v=float(trace_df["terminal_voltage_v"].max()),
        final_soc=float(trace_df["soc_next"].iloc[-1]),
    )


def _solve_direction(
    initial_soc: float,
    direction: str,
    cfg: CalibrationConfig,
    capacity_ah: float,
    parameter_lookup: ECMParameterLookupTable,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
    iterations: int = 30,
) -> tuple[float, CandidateResult]:
    low = 0.0
    high = cfg.current_limit_a
    best_magnitude = 0.0
    best_result = _simulate_constant_current(
        initial_soc=initial_soc,
        current_a=0.0,
        cfg=cfg,
        capacity_ah=capacity_ah,
        parameter_lookup=parameter_lookup,
        ocv_charge=ocv_charge,
        ocv_discharge=ocv_discharge,
    )

    sign = 1.0 if direction == "discharge" else -1.0
    for _ in range(iterations):
        midpoint = 0.5 * (low + high)
        trial_result = _simulate_constant_current(
            initial_soc=initial_soc,
            current_a=sign * midpoint,
            cfg=cfg,
            capacity_ah=capacity_ah,
            parameter_lookup=parameter_lookup,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )
        if trial_result.feasible:
            low = midpoint
            best_magnitude = midpoint
            best_result = trial_result
        else:
            high = midpoint

    return sign * best_magnitude, best_result


def main() -> None:
    args = parse_args()
    soc_points = _parse_soc_points(args.soc_points)
    capacity_ah = float(args.capacity_ah)
    current_limit_a = abs(float(args.c_rate_limit) * capacity_ah)

    cfg = CalibrationConfig(
        dt_s=float(args.dt_s),
        horizon_s=float(args.horizon_s),
        temperature_k=float(args.temperature_k),
        soc_points=soc_points,
        current_limit_a=current_limit_a,
        voltage_min_v=float(args.voltage_min_v),
        voltage_max_v=float(args.voltage_max_v),
        soc_min=0.0,
        soc_max=1.0,
    )

    params_file = SIMULATION_ROOT / args.params_file
    ocv_file = SIMULATION_ROOT / args.ocv_file
    parameter_lookup = ECMParameterLookupTable.from_file(params_file, sheet_name=args.params_sheet)
    ocv_discharge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_discharge_sheet)
    ocv_charge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_charge_sheet)

    output_root = SIMULATION_ROOT / args.output_dir
    table_dir = output_root / "tables"
    figure_dir = output_root / "figures"
    table_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)

    summary_rows: list[dict[str, float]] = []
    trace_frames: list[pd.DataFrame] = []

    for soc in cfg.soc_points:
        discharge_current_a, discharge_result = _solve_direction(
            initial_soc=soc,
            direction="discharge",
            cfg=cfg,
            capacity_ah=capacity_ah,
            parameter_lookup=parameter_lookup,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )
        charge_current_a, charge_result = _solve_direction(
            initial_soc=soc,
            direction="charge",
            cfg=cfg,
            capacity_ah=capacity_ah,
            parameter_lookup=parameter_lookup,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )

        discharge_trace = discharge_result.trace_df.copy()
        discharge_trace["selected_current_a"] = float(discharge_current_a)
        charge_trace = charge_result.trace_df.copy()
        charge_trace["selected_current_a"] = float(charge_current_a)
        trace_frames.extend([discharge_trace, charge_trace])

        summary_rows.append(
            {
                "soc": float(soc),
                "i_discharge_sop_ref_a": float(discharge_current_a),
                "i_charge_sop_ref_a": float(charge_current_a),
                "i_discharge_sop_ref_abs_a": abs(float(discharge_current_a)),
                "i_charge_sop_ref_abs_a": abs(float(charge_current_a)),
                "sop_ref_discharge_w": float(discharge_result.average_power_w),
                "sop_ref_charge_w": float(charge_result.average_power_w),
                "sop_ref_charge_abs_w": abs(float(charge_result.average_power_w)),
                "discharge_voltage_min_v": float(discharge_result.terminal_voltage_min_v),
                "discharge_voltage_max_v": float(discharge_result.terminal_voltage_max_v),
                "charge_voltage_min_v": float(charge_result.terminal_voltage_min_v),
                "charge_voltage_max_v": float(charge_result.terminal_voltage_max_v),
                "discharge_final_soc": float(discharge_result.final_soc),
                "charge_final_soc": float(charge_result.final_soc),
                "horizon_s": float(cfg.horizon_s),
                "current_limit_a": float(cfg.current_limit_a),
                "voltage_min_v": float(cfg.voltage_min_v),
                "voltage_max_v": float(cfg.voltage_max_v),
            }
        )

    summary_df = pd.DataFrame(summary_rows).sort_values("soc").reset_index(drop=True)
    trace_df = pd.concat(trace_frames, ignore_index=True)

    summary_path = table_dir / "sop_calibration_summary.csv"
    trace_path = table_dir / "sop_calibration_trace.csv"
    summary_df.to_csv(summary_path, index=False)
    trace_df.to_csv(trace_path, index=False)

    curve_path = figure_dir / "sop_calibration_curve.png"
    plot_sop_calibration_curve(
        csv_path=summary_path,
        output_path=curve_path,
        title=(
            f"SOP Calibration Curve (10 s, Imax=±{cfg.current_limit_a:.1f} A, "
            f"V=[{cfg.voltage_min_v:.2f}, {cfg.voltage_max_v:.2f}] V)"
        ),
    )

    print(f"Saved summary to: {summary_path}")
    print(f"Saved trace to: {trace_path}")
    print(f"Saved SOP curve to: {curve_path}")


if __name__ == "__main__":
    main()
