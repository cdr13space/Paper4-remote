from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[2]
ECM_ROOT = REPO_ROOT / "ECM_SOP_Unified"
if str(ECM_ROOT) not in sys.path:
    sys.path.insert(0, str(ECM_ROOT))

from scripts._common import ensure_output_dirs, load_config
from src.ecm_model.ocv_lookup import OCVLookupTable
from src.ecm_model.param_lookup import ECMParameterLookupTable
from src.ecm_model.second_order_ecm import ECMState
from src.ecm_model.simulator import simulate_profile
from src.preprocessing.data_loader import load_dynamic_profile


OUTPUT_ROOT = Path(__file__).resolve().parent
DATASET_DIR = OUTPUT_ROOT / "datasets"
FIGURE_DIR = OUTPUT_ROOT / "figures"
TABLE_DIR = OUTPUT_ROOT / "tables"

PARAMS_FILE = REPO_ROOT / "Simulation" / "data" / "RC_params_new.xlsx"
OCV_FILE = REPO_ROOT / "Simulation" / "data" / "OCV_Loop_Redo.xlsx"
UDDS_FILE = REPO_ROOT / "SOP_estimation_demo" / "input" / "UDDS.csv"

@dataclass(frozen=True)
class SimulationCase:
    code: str
    description: str
    source_document: str
    profile_df: pd.DataFrame
    initial_soc: float
    source_profile: str
    assumption_note: str
    tail_r0_dis_ohm: float | None = None


def _ensure_dirs() -> None:
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    TABLE_DIR.mkdir(parents=True, exist_ok=True)


def _scale_profile_by_capacity(profile_df: pd.DataFrame, reference_capacity_ah: float, target_capacity_ah: float) -> pd.DataFrame:
    scaled = profile_df.copy()
    scaled["current_a"] = scaled["current_a"].to_numpy(dtype=float) / float(reference_capacity_ah) * float(target_capacity_ah)
    return scaled


def _with_tail_r0_discharge(params_df: pd.DataFrame, tail_r0_dis_ohm: float | None) -> pd.DataFrame:
    if tail_r0_dis_ohm is None:
        return params_df.copy()

    working = params_df.copy()
    soc_column = "SOC" if "SOC" in working.columns else "soc"
    if "R0_dis" not in working.columns:
        raise KeyError("Tail R0 adjustment requires an R0_dis column.")

    tail_row = working.sort_values(soc_column).iloc[0].copy()
    tail_row[soc_column] = 0.0
    tail_row["R0_dis"] = float(tail_r0_dis_ohm)
    if "R0_chg" in working.columns:
        tail_row["R0_chg"] = float(tail_r0_dis_ohm)

    working = pd.concat([working, pd.DataFrame([tail_row])], ignore_index=True)
    working = (
        working.sort_values(soc_column)
        .drop_duplicates(subset=[soc_column], keep="first")
        .reset_index(drop=True)
    )
    return working


def _repeat_to_target_soc(
    profile_df: pd.DataFrame,
    capacity_ah: float,
    initial_soc: float,
    target_soc_min: float,
) -> pd.DataFrame:
    dt = np.diff(profile_df["time_s"].to_numpy(dtype=float), prepend=0.0)
    if len(dt) > 1:
        dt[0] = dt[1]
    dt[dt <= 0.0] = 1.0
    per_cycle_soc_drop = float(np.sum(profile_df["current_a"].to_numpy(dtype=float) * dt) / (capacity_ah * 3600.0))
    if per_cycle_soc_drop <= 0.0:
        raise ValueError("UDDS profile must have positive net discharge to reach target SOC.")

    repeats = max(1, int(np.ceil((initial_soc - target_soc_min) / per_cycle_soc_drop)))
    frames: list[pd.DataFrame] = []
    offset = 0.0
    for _ in range(repeats):
        block = profile_df.copy()
        block["time_s"] = block["time_s"] + offset
        frames.append(block)
        offset = float(block["time_s"].iloc[-1]) + 1.0
    return pd.concat(frames, ignore_index=True)


