from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd


REPO_ROOT = Path(__file__).resolve().parents[2]
BASE_DATASET_DIR = REPO_ROOT / "Simulation" / "experiment_checklist" / "datasets"
NOISE_ROOT = Path(__file__).resolve().parent
OUTPUT_DATASET_DIR = NOISE_ROOT / "datasets"
OUTPUT_TABLE_DIR = NOISE_ROOT / "tables"


@dataclass(frozen=True)
class NoiseCase:
    code: str
    group: str
    description: str
    sigma_u_mv: float = 0.0
    sigma_i_ma: float = 0.0
    bias_u_mv: float = 0.0
    bias_i_ma: float = 0.0
    voltage_outlier_prob: float = 0.0
    current_outlier_prob: float = 0.0
    voltage_outlier_mv: float = 0.0
    current_outlier_ma: float = 0.0


NOISE_CASES: tuple[NoiseCase, ...] = (
    NoiseCase(
        code="U_LOW",
        group="voltage_noise_only",
        description="3.1 低档电压高斯噪声",
        sigma_u_mv=1.0,
    ),
    NoiseCase(
        code="U_MID",
        group="voltage_noise_only",
        description="3.1 中档电压高斯噪声",
        sigma_u_mv=5.0,
    ),
    NoiseCase(
        code="U_HIGH",
        group="voltage_noise_only",
        description="3.1 高档电压高斯噪声",
        sigma_u_mv=10.0,
    ),
    NoiseCase(
        code="I_LOW",
        group="current_noise_only",
        description="3.2 低档电流高斯噪声",
        sigma_i_ma=1.0,
    ),
    NoiseCase(
        code="I_MID",
        group="current_noise_only",
        description="3.2 中档电流高斯噪声",
        sigma_i_ma=10.0,
    ),
    NoiseCase(
        code="I_HIGH",
        group="current_noise_only",
        description="3.2 高档电流高斯噪声",
        sigma_i_ma=20.0,
    ),
    NoiseCase(
        code="BIAS",
        group="bias_only",
        description="3.3 小幅静态偏置误差",
        bias_u_mv=2.0,
        bias_i_ma=10.0,
    ),
    NoiseCase(
        code="OUTLIER",
        group="outlier_only",
        description="3.4 少量随机毛刺点",
        voltage_outlier_prob=0.003,
        current_outlier_prob=0.003,
        voltage_outlier_mv=25.0,
        current_outlier_ma=50.0,
    ),
    NoiseCase(
        code="DUAL_MID",
        group="voltage_current_noise",
        description="3.5 电压+电流同时噪声",
        sigma_u_mv=5.0,
        sigma_i_ma=10.0,
    ),
    NoiseCase(
        code="STRESS",
        group="noise_bias_outlier_stress",
        description="3.5 噪声+偏置+异常点压力测试",
        sigma_u_mv=10.0,
        sigma_i_ma=20.0,
        bias_u_mv=2.0,
        bias_i_ma=10.0,
        voltage_outlier_prob=0.005,
        current_outlier_prob=0.005,
        voltage_outlier_mv=40.0,
        current_outlier_ma=80.0,
    ),
)


