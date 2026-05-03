from __future__ import annotations

import math
from dataclasses import dataclass

from src.ecm_model.thermal_model import LumpedThermalModel


@dataclass
class ThermalConstraintEvaluation:
    current_a: float
    final_temperature_k: float
    margin_k: float
    temperature_gain_k_per_a: float
    feasible: bool


@dataclass
class ThermalConstraintResult:
    current_a: float
    final_temperature_k: float
    margin_k: float
    temperature_gain_k_per_a: float
    iterations: int = 0


def _current_from_mode(magnitude_a: float, mode: str) -> float:
    if mode == "discharge":
        return magnitude_a
    if mode == "charge":
        return -magnitude_a
    raise ValueError("mode must be 'charge' or 'discharge'")


def _duration_s(dt_s: float, horizon_s: float) -> float:
    steps = max(1, int(math.ceil(horizon_s / max(dt_s, 1e-12))))
    return steps * dt_s


def evaluate_thermal_constraint(
    thermal_model: LumpedThermalModel,
    initial_temperature_k: float,
    ambient_temperature_k: float,
    resistance_ohm: float,
    dt_s: float,
    horizon_s: float,
    max_temperature_k: float,
    mode: str,
    magnitude_a: float,
) -> ThermalConstraintEvaluation:
    duration_s = _duration_s(dt_s, horizon_s)
    current_a = _current_from_mode(max(magnitude_a, 0.0), mode)
    final_temperature_k = thermal_model.temperature_after_constant_current(
        initial_temperature_k=initial_temperature_k,
        current_a=current_a,
        resistance_ohm=resistance_ohm,
        ambient_k=ambient_temperature_k,
        duration_s=duration_s,
    )
    margin_k = max_temperature_k - final_temperature_k
    temperature_gain = thermal_model.temperature_derivative_wrt_current_magnitude(
        current_magnitude_a=abs(current_a),
        resistance_ohm=resistance_ohm,
        duration_s=duration_s,
    )
    return ThermalConstraintEvaluation(
        current_a=current_a,
        final_temperature_k=final_temperature_k,
        margin_k=float(margin_k),
        temperature_gain_k_per_a=float(temperature_gain),
        feasible=margin_k >= 0.0,
    )


def solve_thermal_constraint(
    thermal_model: LumpedThermalModel,
    initial_temperature_k: float,
    ambient_temperature_k: float,
    resistance_ohm: float,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    max_temperature_k: float,
    mode: str,
) -> ThermalConstraintResult:
    duration_s = _duration_s(dt_s, horizon_s)
    thermal_limit_magnitude = thermal_model.max_constant_current_magnitude(
        initial_temperature_k=initial_temperature_k,
        ambient_k=ambient_temperature_k,
        resistance_ohm=resistance_ohm,
        duration_s=duration_s,
        max_temperature_k=max_temperature_k,
    )
    feasible_magnitude = min(abs(current_limit_a), thermal_limit_magnitude)
    evaluation = evaluate_thermal_constraint(
        thermal_model=thermal_model,
        initial_temperature_k=initial_temperature_k,
        ambient_temperature_k=ambient_temperature_k,
        resistance_ohm=resistance_ohm,
        dt_s=dt_s,
        horizon_s=horizon_s,
        max_temperature_k=max_temperature_k,
        mode=mode,
        magnitude_a=feasible_magnitude,
    )
    return ThermalConstraintResult(
        current_a=evaluation.current_a,
        final_temperature_k=evaluation.final_temperature_k,
        margin_k=evaluation.margin_k,
        temperature_gain_k_per_a=evaluation.temperature_gain_k_per_a,
    )


def max_thermal_feasible_current(
    thermal_model: LumpedThermalModel,
    initial_temperature_k: float,
    ambient_temperature_k: float,
    resistance_ohm: float,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    max_temperature_k: float,
    mode: str,
    iterations: int = 0,
) -> float:
    del iterations
    return solve_thermal_constraint(
        thermal_model=thermal_model,
        initial_temperature_k=initial_temperature_k,
        ambient_temperature_k=ambient_temperature_k,
        resistance_ohm=resistance_ohm,
        dt_s=dt_s,
        horizon_s=horizon_s,
        current_limit_a=current_limit_a,
        max_temperature_k=max_temperature_k,
        mode=mode,
    ).current_a