def _build_hppc_profile(initial_soc: float, soc_stop: float, capacity_ah: float) -> pd.DataFrame:
    pulse_discharge_a = 5.0 * capacity_ah
    pulse_regen_a = -0.75 * pulse_discharge_a
    step_discharge_a = 1.0 * capacity_ah

    pulse_duration_s = 10
    interpulse_rest_s = 40
    step_rest_s = 3600
    soc_step = 0.10

    rows: list[dict[str, float | int | str]] = []
    time_s = 0.0
    current_soc = float(initial_soc)
    step_index = 0

    def append_segment(duration_s: int, current_a: float, phase: str, dod_target: float) -> None:
        nonlocal time_s
        for _ in range(int(duration_s)):
            rows.append(
                {
                    "time_s": time_s,
                    "current_a": float(current_a),
                    "phase": phase,
                    "step_index": step_index,
                    "dod_target": float(dod_target),
                }
            )
            time_s += 1.0

    while current_soc > soc_stop + 1e-12:
        dod_target = min(1.0 - soc_stop, 1.0 - current_soc + soc_step)
        next_soc_target = max(soc_stop, current_soc - soc_step)

        append_segment(step_rest_s, 0.0, "rest_before_pulse", dod_target)
        append_segment(pulse_duration_s, pulse_discharge_a, "discharge_pulse", dod_target)
        append_segment(interpulse_rest_s, 0.0, "rest_between_pulses", dod_target)
        append_segment(pulse_duration_s, pulse_regen_a, "regen_pulse", dod_target)

        pulse_net_soc_drop = (
            pulse_discharge_a * pulse_duration_s + pulse_regen_a * pulse_duration_s
        ) / (capacity_ah * 3600.0)
        remaining_soc_drop = max(0.0, current_soc - next_soc_target - pulse_net_soc_drop)
        step_discharge_duration_s = int(np.ceil(remaining_soc_drop * capacity_ah * 3600.0 / step_discharge_a))
        if step_discharge_duration_s > 0:
            append_segment(step_discharge_duration_s, step_discharge_a, "step_discharge", dod_target)

        current_soc = next_soc_target
        step_index += 1

    return pd.DataFrame(rows)


def _build_udds_profile(
    target_capacity_ah: float,
    reference_capacity_ah: float,
    initial_soc: float,
    target_soc_min: float,
) -> pd.DataFrame:
    udds_profile = load_dynamic_profile(UDDS_FILE)
    udds_profile = _scale_profile_by_capacity(
        udds_profile,
        reference_capacity_ah=reference_capacity_ah,
        target_capacity_ah=target_capacity_ah,
    )
    return _repeat_to_target_soc(
        udds_profile,
        capacity_ah=target_capacity_ah,
        initial_soc=initial_soc,
        target_soc_min=target_soc_min,
    )


def _rolling_autocorr(values: np.ndarray, lag: int, window: int) -> np.ndarray:
    result = np.full(values.shape, np.nan, dtype=float)
    for idx in range(len(values)):
        start = max(0, idx - window + 1)
        segment = values[start : idx + 1]
        if len(segment) <= lag + 2:
            continue
        x = segment[lag:]
        y = segment[:-lag]
        x = x - np.mean(x)
        y = y - np.mean(y)
        denom = float(np.sqrt(np.sum(x * x) * np.sum(y * y)))
        if denom <= 1e-12:
            continue
        result[idx] = float(np.sum(x * y) / denom)
    return result


def _ocv_main_and_slope(
    soc: float,
    current_a: float,
    temperature_k: float,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
) -> tuple[float, float]:
    if current_a < 0.0:
        return (
            float(ocv_charge.voltage(soc, temperature_k=temperature_k)),
            float(ocv_charge.slope(soc, temperature_k=temperature_k)),
        )
    return (
        float(ocv_discharge.voltage(soc, temperature_k=temperature_k)),
        float(ocv_discharge.slope(soc, temperature_k=temperature_k)),
    )


