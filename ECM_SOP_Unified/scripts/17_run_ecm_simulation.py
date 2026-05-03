from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts._common import ensure_output_dirs, load_config
from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState
from src.ecm_model.simulator import build_constant_current_profile, simulate_profile
from src.preprocessing.data_loader import load_voltage_timeseries
from src.utils.io_utils import resolve_path, write_table


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a second-order ECM simulation using Excel parameter and OCV tables.")
    parser.add_argument("--params-file", default="../Simulation/data/RC_params_new.xlsx")
    parser.add_argument("--params-sheet", default="Sheet1")
    parser.add_argument("--ocv-file", default="../Simulation/data/OCV_Loop_Redo.xlsx")
    parser.add_argument("--ocv-discharge-sheet", default="100-0")
    parser.add_argument("--ocv-charge-sheet", default="0-100")
    parser.add_argument("--profile-file", default=None)
    parser.add_argument("--constant-current-a", type=float, default=None)
    parser.add_argument("--duration-s", type=float, default=600.0)
    parser.add_argument("--dt-s", type=float, default=1.0)
    parser.add_argument("--temperature-k", type=float, default=None)
    parser.add_argument("--capacity-ah", type=float, default=None)
    parser.add_argument("--coulombic-efficiency", type=float, default=None)
    parser.add_argument("--initial-soc", type=float, default=None)
    parser.add_argument("--initial-v1", type=float, default=0.0)
    parser.add_argument("--initial-v2", type=float, default=0.0)
    parser.add_argument("--output-file", default="results/tables/simulation_ecm_profile.csv")
    return parser.parse_args()


def _normalize_cli_path(path_like: str | None) -> str | None:
    if path_like is None:
        return None
    path = Path(path_like)
    if path.is_absolute():
        return str(path)

    cwd_candidate = (Path.cwd() / path).resolve()
    if cwd_candidate.exists():
        return str(cwd_candidate)

    project_candidate = (PROJECT_ROOT / path).resolve()
    if project_candidate.exists():
        return str(project_candidate)

    repo_candidate = (PROJECT_ROOT.parent / path).resolve()
    if repo_candidate.exists():
        return str(repo_candidate)

    return path_like


def _build_profile(args: argparse.Namespace, default_temperature_k: float):
    if args.profile_file:
        return load_voltage_timeseries(
            _normalize_cli_path(args.profile_file),
            default_initial_soc=0.97,
            default_temperature_k=default_temperature_k,
        )
    if args.constant_current_a is None:
        raise ValueError("Provide either --profile-file or --constant-current-a.")
    profile = build_constant_current_profile(
        current_a=float(args.constant_current_a),
        duration_s=float(args.duration_s),
        dt_s=float(args.dt_s),
    )
    profile["temperature_k"] = float(default_temperature_k)
    return profile


def main() -> None:
    args = parse_args()
    config = load_config()
    ensure_output_dirs(config)

    capacity_ah = float(args.capacity_ah if args.capacity_ah is not None else config["battery"]["capacity_ah"])
    coulombic_efficiency = float(
        args.coulombic_efficiency
        if args.coulombic_efficiency is not None
        else config["battery"]["coulombic_efficiency"]
    )
    temperature_k = float(
        args.temperature_k
        if args.temperature_k is not None
        else config["battery"]["nominal_temperature_k"]
    )

    params_file = _normalize_cli_path(args.params_file)
    ocv_file = _normalize_cli_path(args.ocv_file)
    output_file = _normalize_cli_path(args.output_file)

    parameter_lookup = ECMParameterLookupTable.from_file(params_file, sheet_name=args.params_sheet)
    ocv_discharge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_discharge_sheet)
    ocv_charge = OCVLookupTable.from_file(ocv_file, sheet_name=args.ocv_charge_sheet)
    profile = _build_profile(args, default_temperature_k=temperature_k)

    initial_soc = float(args.initial_soc) if args.initial_soc is not None else parameter_lookup.soc_max
    initial_state = ECMState(
        soc=initial_soc,
        v1_v=float(args.initial_v1),
        v2_v=float(args.initial_v2),
    )

    result = simulate_profile(
        profile_df=profile,
        parameter_lookup=parameter_lookup,
        ocv_discharge_lookup=ocv_discharge,
        ocv_charge_lookup=ocv_charge,
        initial_state=initial_state,
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
        default_dt_s=float(args.dt_s),
        default_temperature_k=temperature_k,
    )

    output_path = write_table(result.trajectory, output_file, index=False)
    print(f"Saved simulation trajectory to: {output_path}")
    print(
        "Final state: "
        f"SOC={result.final_state.soc:.6f}, "
        f"V1={result.final_state.v1_v:.6f} V, "
        f"V2={result.final_state.v2_v:.6f} V"
    )
    print(
        "Inputs: "
        f"params={resolve_path(params_file)}, "
        f"ocv={resolve_path(ocv_file)}, "
        f"profile={'constant-current' if args.profile_file is None else resolve_path(_normalize_cli_path(args.profile_file))}"
    )


if __name__ == "__main__":
    main()
