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
from src.identification.dcr_summary import DCRSummaryTable
from src.sop.teacher_constraint import TeacherConstraintTable
from src.utils.io_utils import ensure_directory, read_yaml, resolve_path


def load_config() -> dict:
    return read_yaml("config/default_config.yaml")


def build_ocv_lookup(config: dict, mode: str = "discharge") -> OCVLookupTable:
    sheet = config["paths"]["ocv_discharge_sheet"] if mode == "discharge" else config["paths"]["ocv_charge_sheet"]
    return OCVLookupTable.from_file(config["paths"]["ocv_table_file"], sheet_name=sheet)


def _identified_params_path(config: dict) -> Path:
    return resolve_path(Path(config["paths"]["params_dir"]) / "online_identification.csv")


def load_identified_parameter_medians(config: dict) -> dict[str, float] | None:
    path = _identified_params_path(config)
    if not path.exists():
        return None
    df = pd.read_csv(path)
    columns = ["r0_ohm", "r1_ohm", "r2_ohm", "c1_f", "c2_f"]
    valid = df[columns].replace([np.inf, -np.inf], np.nan).dropna()
    valid = valid[(valid["r0_ohm"] > 1e-6) & (valid["r0_ohm"] < 0.05)]
    valid = valid[(valid["r1_ohm"] > 1e-6) & (valid["r1_ohm"] < 0.05)]
    valid = valid[(valid["r2_ohm"] > 1e-6) & (valid["r2_ohm"] < 0.05)]
    valid = valid[(valid["c1_f"] > 1.0) & (valid["c1_f"] < 1e7)]
    valid = valid[(valid["c2_f"] > 1.0) & (valid["c2_f"] < 1e7)]
    if valid.empty:
        return None
    medians = valid.median().to_dict()
    return {key: float(value) for key, value in medians.items()}


def _dcr_summary_path(config: dict) -> Path:
    return resolve_path(config["paths"]["dcr_summary_file"])


def load_dcr_summary_table(config: dict) -> DCRSummaryTable | None:
    path = _dcr_summary_path(config)
    if not path.exists():
        return None
    return DCRSummaryTable(pd.read_csv(path))


def load_static_dcr_r0_median(config: dict) -> float | None:
    path = _dcr_summary_path(config)
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if "r0_median_ohm" not in df.columns:
        return None
    valid = df["r0_median_ohm"].replace([np.inf, -np.inf], np.nan).dropna()
    valid = valid[(valid > 0.0) & (valid < 0.05)]
    if valid.empty:
        return None
    return float(valid.median())


def load_identified_r0_std(config: dict) -> float | None:
    summary_path = _dcr_summary_path(config)
    if summary_path.exists():
        df = pd.read_csv(summary_path)
        if "r0_std_ohm" in df.columns:
            valid = df["r0_std_ohm"].replace([np.inf, -np.inf], np.nan).dropna()
            valid = valid[(valid > 0.0) & (valid < 0.05)]
            if not valid.empty:
                return float(valid.median())

    path = _identified_params_path(config)
    if path.exists():
        df = pd.read_csv(path)
        if "r0_std_ohm" in df.columns and "r0_ohm" in df.columns:
            valid = df[["r0_ohm", "r0_std_ohm"]].replace([np.inf, -np.inf], np.nan).dropna()
            valid = valid[
                (valid["r0_ohm"] > 0.0)
                & (valid["r0_ohm"] < 0.05)
                & (valid["r0_std_ohm"] > 0.0)
                & (valid["r0_std_ohm"] < 0.05)
            ]
            if not valid.empty:
                return float(valid["r0_std_ohm"].median())
    return None


def build_ecm_model(config: dict) -> SecondOrderECM:
    ecm_cfg = config["ecm"].copy()
    identified = load_identified_parameter_medians(config)
    if identified is not None:
        ecm_cfg.update(identified)
    static_r0 = load_static_dcr_r0_median(config)
    if static_r0 is not None:
        ecm_cfg["r0_ohm"] = static_r0
    params = ECMParameters(
        r0_ohm=float(ecm_cfg["r0_ohm"]),
        r1_ohm=float(ecm_cfg["r1_ohm"]),
        r2_ohm=float(ecm_cfg["r2_ohm"]),
        c1_f=float(ecm_cfg["c1_f"]),
        c2_f=float(ecm_cfg["c2_f"]),
        capacity_ah=float(config["battery"]["capacity_ah"]),
        coulombic_efficiency=float(config["battery"]["coulombic_efficiency"]),
    )
    return SecondOrderECM(params)


def build_initial_state(config: dict, soc: float | None = None) -> ECMState:
    estimation_cfg = config["estimation"]
    return ECMState(
        soc=float(estimation_cfg["initial_soc"] if soc is None else soc),
        v1_v=float(estimation_cfg["initial_v1"]),
        v2_v=float(estimation_cfg["initial_v2"]),
    )


def build_thermal_model(config: dict) -> LumpedThermalModel:
    thermal_cfg = config["thermal"]
    return LumpedThermalModel(
        thermal_capacity_j_per_k=float(thermal_cfg["thermal_capacity_j_per_k"]),
        thermal_resistance_k_per_w=float(thermal_cfg["thermal_resistance_k_per_w"]),
    )


def build_teacher_constraint(config: dict) -> TeacherConstraintTable | None:
    if not bool(config.get("teacher", {}).get("enabled", True)):
        return None
    path = resolve_path(config["paths"]["teacher_boundary_file"])
    if not path.exists():
        return None
    return TeacherConstraintTable(pd.read_csv(path))


def ensure_output_dirs(config: dict) -> None:
    ensure_directory(config["paths"]["processed_dir"])
    ensure_directory(config["paths"]["params_dir"])
    ensure_directory(Path(config["paths"]["teacher_boundary_file"]).parent)
    ensure_directory(Path(config["paths"]["results_dir"]) / "tables")
    ensure_directory(Path(config["paths"]["results_dir"]) / "figures")
    ensure_directory(Path(config["paths"]["results_dir"]) / "logs")