def _simulate_case(
    case: SimulationCase,
    parameter_lookup: ECMParameterLookupTable,
    ocv_charge: OCVLookupTable,
    ocv_discharge: OCVLookupTable,
    capacity_ah: float,
    coulombic_efficiency: float,
    default_temperature_k: float,
    voltage_min_v: float | None,
    voltage_max_v: float | None,
) -> pd.DataFrame:
    result = simulate_profile(
        profile_df=case.profile_df,
        parameter_lookup=parameter_lookup,
        ocv_discharge_lookup=ocv_discharge,
        ocv_charge_lookup=ocv_charge,
        initial_state=ECMState(soc=case.initial_soc, v1_v=0.0, v2_v=0.0),
        capacity_ah=capacity_ah,
        coulombic_efficiency=coulombic_efficiency,
        default_dt_s=1.0,
        default_temperature_k=default_temperature_k,
        voltage_min_v=None,
        voltage_max_v=voltage_max_v,
    )

    dataset_df = result.trajectory.copy()
    dataset_df = _truncate_at_voltage_floor(dataset_df, voltage_min_v)
    if case.code == "HPPC_standard" and "soc_next" in dataset_df.columns:
        depleted = dataset_df.index[dataset_df["soc_next"] <= 1e-12]
        if len(depleted) > 0:
            dataset_df = dataset_df.loc[: depleted[0]].copy()

    dataset_df.insert(0, "sample_index", np.arange(len(dataset_df), dtype=int))
    dataset_df.insert(0, "dataset_code", case.code)
    dataset_df.insert(1, "description", case.description)
    dataset_df["source_document"] = case.source_document
    dataset_df["source_profile"] = case.source_profile
    dataset_df["assumption_note"] = case.assumption_note
    dataset_df["I_true_a"] = dataset_df["current_a"]
    dataset_df["U_true_v"] = dataset_df["terminal_voltage_v"]
    dataset_df["SOC"] = dataset_df["soc"]
    dataset_df["SOC_next"] = dataset_df["soc_next"]
    dataset_df["Ro_true_ohm"] = dataset_df["r0_ohm"]
    dataset_df["R1_true_ohm"] = dataset_df["r1_ohm"]
    dataset_df["R2_true_ohm"] = dataset_df["r2_ohm"]
    dataset_df["C1_true_f"] = dataset_df["c1_f"]
    dataset_df["C2_true_f"] = dataset_df["c2_f"]
    dataset_df["current_c_rate"] = dataset_df["I_true_a"] / float(capacity_ah)
    dataset_df["s_z_v_per_soc"] = [
        _ocv_main_and_slope(
            soc=float(soc),
            current_a=float(current_a),
            temperature_k=float(temp_k),
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
        )[1]
        for soc, current_a, temp_k in zip(
            dataset_df["SOC"].to_numpy(dtype=float),
            dataset_df["I_true_a"].to_numpy(dtype=float),
            dataset_df["temperature_k"].to_numpy(dtype=float),
            strict=True,
        )
    ]
    dataset_df["rho1"] = _rolling_autocorr(dataset_df["I_true_a"].to_numpy(dtype=float), lag=1, window=120)
    dataset_df["rho2"] = _rolling_autocorr(dataset_df["I_true_a"].to_numpy(dtype=float), lag=2, window=120)

    extra_columns = [column for column in ("phase", "step_index", "dod_target") if column in case.profile_df.columns]
    for column in extra_columns:
        dataset_df[column] = case.profile_df[column].iloc[: len(dataset_df)].to_numpy()

    ordered_columns = [
        "dataset_code",
        "description",
        "source_document",
        "source_profile",
        "assumption_note",
        "sample_index",
        "time_s",
        "time_end_s",
        "dt_s",
        "I_true_a",
        "current_c_rate",
        "U_true_v",
        "SOC",
        "SOC_next",
        "s_z_v_per_soc",
        "rho1",
        "rho2",
    ]
    optional_columns = [column for column in ("phase", "step_index", "dod_target") if column in dataset_df.columns]
    remaining_columns = [column for column in dataset_df.columns if column not in ordered_columns + optional_columns]
    return dataset_df[ordered_columns + optional_columns + remaining_columns]


