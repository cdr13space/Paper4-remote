from __future__ import annotations

import math
from dataclasses import dataclass

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM
from src.utils.math_utils import clamp


@dataclass
class VoltageConstraintEvaluation:
    current_a: float
    terminal_voltage_v: float
    margin_v: float
    effective_resistance_ohm: float
    feasible: bool


@dataclass
class VoltageConstraintResult:
    current_a: float
    terminal_voltage_v: float
    margin_v: float
    effective_resistance_ohm: float
    iterations: int
    trace_rows: tuple[dict[str, object], ...] = ()


def _current_from_mode(magnitude_a: float, mode: str) -> float:
    if mode == "discharge":
        return magnitude_a
    if mode == "charge":
        return -magnitude_a
    raise ValueError("mode must be 'charge' or 'discharge'")


def evaluate_voltage_constraint(
    model: SecondOrderECM,
    state: ECMState,
    ocv_lookup: OCVLookupTable,
    dt_s: float,
    horizon_s: float,
    voltage_limit_v: float,
    mode: str,
    magnitude_a: float,
    temperature_k: float = 298.15,
    r0_override_ohm: float | None = None,
) -> VoltageConstraintEvaluation:
    current_a = _current_from_mode(max(magnitude_a, 0.0), mode)
    future_state = model.state_after_constant_current(state, current_a, dt_s, horizon_s)
    ocv_v = ocv_lookup.voltage(future_state.soc, temperature_k)
    terminal_voltage_v = model.terminal_voltage(future_state, current_a, ocv_v, r0_override_ohm=r0_override_ohm)
    margin_v = terminal_voltage_v - voltage_limit_v if mode == "discharge" else voltage_limit_v - terminal_voltage_v
    ocv_slope = ocv_lookup.slope(future_state.soc, temperature_k)
    effective_resistance = model.effective_resistance(
        ocv_slope,
        dt_s,
        horizon_s,
        r0_override_ohm=r0_override_ohm,
    )
    return VoltageConstraintEvaluation(
        current_a=current_a,
        terminal_voltage_v=terminal_voltage_v,
        margin_v=float(margin_v),
        effective_resistance_ohm=max(float(effective_resistance), 1e-12),
        feasible=margin_v >= 0.0,
    )


