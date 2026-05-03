from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.identification.ecm_param_recovery import recover_ecm_params
from src.identification.rls_arx import fit_rls_arx
from src.preprocessing.data_loader import load_dcr_channel
from src.utils.io_utils import read_yaml


def test_rls_arx_runs_on_existing_dcr_data() -> None:
    config = read_yaml("config/default_config.yaml")
    dcr_df = load_dcr_channel(config["paths"]["dcr_sample_file"], channel=1).head(200)
    result = fit_rls_arx(
        voltage_v=dcr_df["voltage_v"].to_numpy(),
        current_a=dcr_df["current_a"].to_numpy(),
        forgetting_factor=float(config["identification"]["forgetting_factor"]),
        initial_theta=np.array(config["identification"]["initial_theta"], dtype=float),
        initial_covariance_scale=float(config["identification"]["initial_covariance_scale"]),
    )
    params = recover_ecm_params(result.theta, dt_s=1.0)
    assert len(params) == len(dcr_df)
    assert "r0_ohm" in params.columns