def _seed_for(base_dataset_code: str, case_code: str) -> int:
    digest = hashlib.sha256(f"{base_dataset_code}:{case_code}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False) % (2**32 - 1)


def _signed_spikes(rng: np.random.Generator, count: int, amplitude: float) -> np.ndarray:
    if amplitude <= 0.0:
        return np.zeros(count, dtype=float)
    signs = np.where(rng.random(count) < 0.5, -1.0, 1.0)
    return amplitude * signs


def _list_base_dataset_files() -> list[Path]:
    dataset_files = sorted(BASE_DATASET_DIR.glob("*_simulation_dataset.csv"))
    return [path for path in dataset_files if path.name != "simulation_manifest.csv"]


def _apply_noise_case(base_df: pd.DataFrame, base_dataset_code: str, case: NoiseCase) -> tuple[pd.DataFrame, dict[str, object]]:
    seed = _seed_for(base_dataset_code, case.code)
    rng = np.random.default_rng(seed)
    sample_count = len(base_df)

    voltage_gaussian_v = (case.sigma_u_mv / 1000.0) * rng.standard_normal(sample_count)
    current_gaussian_a = (case.sigma_i_ma / 1000.0) * rng.standard_normal(sample_count)

    voltage_bias_v = np.full(sample_count, case.bias_u_mv / 1000.0, dtype=float)
    current_bias_a = np.full(sample_count, case.bias_i_ma / 1000.0, dtype=float)

    voltage_outlier_flag = rng.random(sample_count) < case.voltage_outlier_prob
    current_outlier_flag = rng.random(sample_count) < case.current_outlier_prob
    voltage_outlier_v = np.zeros(sample_count, dtype=float)
    current_outlier_a = np.zeros(sample_count, dtype=float)
    voltage_outlier_v[voltage_outlier_flag] = _signed_spikes(
        rng,
        int(voltage_outlier_flag.sum()),
        case.voltage_outlier_mv / 1000.0,
    )
    current_outlier_a[current_outlier_flag] = _signed_spikes(
        rng,
        int(current_outlier_flag.sum()),
        case.current_outlier_ma / 1000.0,
    )

    total_voltage_noise_v = voltage_gaussian_v + voltage_bias_v + voltage_outlier_v
    total_current_noise_a = current_gaussian_a + current_bias_a + current_outlier_a

    noisy_df = base_df.copy()
    noisy_df["base_dataset_code"] = base_dataset_code
    noisy_df["noise_case_code"] = case.code
    noisy_df["noise_group"] = case.group
    noisy_df["rng_seed"] = seed
    noisy_df["U_gaussian_noise_v"] = voltage_gaussian_v
    noisy_df["I_gaussian_noise_a"] = current_gaussian_a
    noisy_df["U_bias_v"] = voltage_bias_v
    noisy_df["I_bias_a"] = current_bias_a
    noisy_df["U_outlier_v"] = voltage_outlier_v
    noisy_df["I_outlier_a"] = current_outlier_a
    noisy_df["U_outlier_flag"] = voltage_outlier_flag.astype(int)
    noisy_df["I_outlier_flag"] = current_outlier_flag.astype(int)
    noisy_df["U_noise_total_v"] = total_voltage_noise_v
    noisy_df["I_noise_total_a"] = total_current_noise_a
    noisy_df["U_meas_v"] = noisy_df["U_true_v"].to_numpy(dtype=float) + total_voltage_noise_v
    noisy_df["I_meas_a"] = noisy_df["I_true_a"].to_numpy(dtype=float) + total_current_noise_a

    summary_row = {
        "base_dataset_code": base_dataset_code,
        "noise_case_code": case.code,
        "noise_group": case.group,
        "description": case.description,
        "rng_seed": seed,
        "num_rows": sample_count,
        "sigma_u_mv": case.sigma_u_mv,
        "sigma_u2_v2": (case.sigma_u_mv / 1000.0) ** 2,
        "sigma_i_ma": case.sigma_i_ma,
        "sigma_i2_a2": (case.sigma_i_ma / 1000.0) ** 2,
        "bias_u_mv": case.bias_u_mv,
        "bias_i_ma": case.bias_i_ma,
        "voltage_outlier_prob_pct": 100.0 * case.voltage_outlier_prob,
        "current_outlier_prob_pct": 100.0 * case.current_outlier_prob,
        "voltage_outlier_mv": case.voltage_outlier_mv,
        "current_outlier_ma": case.current_outlier_ma,
        "observed_u_noise_mean_mv": float(np.mean(total_voltage_noise_v) * 1000.0),
        "observed_u_noise_std_mv": float(np.std(total_voltage_noise_v) * 1000.0),
        "observed_i_noise_mean_ma": float(np.mean(total_current_noise_a) * 1000.0),
        "observed_i_noise_std_ma": float(np.std(total_current_noise_a) * 1000.0),
        "voltage_outlier_count": int(voltage_outlier_flag.sum()),
        "current_outlier_count": int(current_outlier_flag.sum()),
    }
    return noisy_df, summary_row


def _build_case_catalog() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for case in NOISE_CASES:
        row = asdict(case)
        row["sigma_u2_v2"] = (case.sigma_u_mv / 1000.0) ** 2
        row["sigma_i2_a2"] = (case.sigma_i_ma / 1000.0) ** 2
        row["voltage_outlier_prob_pct"] = 100.0 * case.voltage_outlier_prob
        row["current_outlier_prob_pct"] = 100.0 * case.current_outlier_prob
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    if not BASE_DATASET_DIR.exists():
        raise FileNotFoundError(
            f"Base dataset directory not found: {BASE_DATASET_DIR}. "
            "Please generate the experiment checklist datasets first."
        )

    OUTPUT_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_TABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, object]] = []
    for base_path in _list_base_dataset_files():
        base_df = pd.read_csv(base_path)
        base_dataset_code = base_path.name.replace("_simulation_dataset.csv", "")
        for case in NOISE_CASES:
            noisy_df, summary_row = _apply_noise_case(base_df, base_dataset_code, case)
            output_path = OUTPUT_DATASET_DIR / f"{base_dataset_code}_{case.code}_noise_dataset.csv"
            noisy_df.to_csv(output_path, index=False)
            summary_row["source_dataset"] = str(base_path.relative_to(REPO_ROOT))
            summary_row["output_file"] = str(output_path.relative_to(REPO_ROOT))
            manifest_rows.append(summary_row)
            print(f"[done] {base_dataset_code} + {case.code} -> {output_path.relative_to(REPO_ROOT)}")

    manifest_df = pd.DataFrame(manifest_rows).sort_values(
        by=["base_dataset_code", "noise_case_code"],
        ignore_index=True,
    )
    case_catalog_df = _build_case_catalog().sort_values(by="code", ignore_index=True)
    summary_df = (
        manifest_df.groupby(["noise_case_code", "noise_group"], as_index=False)[
            [
                "num_rows",
                "observed_u_noise_std_mv",
                "observed_i_noise_std_ma",
                "voltage_outlier_count",
                "current_outlier_count",
            ]
        ]
        .agg(
            {
                "num_rows": "sum",
                "observed_u_noise_std_mv": "mean",
                "observed_i_noise_std_ma": "mean",
                "voltage_outlier_count": "sum",
                "current_outlier_count": "sum",
            }
        )
        .rename(
            columns={
                "num_rows": "total_rows",
                "observed_u_noise_std_mv": "avg_observed_u_noise_std_mv",
                "observed_i_noise_std_ma": "avg_observed_i_noise_std_ma",
            }
        )
    )

    manifest_path = OUTPUT_TABLE_DIR / "noise_injection_manifest.csv"
    case_catalog_path = OUTPUT_TABLE_DIR / "noise_case_catalog.csv"
    summary_path = OUTPUT_TABLE_DIR / "noise_case_rollup.csv"
    manifest_df.to_csv(manifest_path, index=False)
    case_catalog_df.to_csv(case_catalog_path, index=False)
    summary_df.to_csv(summary_path, index=False)

    print(f"Saved manifest to: {manifest_path.relative_to(REPO_ROOT)}")
    print(f"Saved case catalog to: {case_catalog_path.relative_to(REPO_ROOT)}")
    print(f"Saved case rollup to: {summary_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
