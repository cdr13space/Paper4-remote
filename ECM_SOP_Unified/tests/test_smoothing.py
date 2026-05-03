from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ecm_model.second_order_ecm import ECMState
from src.utils.smoothing import EngineeringStateSmoother, SafeSOPTrajectorySmoother


def test_state_smoother_reduces_soc_spike_and_stays_bounded() -> None:
    smoother = EngineeringStateSmoother(
        capacity_ah=5.0,
        coulombic_efficiency=1.0,
        soc_window=5,
        soc_alpha=0.4,
        soc_base_max_step=0.001,
        soc_current_gain=8.0,
        polarization_window=3,
        polarization_alpha=0.5,
        polarization_max_step_v=0.03,
    )
    sequence = [0.80, 0.801, 0.802, 0.92, 0.803]
    outputs = [
        smoother.update(ECMState(soc=value, v1_v=0.0, v2_v=0.0), current_a=2.0, dt_s=1.0).state.soc
        for value in sequence
    ]
    assert all(0.0 <= value <= 1.0 for value in outputs)
    assert outputs[3] < sequence[3]
    assert abs(outputs[-1] - 0.803) < abs(sequence[3] - 0.803)


def test_state_smoother_stays_close_on_nominal_trajectory_and_sign_change() -> None:
    smoother = EngineeringStateSmoother(
        capacity_ah=5.0,
        coulombic_efficiency=1.0,
        soc_window=5,
        soc_alpha=0.6,
        soc_base_max_step=0.00015,
        soc_current_gain=1.5,
        polarization_window=5,
        polarization_alpha=0.45,
        polarization_max_step_v=0.03,
    )
    states = [
        ECMState(soc=0.6000, v1_v=0.020, v2_v=-0.020),
        ECMState(soc=0.5998, v1_v=0.019, v2_v=-0.010),
        ECMState(soc=0.5995, v1_v=0.018, v2_v=0.002),
        ECMState(soc=0.5991, v1_v=0.017, v2_v=0.006),
    ]
    outputs = [smoother.update(state, current_a=2.0, dt_s=1.0).state for state in states]
    assert max(abs(output.soc - state.soc) for output, state in zip(outputs, states)) < 5e-4
    assert outputs[-1].v2_v > 0.0


def test_sop_smoother_never_exceeds_raw_safe_limit() -> None:
    smoother = SafeSOPTrajectorySmoother(
        window=3,
        alpha=0.5,
        base_max_step_a=0.5,
        max_step_per_second_a=0.02,
    )
    raw_discharge = [20.0, 20.0, 8.0]
    raw_charge = [-6.0, -6.0, -2.0]
    outputs = [
        smoother.update(discharge_current_a=d, charge_current_a=c, ocv_v=4.0, dt_s=1.0)
        for d, c in zip(raw_discharge, raw_charge)
    ]
    assert all(output.discharge_current_a <= raw for output, raw in zip(outputs, raw_discharge))
    assert all(output.charge_current_a >= raw for output, raw in zip(outputs, raw_charge))
    assert outputs[-1].discharge_current_a == 8.0
    assert outputs[-1].charge_current_a == -2.0
