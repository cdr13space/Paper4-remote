from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from _common import ensure_output_dirs, load_config
from src.identification.ecm_param_recovery import recover_ecm_params
from src.identification.rls_arx import fit_rls_arx
from src.identification.uncertainty import estimate_r0_uncertainty
from src.preprocessing.data_loader import load_identification_series
from src.utils.io_utils import write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    dcr_df = load_identification_series(
        config["paths"]["dcr_sample_file"],
        channel=1,
        default_initial_soc=float(config["estimation"]["initial_soc"]),
        default_temperature_k=float(config["battery"]["nominal_temperature_k"]),
    )
    if dcr_df.empty:
        raise ValueError("The configured DCR sample file did not yield any valid current-voltage samples.")

    result = fit_rls_arx(
        voltage_v=dcr_df["voltage_v"].to_numpy(),
        current_a=dcr_df["current_a"].to_numpy(),
        forgetting_factor=float(config["identification"]["forgetting_factor"]),
        initial_theta=np.array(config["identification"]["initial_theta"], dtype=float),
        initial_covariance_scale=float(config["identification"]["initial_covariance_scale"]),
    )

    arx_df = result.to_frame()
    param_df = recover_ecm_params(result.theta, dt_s=1.0)
    uncertainty_df = estimate_r0_uncertainty(
        theta=result.theta,
        covariance=result.covariance,
        innovation=result.innovation,
        forgetting_factor=float(config["identification"]["forgetting_factor"]),
        z_score=float(config["identification"]["z_score_95"]),
    )

    merged = pd.concat(
        [
            dcr_df[["sample_index", "soc"]],
            arx_df,
            param_df,
            uncertainty_df,
        ],
        axis=1,
    )
    merged["direction"] = np.where(dcr_df["current_a"] >= 0.0, "discharge", "charge")
    if "temperature_k" in dcr_df.columns:
        merged["temperature_k"] = dcr_df["temperature_k"].astype(float)
    else:
        merged["temperature_k"] = float(config["battery"]["nominal_temperature_k"])
    write_table(merged, Path(config["paths"]["params_dir"]) / "online_identification.csv")
    print(f"Saved online identification results with {len(merged)} rows.")


if __name__ == "__main__":
    main()
