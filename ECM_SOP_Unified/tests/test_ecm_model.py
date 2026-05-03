from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ecm_model.second_order_ecm import ECMParameters, ECMState, SecondOrderECM


def test_ecm_step_reduces_soc_under_discharge() -> None:
    params = ECMParameters(
        r0_ohm=0.0015,
        r1_ohm=0.0012,
        r2_ohm=0.0018,
        c1_f=4500.0,
        c2_f=18000.0,
        capacity_ah=50.0,
    )
    model = SecondOrderECM(params)
    state = ECMState(soc=0.8, v1_v=0.0, v2_v=0.0)
    next_state = model.step(state, current_a=50.0, dt_s=1.0)
    assert next_state.soc < state.soc


def test_constant_current_closed_form_matches_iterated_step() -> None:
    params = ECMParameters(
        r0_ohm=0.0015,
        r1_ohm=0.0012,
        r2_ohm=0.0018,
        c1_f=4500.0,
        c2_f=18000.0,
        capacity_ah=50.0,
    )
    model = SecondOrderECM(params)
    initial_state = ECMState(soc=0.82, v1_v=0.012, v2_v=0.018)
    current_a = 65.0
    dt_s = 1.0
    horizon_s = 10.0

    stepped_state = initial_state
    for _ in range(model.horizon_steps(dt_s, horizon_s)):
        stepped_state = model.step(stepped_state, current_a=current_a, dt_s=dt_s)

    closed_form_state = model.state_after_constant_current(initial_state, current_a=current_a, dt_s=dt_s, horizon_s=horizon_s)
    assert abs(closed_form_state.soc - stepped_state.soc) < 1e-12
    assert abs(closed_form_state.v1_v - stepped_state.v1_v) < 1e-12
    assert abs(closed_form_state.v2_v - stepped_state.v2_v) < 1e-12
