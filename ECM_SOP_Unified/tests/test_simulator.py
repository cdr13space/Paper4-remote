from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState
from src.ecm_model.simulator import build_constant_current_profile, simulate_profile


def test_parameter_lookup_normalizes_percent_soc_and_interpolates() -> None:
    lookup = ECMParameterLookupTable.from_dataframe(
        pd.DataFrame(
            {
                "SOC": [100, 50, 0],
                "R0": [0.03, 0.02, 0.01],
                "R1": [0.04, 0.03, 0.02],
                "R2": [0.05, 0.04, 0.03],
                "C1": [1000, 2000, 3000],
                "C2": [4000, 5000, 6000],
            }
        )
    )

    row = lookup.interpolate_row(0.25)
    assert abs(row["r0_ohm"] - 0.015) < 1e-12
    assert abs(row["c2_f"] - 5500.0) < 1e-12


def test_parameter_lookup_uses_discharge_r0_for_all_current_directions() -> None:
    lookup = ECMParameterLookupTable.from_dataframe(
        pd.DataFrame(
            {
                "SOC": [100, 0],
                "R0_dis": [0.012, 0.010],
                "R0_chg": [0.022, 0.020],
                "R1": [0.03, 0.02],
                "R2": [0.04, 0.03],
                "C1": [1000, 2000],
                "C2": [4000, 5000],
            }
        )
    )

    discharge = lookup.parameters(0.5, capacity_ah=2.0, current_a=1.0)
    charge = lookup.parameters(0.5, capacity_ah=2.0, current_a=-1.0)
    neutral = lookup.interpolate_row(0.5)

    assert abs(discharge.r0_ohm - 0.011) < 1e-12
    assert abs(charge.r0_ohm - 0.011) < 1e-12
    assert abs(neutral["r0_ohm"] - 0.011) < 1e-12


def test_simulate_profile_runs_with_soc_varying_parameters() -> None:
    parameter_lookup = ECMParameterLookupTable.from_dataframe(
        pd.DataFrame(
            {
                "soc": [0.0, 1.0],
                "r0_ohm": [0.01, 0.02],
                "r1_ohm": [0.02, 0.03],
                "r2_ohm": [0.03, 0.04],
                "c1_f": [1000.0, 1000.0],
                "c2_f": [2000.0, 2000.0],
            }
        )
    )
    ocv_lookup = OCVLookupTable.from_dataframe(
        pd.DataFrame(
            {
                "soc": [0.0, 1.0],
                "temperature_k": [298.15, 298.15],
                "ocv_v": [3.0, 4.0],
            }
        )
    )
    profile = build_constant_current_profile(current_a=2.0, duration_s=3.0, dt_s=1.0)
    result = simulate_profile(
        profile_df=profile,
        parameter_lookup=parameter_lookup,
        ocv_discharge_lookup=ocv_lookup,
        initial_state=ECMState(soc=1.0, v1_v=0.0, v2_v=0.0),
        capacity_ah=2.0,
        default_dt_s=1.0,
    )

    assert len(result.trajectory) == 3
    assert result.trajectory["soc_next"].iloc[-1] < result.trajectory["soc"].iloc[0]
    assert result.trajectory["terminal_voltage_v"].iloc[0] < result.trajectory["ocv_v"].iloc[0]
    assert result.trajectory["r0_ohm"].iloc[0] > result.trajectory["r0_ohm"].iloc[-1]
