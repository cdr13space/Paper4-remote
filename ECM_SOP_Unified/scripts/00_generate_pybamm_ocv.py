from __future__ import annotations

from pathlib import Path

import pandas as pd

from _common import ensure_output_dirs, load_config
from src.preprocessing.data_loader import load_voltage_timeseries
from src.preprocessing.ocv_extraction import extract_ocv_points_from_rest
from src.utils.io_utils import resolve_path, write_table


def infer_profile_temperature_k(path: Path) -> float:
    name = path.name.lower()
    mapping = {
        "_0deg_": 273.15,
        "_35deg_": 308.15,
        "_36deg_": 309.15,
        "_37deg_": 310.15,
        "_38deg_": 311.15,
    }
    for token, temperature_k in mapping.items():
        if token in name:
            return temperature_k
    return 298.15


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    real_data_dir = resolve_path(Path(config["paths"]["repo_root"]) / "SOP_estimation_demo" / "data" / "real_data")
    profile_paths = sorted(real_data_dir.glob("*simulation_data.csv"))
    if not profile_paths:
        raise FileNotFoundError(f"No pybamm simulation profiles found under {real_data_dir}")

    extracted_frames: list[pd.DataFrame] = []
    for path in profile_paths:
        nominal_temperature_k = infer_profile_temperature_k(path)
        profile_df = load_voltage_timeseries(
            path,
            default_initial_soc=float(config["estimation"]["initial_soc"]),
            default_temperature_k=nominal_temperature_k,
        ).copy()
        profile_df["temperature_k"] = nominal_temperature_k
        ocv_df = extract_ocv_points_from_rest(
            profile_df,
            rest_threshold_a=float(config["preprocessing"]["ocv_rest_threshold_a"]),
            soc_round_digits=int(config["preprocessing"]["soc_round_digits"]),
            default_temperature_k=nominal_temperature_k,
        )
        ocv_df["source_file"] = path.name
        extracted_frames.append(ocv_df)

    combined = pd.concat(extracted_frames, ignore_index=True)
    aggregated = (
        combined.groupby(["soc", "temperature_k"], as_index=False)
        .agg(
            ocv_v=("ocv_v", "mean"),
            count=("count", "sum"),
            source_files=("source_file", "nunique"),
        )
        .sort_values(["temperature_k", "soc"])
        .reset_index(drop=True)
    )

    output_path = write_table(aggregated, Path(config["paths"]["ocv_table_file"]))
    print(
        f"Saved OCV lookup with {len(aggregated)} rows from {len(profile_paths)} profiles to {output_path}."
    )


if __name__ == "__main__":
    main()
