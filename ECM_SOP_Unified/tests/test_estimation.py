from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.second_order_ecm import ECMParameters, ECMState, SecondOrderECM
from src.estimation.ekf import ECMEKF
from src.preprocessing.data_loader import load_voltage_timeseries
from src.utils.io_utils import read_yaml


def test_ekf_runs_on_existing_dynamic_profile() -> None:
    config = read_yaml("config/default_config.yaml")
    profile_df = load_voltage_timeseries(config["paths"]["dynamic_profile_file"]).head(50)
    ocv_lookup = OCVLookupTable.from_ocv_loop(
        config["paths"]["ocv_table_file"],
        sheet_name=config["paths"]["ocv_discharge_sheet"],
    )
    params = ECMParameters(
        r0_ohm=float(config["ecm"]["r0_ohm"]),
        r1_ohm=float(config["ecm"]["r1_ohm"]),
        r2_ohm=float(config["ecm"]["r2_ohm"]),
        c1_f=float(config["ecm"]["c1_f"]),
        c2_f=float(config["ecm"]["c2_f"]),
        capacity_ah=float(config["battery"]["capacity_ah"]),
    )
    ekf = ECMEKF(
        model=SecondOrderECM(params),
        ocv_lookup=ocv_lookup,
        initial_state=ECMState(soc=float(profile_df["soc"].iloc[0]), v1_v=0.0, v2_v=0.0),
        initial_covariance=np.diag(config["estimation"]["initial_covariance_diag"]),
        process_noise=np.diag(config["estimation"]["process_noise_diag"]),
        measurement_noise_var=float(config["estimation"]["measurement_noise_var"]),
    )
    prev_time = float(profile_df["time_s"].iloc[0])
    for idx, sample in profile_df.iterrows():
        dt_s = 0.0 if idx == 0 else float(sample["time_s"]) - prev_time
        prev_time = float(sample["time_s"])
        if dt_s > 0.0:
            ekf.predict(float(sample["current_a"]), dt_s)
        ekf.update(float(sample["voltage_v"]), float(sample["current_a"]), float(sample["temperature_k"]))
    assert np.isfinite(ekf.state.soc)


def test_ekf_teacher_soc_update_nudges_state() -> None:
    config = read_yaml("config/default_config.yaml")
    ocv_lookup = OCVLookupTable.from_ocv_loop(
        config["paths"]["ocv_table_file"],
        sheet_name=config["paths"]["ocv_discharge_sheet"],
    )
    params = ECMParameters(
        r0_ohm=0.0015,
        r1_ohm=0.0012,
        r2_ohm=0.0018,
        c1_f=4500.0,
        c2_f=18000.0,
        capacity_ah=float(config["battery"]["capacity_ah"]),
    )
    ekf = ECMEKF(
        model=SecondOrderECM(params),
        ocv_lookup=ocv_lookup,
        initial_state=ECMState(soc=0.8, v1_v=0.0, v2_v=0.0),
        initial_covariance=np.diag(config["estimation"]["initial_covariance_diag"]),
        process_noise=np.diag(config["estimation"]["process_noise_diag"]),
        measurement_noise_var=float(config["estimation"]["measurement_noise_var"]),
    )
    ekf.update_soc_measurement(measured_soc=0.5, measurement_noise_var=1e-6)
    assert abs(ekf.state.soc - 0.5) < 0.05