def _truncate_at_voltage_floor(dataset_df: pd.DataFrame, voltage_min_v: float | None) -> pd.DataFrame:
    if voltage_min_v is None or dataset_df.empty:
        return dataset_df

    below = dataset_df.index[dataset_df["terminal_voltage_v"] <= float(voltage_min_v)]
    if len(below) == 0:
        return dataset_df

    cutoff_idx = int(below[0])
    if cutoff_idx == 0:
        trimmed = dataset_df.iloc[:1].copy()
        trimmed.loc[trimmed.index[-1], "terminal_voltage_v"] = float(voltage_min_v)
        return trimmed

    prev = dataset_df.iloc[cutoff_idx - 1]
    curr = dataset_df.iloc[cutoff_idx]
    prev_v = float(prev["terminal_voltage_v"])
    curr_v = float(curr["terminal_voltage_v"])
    if abs(curr_v - prev_v) <= 1e-12:
        frac = 1.0
    else:
        frac = float(np.clip((float(voltage_min_v) - prev_v) / (curr_v - prev_v), 0.0, 1.0))

    cutoff_row = prev.copy()
    for column in dataset_df.columns:
        if pd.api.types.is_numeric_dtype(dataset_df[column]):
            cutoff_row[column] = float(prev[column]) + frac * (float(curr[column]) - float(prev[column]))
        else:
            cutoff_row[column] = curr[column]
    cutoff_row["terminal_voltage_v"] = float(voltage_min_v)

    trimmed = dataset_df.iloc[:cutoff_idx].copy()
    cutoff_frame = pd.DataFrame([cutoff_row], columns=dataset_df.columns)
    return pd.concat([trimmed, cutoff_frame], ignore_index=True)


