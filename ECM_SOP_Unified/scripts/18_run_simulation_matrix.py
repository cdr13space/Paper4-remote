from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts._common import ensure_output_dirs, load_config
from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState
from src.ecm_model.simulator import simulate_profile
from src.preprocessing.data_loader import load_voltage_timeseries
from src.utils.io_utils import ensure_directory, resolve_path, write_table


REAL_DATA_ROOT = Path("../SOP_estimation_demo/data/real_data")
REAL_DATA_PREFIX = {
    "UDDS": "UDDS",
    "HWFET": "HWFT",
    "US06": "US06",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch-run second-order ECM simulations and export trajectory tables.")
    parser.add_argument("--params-file", default="../Simulation/data/RC_params_new.xlsx")
    parser.add_argument("--params-sheet", default="Sheet1")
    parser.add_argument("--ocv-file", default="../Simulation/data/OCV_Loop_Redo.xlsx")
    parser.add_argument("--ocv-discharge-sheet", default="100-0")
    parser.add_argument("--ocv-charge-sheet", default="0-100")
    parser.add_argument("--cycles", default="UDDS,HWFET,US06")
    parser.add_argument("--temp-tags", default="nominal,35deg,38deg")
    parser.add_argument("--initial-socs", default="0.2,0.5,0.8")
    parser.add_argument("--tag", default="default_matrix")
    parser.add_argument("--output-dir", default="results/tables/simulation_matrix")
    return parser.parse_args()


def _parse_csv_list(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_float_list(raw: str) -> list[float]:
    return [float(item) for item in _parse_csv_list(raw)]


def _profile_path(cycle: str, temp_tag: str) -> Path:
    prefix = REAL_DATA_PREFIX[cycle]
    filename = f"{prefix}_simulation_data.csv" if temp_tag == "nominal" else f"{prefix}_{temp_tag}_simulation_data.csv"
    resolved = resolve_path(REAL_DATA_ROOT / filename)
    if not resolved.exists():
        raise FileNotFoundError(f"Profile file not found for cycle={cycle}, temp_tag={temp_tag}: {resolved}")
    return resolved


def main() -> None:
    args = parse_args()
    config = load_config()
    ensure_output_dirs(config)

    cycles = _parse_csv_list(args.cycles)
    temp_tags = _parse_csv_list(args.temp_tags)
    initial_socs = _parse_float_list(args.initial_socs)

    params_file = resolve_path(args.params_file)
    ocv_file = resolve_path(args.ocv_file)
    output_dir = ensure_directory(args.output_dir)
    output_dir = ensure_directory(output_dir / args.tag)

    parameter_lookup = ECMParameterLookupTable.from_file(params_file, sheet_name=args.params_sheet)
    ocv_discharge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_discharge_sheet)
    ocv_charge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_charge_sheet)

    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])
    nominal_temperature_k = float(config["battery"]["nominal_temperature_k"])

    manifest_rows: list[dict[str, object]] = []

    for cycle in cycles:
        if cycle not in REAL_DATA_PREFIX:
            raise KeyError(f"Unsupported cycle '{cycle}'. Expected one of: {sorted(REAL_DATA_PREFIX)}")
        for temp_tag in temp_tags:
            profile_path = _profile_path(cycle, temp_tag)
            profile_df = load_voltage_timeseries(
                profile_path,
                default_initial_soc=float(initial_socs[0]),
                default_temperature_k=nominal_temperature_k,
            )
            for initial_soc in initial_socs:
                case_name = f"{cycle}_{temp_tag}_soc{initial_soc:.1f}".replace(".", "p")
                result = simulate_profile(
                    profile_df=profile_df,
                    parameter_lookup=parameter_lookup,
                    ocv_discharge_lookup=ocv_discharge,
                    ocv_charge_lookup=ocv_charge,
                    initial_state=ECMState(soc=float(initial_soc), v1_v=0.0, v2_v=0.0),
                    capacity_ah=capacity_ah,
                    coulombic_efficiency=coulombic_efficiency,
                    default_dt_s=1.0,
                    default_temperature_k=nominal_temperature_k,
                )
                output_path = write_table(result.trajectory, output_dir / f"{case_name}.csv", index=False)
                manifest_rows.append(
                    {
                        "tag": args.tag,
                        "cycle": cycle,
                        "temp_tag": temp_tag,
                        "initial_soc": initial_soc,
                        "profile_file": str(profile_path),
                        "output_file": str(output_path),
                        "num_rows": len(result.trajectory),
                        "final_soc": result.final_state.soc,
                        "final_v1_v": result.final_state.v1_v,
                        "final_v2_v": result.final_state.v2_v,
                    }
                )
                print(f"[done] {case_name} -> {output_path}")

    manifest_df = pd.DataFrame(manifest_rows)
    manifest_path = write_table(manifest_df, output_dir / f"simulation_manifest_{args.tag}.csv", index=False)
    print(f"Saved manifest to: {manifest_path}")


if __name__ == "__main__":
    main()
