from __future__ import annotations

import math
from dataclasses import dataclass

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMState, SecondOrderECM
from src.ecm_model.thermal_model import LumpedThermalModel
from src.sop.teacher_constraint import TeacherConstraintTable
from src.sop.thermal_constraint import ThermalConstraintResult, solve_thermal_constraint
from src.sop.voltage_constraint import evaluate_voltage_constraint, solve_voltage_constraint
from src.utils.math_utils import clamp, safe_exp_decay


@dataclass
class SOPWarmStart:
    previous_state: ECMState
    previous_temperature_k: float
    previous_discharge_current_a: float
    previous_charge_current_a: float


@dataclass
class WarmStartDecision:
    initial_guess_a: float | None
    iterations: int
    strategy: str
    predicted_current_a: float | None = None
    residual_v: float | None = None


@dataclass
class SOPResult:
    discharge_current_a: float
    charge_current_a: float
    discharge_power_w: float
    charge_power_w: float
    voltage_limit_discharge_a: float
    voltage_limit_charge_a: float
    thermal_limit_discharge_a: float | None
    thermal_limit_charge_a: float | None
    teacher_limit_discharge_a: float | None
    teacher_limit_charge_a: float | None
    discharge_active_constraint: str
    charge_active_constraint: str
    discharge_iterations: int
    charge_iterations: int
    discharge_current_conservative_a: float | None = None
    discharge_current_aggressive_a: float | None = None
    charge_current_conservative_a: float | None = None
    charge_current_aggressive_a: float | None = None
    discharge_power_conservative_w: float | None = None
    discharge_power_aggressive_w: float | None = None
    charge_power_conservative_w: float | None = None
    charge_power_aggressive_w: float | None = None
    discharge_r0_nominal_ohm: float | None = None
    charge_r0_nominal_ohm: float | None = None
    discharge_r0_std_ohm: float | None = None
    charge_r0_std_ohm: float | None = None
    discharge_r0_lower_ohm: float | None = None
    discharge_r0_upper_ohm: float | None = None
    charge_r0_lower_ohm: float | None = None
    charge_r0_upper_ohm: float | None = None
    discharge_voltage_limit_conservative_a: float | None = None
    discharge_voltage_limit_aggressive_a: float | None = None
    charge_voltage_limit_conservative_a: float | None = None
    charge_voltage_limit_aggressive_a: float | None = None
    solver_trace_rows: tuple[dict[str, object], ...] = ()
    voltage_trace_rows: tuple[dict[str, object], ...] = ()