def _plot_case(dataset_df: pd.DataFrame, figure_path: Path) -> None:
    time_h = dataset_df["time_s"].to_numpy(dtype=float) / 3600.0
    current_a = dataset_df["I_true_a"].to_numpy(dtype=float)
    voltage_v = dataset_df["U_true_v"].to_numpy(dtype=float)

    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True, constrained_layout=True)

    axes[0].plot(time_h, current_a, color="#b23a48", linewidth=1.1)
    axes[0].set_ylabel("Current (A)")
    axes[0].grid(True, alpha=0.25)
    axes[0].set_title(str(dataset_df["dataset_code"].iloc[0]))

    axes[1].plot(time_h, voltage_v, color="#355070", linewidth=1.1)
    axes[1].set_ylabel("Voltage (V)")
    axes[1].set_xlabel("Time (h)")
    axes[1].grid(True, alpha=0.25)

    fig.savefig(figure_path, dpi=180)
    plt.close(fig)


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)
    _ensure_dirs()

    capacity_ah = float(config["battery"]["capacity_ah"])
    coulombic_efficiency = float(config["battery"]["coulombic_efficiency"])
    nominal_temperature_k = float(config["battery"]["nominal_temperature_k"])
    voltage_min_v = float(config["sop"]["voltage_min_v"])
    voltage_max_v = float(config["sop"]["voltage_max_v"])

    parameter_df = pd.read_excel(PARAMS_FILE, sheet_name="Sheet1")
    ocv_charge = OCVLookupTable.from_file(OCV_FILE, sheet_name="0-100")
    ocv_discharge = OCVLookupTable.from_file(OCV_FILE, sheet_name="100-0")

    udds_reference_capacity_ah = 5.0
    hppc_profile = _build_hppc_profile(initial_soc=1.0, soc_stop=0.0, capacity_ah=capacity_ah)
    udds_profile = _build_udds_profile(
        target_capacity_ah=capacity_ah,
        reference_capacity_ah=udds_reference_capacity_ah,
        initial_soc=1.0,
        target_soc_min=0.0,
    )

    cases = [
        SimulationCase(
            code="HPPC_standard",
            description="HPPC 标准脉冲结构输入（150Ah，5C 放电脉冲，10% DOD 步进，100% SOC 至 0% SOC）",
            source_document="FreedomCAR / USABC Battery Test Manual Section 3.3",
            profile_df=hppc_profile,
            initial_soc=1.0,
            source_profile="synthetic_hppc_from_freedomcar_section_3_3",
            assumption_note="Imax 未知，采用低电流 HPPC 的 5C 下限；150Ah 下对应 750A 放电脉冲、-562.5A 回充脉冲、150A 步进放电；按 10% SOC 步进从 100% SOC 放电至 0% SOC。ECM 参数表 RC_params_new.xlsx 已按 150Ah 电池辨识，仿真中不再做容量缩放；为使末端电压接近 2V，额外加入 SOC=0 的尾部放电 R0=2.665 mOhm。",
            tail_r0_dis_ohm=0.002665,
        ),
        SimulationCase(
            code="UDDS_c_rate_mapped",
            description="UDDS 电池电流代理轨迹按 C-rate 映射到 150Ah，并从 100% SOC 重复到 0%",
            source_document="EPA UDDS schedule + local SLIDE-derived battery current proxy",
            profile_df=udds_profile,
            initial_soc=1.0,
            source_profile=str(UDDS_FILE.relative_to(REPO_ROOT)),
            assumption_note="EPA 官方 UDDS 是速度轨迹；本项目使用本地 UDDS 电池电流文件作为代理，并按 5Ah 参考容量映射到 150Ah，再重复整条轨迹直到 SOC 从 100% 下降到 0%。ECM 参数表 RC_params_new.xlsx 已按 150Ah 电池辨识，仿真中不再做容量缩放；为使末端电压接近 2V，额外加入 SOC=0 的尾部放电 R0=5.916 mOhm。",
            tail_r0_dis_ohm=0.005916,
        ),
    ]

    manifest_rows: list[dict[str, object]] = []
    for case in cases:
        case_parameter_df = _with_tail_r0_discharge(parameter_df, case.tail_r0_dis_ohm)
        parameter_lookup = ECMParameterLookupTable.from_dataframe(case_parameter_df)
        dataset_df = _simulate_case(
            case=case,
            parameter_lookup=parameter_lookup,
            ocv_charge=ocv_charge,
            ocv_discharge=ocv_discharge,
            capacity_ah=capacity_ah,
            coulombic_efficiency=coulombic_efficiency,
            default_temperature_k=nominal_temperature_k,
            voltage_min_v=voltage_min_v,
            voltage_max_v=None,
        )

        dataset_path = DATASET_DIR / f"{case.code}_simulation_dataset.csv"
        figure_path = FIGURE_DIR / f"{case.code}_current_voltage.png"
        dataset_df.to_csv(dataset_path, index=False)
        _plot_case(dataset_df, figure_path)

        manifest_rows.append(
            {
                "dataset_code": case.code,
                "description": case.description,
                "source_document": case.source_document,
                "source_profile": case.source_profile,
                "assumption_note": case.assumption_note,
                "initial_soc": case.initial_soc,
                "num_rows": len(dataset_df),
                "time_end_h": float(dataset_df["time_end_s"].iloc[-1] / 3600.0),
                "soc_min_observed": float(dataset_df["SOC"].min()),
                "soc_max_observed": float(dataset_df["SOC"].max()),
                "current_abs_max_a": float(dataset_df["I_true_a"].abs().max()),
                "c_rate_abs_max": float(dataset_df["current_c_rate"].abs().max()),
                "voltage_min_v": float(dataset_df["U_true_v"].min()),
                "voltage_max_v": float(dataset_df["U_true_v"].max()),
                "dataset_file": str(dataset_path.relative_to(REPO_ROOT)),
                "figure_file": str(figure_path.relative_to(REPO_ROOT)),
            }
        )
        print(f"[done] {case.code} -> {dataset_path.relative_to(REPO_ROOT)}")

    manifest_df = pd.DataFrame(manifest_rows)
    manifest_path = TABLE_DIR / "simulation_manifest.csv"
    manifest_df.to_csv(manifest_path, index=False)
    print(f"Saved manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