def solve_voltage_constraint(
    model: SecondOrderECM,
    state: ECMState,
    ocv_lookup: OCVLookupTable,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    voltage_limit_v: float,
    mode: str,
    temperature_k: float = 298.15,
    iterations: int = 8,
    current_tolerance_a: float = 1e-2,
    voltage_tolerance_v: float = 1e-4,
    initial_guess_a: float | None = None,
    r0_override_ohm: float | None = None,
) -> VoltageConstraintResult:
    max_magnitude = max(abs(current_limit_a), 0.0)
    trace_rows: list[dict[str, object]] = []

    def append_endpoint_trace(
        *,
        label: str,
        magnitude_a: float,
        evaluation: VoltageConstraintEvaluation,
    ) -> None:
        trace_rows.append(
            {
                "iteration": 0,
                "guess_magnitude_a": magnitude_a,
                "current_a": evaluation.current_a,
                "bracket_low_before_a": 0.0,
                "bracket_high_before_a": max_magnitude,
                "bracket_low_after_a": 0.0,
                "bracket_high_after_a": max_magnitude,
                "terminal_voltage_v": evaluation.terminal_voltage_v,
                "margin_v": evaluation.margin_v,
                "effective_resistance_ohm": evaluation.effective_resistance_ohm,
                "feasible": evaluation.feasible,
                "step_type": label,
                "next_guess_magnitude_a": magnitude_a,
            }
        )

    if max_magnitude <= 0.0:
        evaluation = evaluate_voltage_constraint(
            model=model,
            state=state,
            ocv_lookup=ocv_lookup,
            dt_s=dt_s,
            horizon_s=horizon_s,
            voltage_limit_v=voltage_limit_v,
            mode=mode,
            magnitude_a=0.0,
            temperature_k=temperature_k,
            r0_override_ohm=r0_override_ohm,
        )
        append_endpoint_trace(label="zero_limit", magnitude_a=0.0, evaluation=evaluation)
        return VoltageConstraintResult(
            current_a=evaluation.current_a,
            terminal_voltage_v=evaluation.terminal_voltage_v,
            margin_v=evaluation.margin_v,
            effective_resistance_ohm=evaluation.effective_resistance_ohm,
            iterations=0,
            trace_rows=tuple(trace_rows),
        )

    low = 0.0
    high = max_magnitude
    low_eval = evaluate_voltage_constraint(
        model=model,
        state=state,
        ocv_lookup=ocv_lookup,
        dt_s=dt_s,
        horizon_s=horizon_s,
        voltage_limit_v=voltage_limit_v,
        mode=mode,
        magnitude_a=low,
        temperature_k=temperature_k,
        r0_override_ohm=r0_override_ohm,
    )
    if not low_eval.feasible:
        append_endpoint_trace(label="lower_bound_infeasible", magnitude_a=low, evaluation=low_eval)
        return VoltageConstraintResult(
            current_a=low_eval.current_a,
            terminal_voltage_v=low_eval.terminal_voltage_v,
            margin_v=low_eval.margin_v,
            effective_resistance_ohm=low_eval.effective_resistance_ohm,
            iterations=0,
            trace_rows=tuple(trace_rows),
        )

    high_eval = evaluate_voltage_constraint(
        model=model,
        state=state,
        ocv_lookup=ocv_lookup,
        dt_s=dt_s,
        horizon_s=horizon_s,
        voltage_limit_v=voltage_limit_v,
        mode=mode,
        magnitude_a=high,
        temperature_k=temperature_k,
        r0_override_ohm=r0_override_ohm,
    )
    if high_eval.feasible:
        append_endpoint_trace(label="upper_bound_feasible", magnitude_a=high, evaluation=high_eval)
        return VoltageConstraintResult(
            current_a=high_eval.current_a,
            terminal_voltage_v=high_eval.terminal_voltage_v,
            margin_v=high_eval.margin_v,
            effective_resistance_ohm=high_eval.effective_resistance_ohm,
            iterations=0,
            trace_rows=tuple(trace_rows),
        )

    guess_magnitude = 0.5 * (low + high)
    if initial_guess_a is not None and math.isfinite(initial_guess_a):
        guess_magnitude = clamp(abs(initial_guess_a), low, high)

    best_eval = low_eval
    best_iteration = 0
    for iteration in range(1, iterations + 1):
        low_before = low
        high_before = high
        evaluation = evaluate_voltage_constraint(
            model=model,
            state=state,
            ocv_lookup=ocv_lookup,
            dt_s=dt_s,
            horizon_s=horizon_s,
            voltage_limit_v=voltage_limit_v,
            mode=mode,
            magnitude_a=guess_magnitude,
            temperature_k=temperature_k,
            r0_override_ohm=r0_override_ohm,
        )
        if evaluation.feasible:
            low = guess_magnitude
            best_eval = evaluation
            best_iteration = iteration
        else:
            high = guess_magnitude

        if abs(evaluation.margin_v) <= voltage_tolerance_v or (high - low) <= current_tolerance_a:
            trace_rows.append(
                {
                    "iteration": iteration,
                    "guess_magnitude_a": guess_magnitude,
                    "current_a": evaluation.current_a,
                    "bracket_low_before_a": low_before,
                    "bracket_high_before_a": high_before,
                    "bracket_low_after_a": low,
                    "bracket_high_after_a": high,
                    "terminal_voltage_v": evaluation.terminal_voltage_v,
                    "margin_v": evaluation.margin_v,
                    "effective_resistance_ohm": evaluation.effective_resistance_ohm,
                    "feasible": evaluation.feasible,
                    "step_type": "converged",
                    "next_guess_magnitude_a": guess_magnitude,
                }
            )
            final_eval = evaluation if evaluation.feasible else best_eval
            return VoltageConstraintResult(
                current_a=final_eval.current_a,
                terminal_voltage_v=final_eval.terminal_voltage_v,
                margin_v=final_eval.margin_v,
                effective_resistance_ohm=final_eval.effective_resistance_ohm,
                iterations=iteration if final_eval is evaluation else best_iteration,
                trace_rows=tuple(trace_rows),
            )

        candidate = guess_magnitude + evaluation.margin_v / evaluation.effective_resistance_ohm
        step_type = "newton"
        if not math.isfinite(candidate) or candidate <= low or candidate >= high:
            candidate = 0.5 * (low + high)
            step_type = "bisection"
        trace_rows.append(
            {
                "iteration": iteration,
                "guess_magnitude_a": guess_magnitude,
                "current_a": evaluation.current_a,
                "bracket_low_before_a": low_before,
                "bracket_high_before_a": high_before,
                "bracket_low_after_a": low,
                "bracket_high_after_a": high,
                "terminal_voltage_v": evaluation.terminal_voltage_v,
                "margin_v": evaluation.margin_v,
                "effective_resistance_ohm": evaluation.effective_resistance_ohm,
                "feasible": evaluation.feasible,
                "step_type": step_type,
                "next_guess_magnitude_a": candidate,
            }
        )
        guess_magnitude = candidate

    return VoltageConstraintResult(
        current_a=best_eval.current_a,
        terminal_voltage_v=best_eval.terminal_voltage_v,
        margin_v=best_eval.margin_v,
        effective_resistance_ohm=best_eval.effective_resistance_ohm,
        iterations=best_iteration,
        trace_rows=tuple(trace_rows),
    )


def max_voltage_feasible_current(
    model: SecondOrderECM,
    state: ECMState,
    ocv_lookup: OCVLookupTable,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    voltage_limit_v: float,
    mode: str,
    temperature_k: float = 298.15,
    iterations: int = 8,
    current_tolerance_a: float = 1e-2,
    voltage_tolerance_v: float = 1e-4,
    initial_guess_a: float | None = None,
) -> float:
    return solve_voltage_constraint(
        model=model,
        state=state,
        ocv_lookup=ocv_lookup,
        dt_s=dt_s,
        horizon_s=horizon_s,
        current_limit_a=current_limit_a,
        voltage_limit_v=voltage_limit_v,
        mode=mode,
        temperature_k=temperature_k,
        iterations=iterations,
        current_tolerance_a=current_tolerance_a,
        voltage_tolerance_v=voltage_tolerance_v,
        initial_guess_a=initial_guess_a,
    ).current_a
