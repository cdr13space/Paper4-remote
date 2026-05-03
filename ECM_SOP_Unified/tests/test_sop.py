from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMParameters, ECMState, SecondOrderECM
from src.ecm_model.thermal_model import LumpedThermalModel
from src.sop.sop_solver import SOPSolver
from src.sop.teacher_constraint import TeacherConstraintTable
from src.sop.voltage_constraint import solve_voltage_constraint


def _build_test_model() -> SecondOrderECM:
    return SecondOrderECM(
        ECMParameters(
            r0_ohm=0.0015,
            r1_ohm=0.0012,
            r2_ohm=0.0018,
            c1_f=4500.0,
            c2_f=18000.0,
            capacity_ah=50.0,
        )
    )


def _build_test_ocv_lookup() -> OCVLookupTable:
    soc = np.linspace(0.0, 1.0, 201)
    ocv_v = 3.0 + 1.2 * soc
    return OCVLookupTable.from_dataframe(
        pd.DataFrame(
            {
                "soc": soc,
                "temperature_k": np.full_like(soc, 298.15),
                "ocv_v": ocv_v,
            }
        )
    )


def _legacy_voltage_limit(
    model: SecondOrderECM,
    state: ECMState,
    ocv_lookup: OCVLookupTable,
    dt_s: float,
    horizon_s: float,
    current_limit_a: float,
    voltage_limit_v: float,
    mode: str,
    temperature_k: float = 298.15,
    iterations: int = 40,
) -> float:
    steps = model.horizon_steps(dt_s, horizon_s)
    low, high = 0.0, abs(current_limit_a)

    def is_feasible(magnitude: float) -> bool:
        current_a = magnitude if mode == "discharge" else -magnitude
        test_state = ECMState(soc=state.soc, v1_v=state.v1_v, v2_v=state.v2_v)
        for _ in range(steps):
            ocv_v = ocv_lookup.voltage(test_state.soc, temperature_k)
            terminal_voltage = model.terminal_voltage(test_state, current_a, ocv_v)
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

    return low if mode == "discharge" else -low


def test_voltage_constraint_matches_legacy_bisection() -> None:
    model = _build_test_model()
    ocv_lookup = _build_test_ocv_lookup()
    state = ECMState(soc=0.55, v1_v=0.02, v2_v=0.015)

    legacy_limit = _legacy_voltage_limit(
        model=model,
        state=state,
        ocv_lookup=ocv_lookup,
        dt_s=1.0,
        horizon_s=10.0,
        current_limit_a=300.0,
        voltage_limit_v=2.7,
        mode="discharge",
    )
    new_limit = solve_voltage_constraint(
        model=model,
        state=state,
        ocv_lookup=ocv_lookup,
        dt_s=1.0,
        horizon_s=10.0,
        current_limit_a=300.0,
        voltage_limit_v=2.7,
        mode="discharge",
    )

    assert abs(new_limit.current_a - legacy_limit) < 0.2
    assert new_limit.iterations <= 8
    assert len(new_limit.trace_rows) >= 1


def test_sop_solver_returns_signed_limits_and_confidence_outputs() -> None:
    solver = SOPSolver(
        model=_build_test_model(),
        ocv_lookup=_build_test_ocv_lookup(),
        thermal_model=LumpedThermalModel(
            thermal_capacity_j_per_k=350.0,
            thermal_resistance_k_per_w=1.6,
        ),
    )
    result = solver.solve(
        state=ECMState(soc=0.8, v1_v=0.0, v2_v=0.0),
        temperature_k=298.15,
        dt_s=1.0,
        horizon_s=10.0,
        voltage_min_v=2.7,
        voltage_max_v=4.2,
        discharge_current_limit_a=300.0,
        charge_current_limit_a=-200.0,
        thermal_max_k=323.15,
        ambient_temperature_k=298.15,
        r0_ohm=0.0015,
        r0_std_ohm=5e-5,
    )
    assert result.discharge_current_a >= 0.0
    assert result.charge_current_a <= 0.0
    assert result.discharge_active_constraint in {"voltage", "thermal", "current_limit"}
    assert result.charge_active_constraint in {"voltage", "thermal", "current_limit"}
    assert result.discharge_current_conservative_a is not None
    assert result.discharge_current_aggressive_a is not None
    assert result.charge_current_conservative_a is not None
    assert result.charge_current_aggressive_a is not None
    assert result.discharge_current_conservative_a <= result.discharge_current_a <= result.discharge_current_aggressive_a
    assert result.charge_current_aggressive_a <= result.charge_current_a <= result.charge_current_conservative_a
    assert result.discharge_r0_lower_ohm is not None
    assert result.discharge_r0_upper_ohm is not None
    assert result.discharge_r0_lower_ohm <= result.discharge_r0_nominal_ohm <= result.discharge_r0_upper_ohm
    assert result.discharge_voltage_limit_conservative_a is not None
    assert result.discharge_voltage_limit_aggressive_a is not None
    assert result.discharge_voltage_limit_conservative_a <= result.voltage_limit_discharge_a <= result.discharge_voltage_limit_aggressive_a
    assert len(result.solver_trace_rows) >= 4
    assert len(result.voltage_trace_rows) >= 1


def test_sop_solver_honors_teacher_constraint() -> None:
    teacher_table = TeacherConstraintTable(
        pd.DataFrame(
            [
                {"soc": 0.8, "temperature_k": 298.15, "direction": "discharge", "max_current_a": 12.0},
                {"soc": 0.8, "temperature_k": 298.15, "direction": "charge", "max_current_a": 8.0},
            ]
        )
    )
    solver = SOPSolver(
        model=_build_test_model(),
        ocv_lookup=_build_test_ocv_lookup(),
        teacher_constraint=teacher_table,
    )
    result = solver.solve(
        state=ECMState(soc=0.8, v1_v=0.0, v2_v=0.0),
        temperature_k=298.15,
        dt_s=1.0,
        horizon_s=10.0,
        voltage_min_v=2.7,
        voltage_max_v=4.2,
        discharge_current_limit_a=300.0,
        charge_current_limit_a=-200.0,
        discharge_r0_ohm=0.0015,
        charge_r0_ohm=0.0015,
        discharge_r0_std_ohm=5e-5,
        charge_r0_std_ohm=5e-5,
    )
    assert result.discharge_current_a == 12.0
    assert result.charge_current_a == -8.0
    assert result.discharge_active_constraint == "teacher"
    assert result.charge_active_constraint == "teacher"