class SOPSolver:
    def __init__(
        self,
        model: SecondOrderECM,
        ocv_lookup: OCVLookupTable,
        thermal_model: LumpedThermalModel | None = None,
        teacher_constraint: TeacherConstraintTable | None = None,
        predictor_loose_v: float = 0.05,
        predictor_strict_v: float = 0.5,
    ) -> None:
        self.model = model
        self.ocv_lookup = ocv_lookup
        self.thermal_model = thermal_model
        self.teacher_constraint = teacher_constraint
        self.predictor_loose_v = predictor_loose_v
        self.predictor_strict_v = predictor_strict_v

    def _predict_current(
        self,
        state: ECMState,
        temperature_k: float,
        dt_s: float,
        horizon_s: float,
        previous_state: ECMState,
        previous_current_a: float,
        r0_override_ohm: float | None = None,
    ) -> float | None:
        if not math.isfinite(previous_current_a):
            return None
        duration_s = self.model.horizon_duration(dt_s, horizon_s)
        alpha1 = safe_exp_decay(duration_s, self.model.tau1_s)
        alpha2 = safe_exp_decay(duration_s, self.model.tau2_s)
        previous_future_state = self.model.state_after_constant_current(previous_state, previous_current_a, dt_s, horizon_s)
        ocv_slope = self.ocv_lookup.slope(previous_future_state.soc, temperature_k)
        effective_resistance = max(
            self.model.effective_resistance(ocv_slope, dt_s, horizon_s, r0_override_ohm=r0_override_ohm),
            1e-12,
        )
        delta_soc = state.soc - previous_state.soc
        delta_v1 = state.v1_v - previous_state.v1_v
        delta_v2 = state.v2_v - previous_state.v2_v
        correction = (ocv_slope * delta_soc - alpha1 * delta_v1 - alpha2 * delta_v2) / effective_resistance
        return float(previous_current_a + correction)

    def _warm_start_guess(
        self,
        state: ECMState,
        temperature_k: float,
        dt_s: float,
        horizon_s: float,
        voltage_limit_v: float,
        current_limit_a: float,
        mode: str,
        warm_start: SOPWarmStart | None,
        r0_override_ohm: float | None = None,
    ) -> WarmStartDecision:
        if warm_start is None:
            return WarmStartDecision(initial_guess_a=None, iterations=8, strategy="disabled")

        previous_current_a = (
            warm_start.previous_discharge_current_a if mode == "discharge" else warm_start.previous_charge_current_a
        )
        predicted_current_a = self._predict_current(
            state=state,
            temperature_k=temperature_k,
            dt_s=dt_s,
            horizon_s=horizon_s,
            previous_state=warm_start.previous_state,
            previous_current_a=previous_current_a,
            r0_override_ohm=r0_override_ohm,
        )
        if predicted_current_a is None:
            return WarmStartDecision(initial_guess_a=None, iterations=8, strategy="prediction_unavailable")

        sign = 1.0 if mode == "discharge" else -1.0
        clipped_guess = sign * clamp(abs(predicted_current_a), 0.0, abs(current_limit_a))
        predicted_eval = evaluate_voltage_constraint(
            model=self.model,
            state=state,
            ocv_lookup=self.ocv_lookup,
            dt_s=dt_s,
            horizon_s=horizon_s,
            voltage_limit_v=voltage_limit_v,
            mode=mode,
            magnitude_a=abs(clipped_guess),
            temperature_k=temperature_k,
            r0_override_ohm=r0_override_ohm,
        )
        residual_v = abs(predicted_eval.margin_v)
        if residual_v > self.predictor_strict_v:
            return WarmStartDecision(
                initial_guess_a=None,
                iterations=8,
                strategy="rejected_large_residual",
                predicted_current_a=clipped_guess,
                residual_v=residual_v,
            )
        if residual_v <= self.predictor_loose_v:
            return WarmStartDecision(
                initial_guess_a=clipped_guess,
                iterations=2,
                strategy="accepted_fast",
                predicted_current_a=clipped_guess,
                residual_v=residual_v,
            )
        return WarmStartDecision(
            initial_guess_a=clipped_guess,
            iterations=8,
            strategy="accepted_full",
            predicted_current_a=clipped_guess,
            residual_v=residual_v,
        )

    @staticmethod
    def _discharge_active_constraint(candidates: dict[str, float]) -> str:
        return min(candidates, key=candidates.get)

    @staticmethod
    def _charge_active_constraint(candidates: dict[str, float]) -> str:
        return max(candidates, key=candidates.get)

    @staticmethod
    def _resolve_r0_band(
        r0_nominal_ohm: float | None,
        r0_std_ohm: float | None,
        z_score: float,
    ) -> tuple[float | None, float | None]:
        if r0_nominal_ohm is None or not math.isfinite(r0_nominal_ohm):
            return None, None
        if r0_std_ohm is None or not math.isfinite(r0_std_ohm) or r0_std_ohm <= 0.0:
            return float(r0_nominal_ohm), float(r0_nominal_ohm)
        band = z_score * float(r0_std_ohm)
        lower = max(0.0, float(r0_nominal_ohm) - band)
        upper = float(r0_nominal_ohm) + band
        return lower, upper

    def solve(
        self,
        state: ECMState,
        temperature_k: float,
        dt_s: float,
        horizon_s: float,
        voltage_min_v: float,
        voltage_max_v: float,
        discharge_current_limit_a: float,
        charge_current_limit_a: float,
        thermal_max_k: float | None = None,
        ambient_temperature_k: float | None = None,
        warm_start: SOPWarmStart | None = None,
        r0_ohm: float | None = None,
        r0_std_ohm: float | None = None,
        discharge_r0_ohm: float | None = None,
        charge_r0_ohm: float | None = None,
        discharge_r0_std_ohm: float | None = None,
        charge_r0_std_ohm: float | None = None,
        confidence_z_score: float = 1.96,
    ) -> SOPResult:
        solver_trace_rows: list[dict[str, object]] = []
        voltage_trace_rows: list[dict[str, object]] = []
        discharge_current_limit_a = abs(discharge_current_limit_a)
        charge_current_limit_a = -abs(charge_current_limit_a)
        discharge_r0_ohm = discharge_r0_ohm if discharge_r0_ohm is not None else r0_ohm
        charge_r0_ohm = charge_r0_ohm if charge_r0_ohm is not None else r0_ohm
        discharge_r0_std_ohm = discharge_r0_std_ohm if discharge_r0_std_ohm is not None else r0_std_ohm
        charge_r0_std_ohm = charge_r0_std_ohm if charge_r0_std_ohm is not None else r0_std_ohm
        discharge_r0_nominal_ohm = self.model.params.r0_ohm if discharge_r0_ohm is None else float(discharge_r0_ohm)
        charge_r0_nominal_ohm = self.model.params.r0_ohm if charge_r0_ohm is None else float(charge_r0_ohm)

        discharge_warm_start = self._warm_start_guess(
            state=state,
            temperature_k=temperature_k,
            dt_s=dt_s,
            horizon_s=horizon_s,
            voltage_limit_v=voltage_min_v,
            current_limit_a=discharge_current_limit_a,
            mode="discharge",
            warm_start=warm_start,
            r0_override_ohm=discharge_r0_nominal_ohm,
        )
        charge_warm_start = self._warm_start_guess(
            state=state,
            temperature_k=temperature_k,
            dt_s=dt_s,
            horizon_s=horizon_s,
            voltage_limit_v=voltage_max_v,
            current_limit_a=charge_current_limit_a,
            mode="charge",
            warm_start=warm_start,
            r0_override_ohm=charge_r0_nominal_ohm,
        )
        solver_trace_rows.extend(
            [
                {
                    "direction": "discharge",
                    "trace_stage": "warm_start",
                    "strategy": discharge_warm_start.strategy,
                    "initial_guess_a": discharge_warm_start.initial_guess_a,
                    "predicted_current_a": discharge_warm_start.predicted_current_a,
                    "residual_v": discharge_warm_start.residual_v,
                    "iteration_budget": discharge_warm_start.iterations,
                },
                {
                    "direction": "charge",
                    "trace_stage": "warm_start",
                    "strategy": charge_warm_start.strategy,
                    "initial_guess_a": charge_warm_start.initial_guess_a,
                    "predicted_current_a": charge_warm_start.predicted_current_a,
                    "residual_v": charge_warm_start.residual_v,
                    "iteration_budget": charge_warm_start.iterations,
                },
            ]
        )

        voltage_discharge_result = solve_voltage_constraint(
            model=self.model,
            state=state,
            ocv_lookup=self.ocv_lookup,
            dt_s=dt_s,
            horizon_s=horizon_s,
            current_limit_a=discharge_current_limit_a,
            voltage_limit_v=voltage_min_v,
            mode="discharge",
            temperature_k=temperature_k,
            iterations=discharge_warm_start.iterations,
            initial_guess_a=discharge_warm_start.initial_guess_a,
            r0_override_ohm=discharge_r0_nominal_ohm,
        )
        voltage_charge_result = solve_voltage_constraint(
            model=self.model,
            state=state,
            ocv_lookup=self.ocv_lookup,
            dt_s=dt_s,
            horizon_s=horizon_s,
            current_limit_a=abs(charge_current_limit_a),
            voltage_limit_v=voltage_max_v,
            mode="charge",
            temperature_k=temperature_k,
            iterations=charge_warm_start.iterations,
            initial_guess_a=charge_warm_start.initial_guess_a,
            r0_override_ohm=charge_r0_nominal_ohm,
        )
        voltage_trace_rows.extend(
            {"direction": "discharge", **row} for row in voltage_discharge_result.trace_rows
        )
        voltage_trace_rows.extend(
            {"direction": "charge", **row} for row in voltage_charge_result.trace_rows
        )

        thermal_discharge_result: ThermalConstraintResult | None = None
        thermal_charge_result: ThermalConstraintResult | None = None
        if self.thermal_model is not None and thermal_max_k is not None and ambient_temperature_k is not None:
            resistance = self.model.params.r0_ohm + self.model.params.r1_ohm + self.model.params.r2_ohm
            thermal_discharge_result = solve_thermal_constraint(
                thermal_model=self.thermal_model,
                initial_temperature_k=temperature_k,
                ambient_temperature_k=ambient_temperature_k,
                resistance_ohm=resistance,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=discharge_current_limit_a,
                max_temperature_k=thermal_max_k,
                mode="discharge",
            )
            thermal_charge_result = solve_thermal_constraint(
                thermal_model=self.thermal_model,
                initial_temperature_k=temperature_k,
                ambient_temperature_k=ambient_temperature_k,
                resistance_ohm=resistance,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=abs(charge_current_limit_a),
                max_temperature_k=thermal_max_k,
                mode="charge",
            )

        teacher_discharge = None
        teacher_charge = None
        if self.teacher_constraint is not None:
            teacher_discharge = self.teacher_constraint.lookup_current_limit(state.soc, temperature_k, "discharge")
            teacher_charge = self.teacher_constraint.lookup_current_limit(state.soc, temperature_k, "charge")

        discharge_candidates = {
            "voltage": voltage_discharge_result.current_a,
            "current_limit": discharge_current_limit_a,
        }
        charge_candidates = {
            "voltage": voltage_charge_result.current_a,
            "current_limit": charge_current_limit_a,
        }
        thermal_discharge = None
        thermal_charge = None
        if thermal_discharge_result is not None:
            thermal_discharge = thermal_discharge_result.current_a
            discharge_candidates["thermal"] = thermal_discharge
        if thermal_charge_result is not None:
            thermal_charge = thermal_charge_result.current_a
            charge_candidates["thermal"] = thermal_charge
        if teacher_discharge is not None:
            discharge_candidates["teacher"] = teacher_discharge
        if teacher_charge is not None:
            charge_candidates["teacher"] = teacher_charge

        solver_trace_rows.extend(
            [
                {
                    "direction": "discharge",
                    "trace_stage": "constraint_summary",
                    "voltage_limit_a": voltage_discharge_result.current_a,
                    "voltage_margin_v": voltage_discharge_result.margin_v,
                    "voltage_terminal_v": voltage_discharge_result.terminal_voltage_v,
                    "voltage_effective_resistance_ohm": voltage_discharge_result.effective_resistance_ohm,
                    "thermal_limit_a": thermal_discharge,
                    "thermal_margin_k": None if thermal_discharge_result is None else thermal_discharge_result.margin_k,
                    "thermal_final_temperature_k": None
                    if thermal_discharge_result is None
                    else thermal_discharge_result.final_temperature_k,
                    "teacher_limit_a": teacher_discharge,
                    "current_limit_a": discharge_current_limit_a,
                },
                {
                    "direction": "charge",
                    "trace_stage": "constraint_summary",
                    "voltage_limit_a": voltage_charge_result.current_a,
                    "voltage_margin_v": voltage_charge_result.margin_v,
                    "voltage_terminal_v": voltage_charge_result.terminal_voltage_v,
                    "voltage_effective_resistance_ohm": voltage_charge_result.effective_resistance_ohm,
                    "thermal_limit_a": thermal_charge,
                    "thermal_margin_k": None if thermal_charge_result is None else thermal_charge_result.margin_k,
                    "thermal_final_temperature_k": None
                    if thermal_charge_result is None
                    else thermal_charge_result.final_temperature_k,
                    "teacher_limit_a": teacher_charge,
                    "current_limit_a": charge_current_limit_a,
                },
            ]
        )
        discharge_current = min(discharge_candidates.values())
        charge_current = max(charge_candidates.values())
        discharge_active_constraint = self._discharge_active_constraint(discharge_candidates)
        charge_active_constraint = self._charge_active_constraint(charge_candidates)

        direct_discharge_limit = min(
            value for name, value in discharge_candidates.items() if name != "voltage"
        )
        direct_charge_limit = max(
            value for name, value in charge_candidates.items() if name != "voltage"
        )
        discharge_r0_lower_ohm, discharge_r0_upper_ohm = self._resolve_r0_band(
            r0_nominal_ohm=discharge_r0_nominal_ohm,
            r0_std_ohm=discharge_r0_std_ohm,
            z_score=confidence_z_score,
        )
        charge_r0_lower_ohm, charge_r0_upper_ohm = self._resolve_r0_band(
            r0_nominal_ohm=charge_r0_nominal_ohm,
            r0_std_ohm=charge_r0_std_ohm,
            z_score=confidence_z_score,
        )

        voltage_discharge_conservative_a = None
        voltage_discharge_aggressive_a = None
        if discharge_r0_upper_ohm is not None:
            voltage_discharge_conservative = solve_voltage_constraint(
                model=self.model,
                state=state,
                ocv_lookup=self.ocv_lookup,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=discharge_current_limit_a,
                voltage_limit_v=voltage_min_v,
                mode="discharge",
                temperature_k=temperature_k,
                iterations=discharge_warm_start.iterations,
                initial_guess_a=voltage_discharge_result.current_a,
                r0_override_ohm=discharge_r0_upper_ohm,
            )
            voltage_discharge_conservative_a = voltage_discharge_conservative.current_a
        if discharge_r0_lower_ohm is not None:
            voltage_discharge_aggressive = solve_voltage_constraint(
                model=self.model,
                state=state,
                ocv_lookup=self.ocv_lookup,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=discharge_current_limit_a,
                voltage_limit_v=voltage_min_v,
                mode="discharge",
                temperature_k=temperature_k,
                iterations=discharge_warm_start.iterations,
                initial_guess_a=voltage_discharge_result.current_a,
                r0_override_ohm=discharge_r0_lower_ohm,
            )
            voltage_discharge_aggressive_a = voltage_discharge_aggressive.current_a

        voltage_charge_conservative_a = None
        voltage_charge_aggressive_a = None
        if charge_r0_upper_ohm is not None:
            voltage_charge_conservative = solve_voltage_constraint(
                model=self.model,
                state=state,
                ocv_lookup=self.ocv_lookup,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=abs(charge_current_limit_a),
                voltage_limit_v=voltage_max_v,
                mode="charge",
                temperature_k=temperature_k,
                iterations=charge_warm_start.iterations,
                initial_guess_a=voltage_charge_result.current_a,
                r0_override_ohm=charge_r0_upper_ohm,
            )
            voltage_charge_conservative_a = voltage_charge_conservative.current_a
        if charge_r0_lower_ohm is not None:
            voltage_charge_aggressive = solve_voltage_constraint(
                model=self.model,
                state=state,
                ocv_lookup=self.ocv_lookup,
                dt_s=dt_s,
                horizon_s=horizon_s,
                current_limit_a=abs(charge_current_limit_a),
                voltage_limit_v=voltage_max_v,
                mode="charge",
                temperature_k=temperature_k,
                iterations=charge_warm_start.iterations,
                initial_guess_a=voltage_charge_result.current_a,
                r0_override_ohm=charge_r0_lower_ohm,
            )
            voltage_charge_aggressive_a = voltage_charge_aggressive.current_a

        discharge_conservative = (
            None
            if voltage_discharge_conservative_a is None
            else min(direct_discharge_limit, max(0.0, voltage_discharge_conservative_a))
        )
        discharge_aggressive = (
            None
            if voltage_discharge_aggressive_a is None
            else min(direct_discharge_limit, max(0.0, voltage_discharge_aggressive_a))
        )
        charge_conservative = (
            None
            if voltage_charge_conservative_a is None
            else max(direct_charge_limit, voltage_charge_conservative_a)
        )
        charge_aggressive = (
            None
            if voltage_charge_aggressive_a is None
            else max(direct_charge_limit, voltage_charge_aggressive_a)
        )
        solver_trace_rows.extend(
            [
                {
                    "direction": "discharge",
                    "trace_stage": "final_selection",
                    "selected_current_a": discharge_current,
                    "active_constraint": discharge_active_constraint,
                    "conservative_current_a": discharge_conservative,
                    "aggressive_current_a": discharge_aggressive,
                    "voltage_conservative_current_a": voltage_discharge_conservative_a,
                    "voltage_aggressive_current_a": voltage_discharge_aggressive_a,
                    "r0_nominal_ohm": discharge_r0_nominal_ohm,
                    "r0_lower_ohm": discharge_r0_lower_ohm,
                    "r0_upper_ohm": discharge_r0_upper_ohm,
                    "r0_std_ohm": discharge_r0_std_ohm,
                },
                {
                    "direction": "charge",
                    "trace_stage": "final_selection",
                    "selected_current_a": charge_current,
                    "active_constraint": charge_active_constraint,
                    "conservative_current_a": charge_conservative,
                    "aggressive_current_a": charge_aggressive,
                    "voltage_conservative_current_a": voltage_charge_conservative_a,
                    "voltage_aggressive_current_a": voltage_charge_aggressive_a,
                    "r0_nominal_ohm": charge_r0_nominal_ohm,
                    "r0_lower_ohm": charge_r0_lower_ohm,
                    "r0_upper_ohm": charge_r0_upper_ohm,
                    "r0_std_ohm": charge_r0_std_ohm,
                },
            ]
        )

        ocv_v = self.ocv_lookup.voltage(state.soc, temperature_k)
        return SOPResult(
            discharge_current_a=discharge_current,
            charge_current_a=charge_current,
            discharge_power_w=ocv_v * discharge_current,
            charge_power_w=ocv_v * charge_current,
            voltage_limit_discharge_a=voltage_discharge_result.current_a,
            voltage_limit_charge_a=voltage_charge_result.current_a,
            thermal_limit_discharge_a=thermal_discharge,
            thermal_limit_charge_a=thermal_charge,
            teacher_limit_discharge_a=teacher_discharge,
            teacher_limit_charge_a=teacher_charge,
            discharge_active_constraint=discharge_active_constraint,
            charge_active_constraint=charge_active_constraint,
            discharge_iterations=voltage_discharge_result.iterations,
            charge_iterations=voltage_charge_result.iterations,
            discharge_current_conservative_a=discharge_conservative,
            discharge_current_aggressive_a=discharge_aggressive,
            charge_current_conservative_a=charge_conservative,
            charge_current_aggressive_a=charge_aggressive,
            discharge_power_conservative_w=None if discharge_conservative is None else ocv_v * discharge_conservative,
            discharge_power_aggressive_w=None if discharge_aggressive is None else ocv_v * discharge_aggressive,
            charge_power_conservative_w=None if charge_conservative is None else ocv_v * charge_conservative,
            charge_power_aggressive_w=None if charge_aggressive is None else ocv_v * charge_aggressive,
            discharge_r0_nominal_ohm=discharge_r0_nominal_ohm,
            charge_r0_nominal_ohm=charge_r0_nominal_ohm,
            discharge_r0_std_ohm=discharge_r0_std_ohm,
            charge_r0_std_ohm=charge_r0_std_ohm,
            discharge_r0_lower_ohm=discharge_r0_lower_ohm,
            discharge_r0_upper_ohm=discharge_r0_upper_ohm,
            charge_r0_lower_ohm=charge_r0_lower_ohm,
            charge_r0_upper_ohm=charge_r0_upper_ohm,
            discharge_voltage_limit_conservative_a=voltage_discharge_conservative_a,
            discharge_voltage_limit_aggressive_a=voltage_discharge_aggressive_a,
            charge_voltage_limit_conservative_a=voltage_charge_conservative_a,
            charge_voltage_limit_aggressive_a=voltage_charge_aggressive_a,
            solver_trace_rows=tuple(solver_trace_rows),
            voltage_trace_rows=tuple(voltage_trace_rows),
        )
