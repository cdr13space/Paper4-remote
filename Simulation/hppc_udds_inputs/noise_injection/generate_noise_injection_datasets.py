from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd


REPO_ROOT = Path(__file__).resolve().parents[3]
BASE_DATASET_DIR = REPO_ROOT / "Simulation" / "hppc_udds_inputs" / "datasets"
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
    sigma_u_pos_mv: float = 0.0
    sigma_u_neg_mv: float = 0.0
    sigma_i_pos_ma: float = 0.0
    sigma_i_neg_ma: float = 0.0
    bias_u_mv: float = 0.0
    bias_i_ma: float = 0.0
    voltage_outlier_prob: float = 0.0
    current_outlier_prob: float = 0.0
    voltage_outlier_mv: float = 0.0
    current_outlier_ma: float = 0.0


NOISE_CASES: tuple[NoiseCase, ...] = (
    NoiseCase(code="U_LOW", group="voltage_noise_only", description="Low voltage Gaussian noise", sigma_u_mv=1.0),
    NoiseCase(code="U_MID", group="voltage_noise_only", description="Mid voltage Gaussian noise", sigma_u_mv=5.0),
    NoiseCase(code="U_HIGH", group="voltage_noise_only", description="High voltage Gaussian noise", sigma_u_mv=10.0),
    NoiseCase(code="I_LOW", group="current_noise_only", description="Low current Gaussian noise", sigma_i_ma=1.0),
    NoiseCase(code="I_MID", group="current_noise_only", description="Mid current Gaussian noise", sigma_i_ma=10.0),
    NoiseCase(code="I_HIGH", group="current_noise_only", description="High current Gaussian noise", sigma_i_ma=20.0),
    NoiseCase(code="BIAS", group="bias_only", description="Small static bias", bias_u_mv=2.0, bias_i_ma=10.0),
    NoiseCase(
        code="OUTLIER",
        group="outlier_only",
        description="Random spikes",
        voltage_outlier_prob=0.003,
        current_outlier_prob=0.003,
        voltage_outlier_mv=25.0,
        current_outlier_ma=50.0,
    ),
    NoiseCase(
        code="DUAL_MID",
        group="voltage_current_noise",
        description="Voltage and current noise together",
        sigma_u_mv=5.0,
        sigma_i_ma=10.0,
    ),
    NoiseCase(
        code="STRESS",
        group="noise_bias_outlier_stress",
        description="Noise, bias and outlier stress test",
        sigma_u_mv=10.0,
        sigma_i_ma=20.0,
        bias_u_mv=2.0,
        bias_i_ma=10.0,
        voltage_outlier_prob=0.005,
        current_outlier_prob=0.005,
        voltage_outlier_mv=40.0,
        current_outlier_ma=80.0,
    ),
    NoiseCase(
        code="U_ASYM",
        group="voltage_asymmetric_noise",
        description="Asymmetric voltage noise",
        sigma_u_pos_mv=8.0,
        sigma_u_neg_mv=3.0,
    ),
    NoiseCase(
        code="I_ASYM",
        group="current_asymmetric_noise",
        description="Asymmetric current noise",
        sigma_i_pos_ma=18.0,
        sigma_i_neg_ma=6.0,
    ),
    NoiseCase(
        code="DUAL_ASYM",
        group="voltage_current_asymmetric_noise",
        description="Asymmetric voltage and current noise together",
        sigma_u_pos_mv=8.0,
        sigma_u_neg_mv=3.0,
        sigma_i_pos_ma=18.0,
        sigma_i_neg_ma=6.0,
    ),
    NoiseCase(
        code="STRESS_ASYM",
        group="asymmetric_noise_bias_outlier_stress",
        description="Asymmetric noise with bias and outliers",
        sigma_u_pos_mv=10.0,
        sigma_u_neg_mv=4.0,
        sigma_i_pos_ma=20.0,
        sigma_i_neg_ma=8.0,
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


def _split_normal_noise(rng: np.random.Generator, count: int, sigma_pos: float, sigma_neg: float) -> np.ndarray:
    if sigma_pos <= 0.0 and sigma_neg <= 0.0:
        return np.zeros(count, dtype=float)
    base = rng.standard_normal(count)
    noise = np.empty(count, dtype=float)
    positive_mask = base >= 0.0
    noise[positive_mask] = base[positive_mask] * sigma_pos
    noise[~positive_mask] = base[~positive_mask] * sigma_neg
    return noise


def _list_base_dataset_files() -> list[Path]:
    dataset_files = sorted(BASE_DATASET_DIR.glob("*_simulation_dataset.csv"))
    return [path for path in dataset_files if path.name != "simulation_manifest.csv"]


def _apply_noise_case(base_df: pd.DataFrame, base_dataset_code: str, case: NoiseCase) -> tuple[pd.DataFrame, dict[str, object]]:
    seed = _seed_for(base_dataset_code, case.code)
    rng = np.random.default_rng(seed)
    sample_count = len(base_df)

    voltage_gaussian_v = (case.sigma_u_mv / 1000.0) * rng.standard_normal(sample_count)
    current_gaussian_a = (case.sigma_i_ma / 1000.0) * rng.standard_normal(sample_count)
    voltage_asymmetric_v = _split_normal_noise(
        rng,
        sample_count,
        sigma_pos=case.sigma_u_pos_mv / 1000.0,
        sigma_neg=case.sigma_u_neg_mv / 1000.0,
    )
    current_asymmetric_a = _split_normal_noise(
        rng,
        sample_count,
        sigma_pos=case.sigma_i_pos_ma / 1000.0,
        sigma_neg=case.sigma_i_neg_ma / 1000.0,
    )
    voltage_bias_v = np.full(sample_count, case.bias_u_mv / 1000.0, dtype=float)
    current_bias_a = np.full(sample_count, case.bias_i_ma / 1000.0, dtype=float)

    voltage_outlier_flag = rng.random(sample_count) < case.voltage_outlier_prob
    current_outlier_flag = rng.random(sample_count) < case.current_outlier_prob
    voltage_outlier_v = np.zeros(sample_count, dtype=float)
    current_outlier_a = np.zeros(sample_count, dtype=float)
    voltage_outlier_v[voltage_outlier_flag] = _signed_spikes(rng, int(voltage_outlier_flag.sum()), case.voltage_outlier_mv / 1000.0)
    current_outlier_a[current_outlier_flag] = _signed_spikes(rng, int(current_outlier_flag.sum()), case.current_outlier_ma / 1000.0)

    total_voltage_noise_v = voltage_gaussian_v + voltage_asymmetric_v + voltage_bias_v + voltage_outlier_v
    total_current_noise_a = current_gaussian_a + current_asymmetric_a + current_bias_a + current_outlier_a

    noisy_df = base_df.copy()
    noisy_df["base_dataset_code"] = base_dataset_code
    noisy_df["noise_case_code"] = case.code
    noisy_df["noise_group"] = case.group
    noisy_df["rng_seed"] = seed
    noisy_df["U_gaussian_noise_v"] = voltage_gaussian_v
    noisy_df["I_gaussian_noise_a"] = current_gaussian_a
    noisy_df["U_asymmetric_noise_v"] = voltage_asymmetric_v
    noisy_df["I_asymmetric_noise_a"] = current_asymmetric_a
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
        "sigma_u_pos_mv": case.sigma_u_pos_mv,
        "sigma_u_neg_mv": case.sigma_u_neg_mv,
        "sigma_i_pos_ma": case.sigma_i_pos_ma,
        "sigma_i_neg_ma": case.sigma_i_neg_ma,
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
        raise FileNotFoundError(f"Base dataset directory not found: {BASE_DATASET_DIR}")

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

    manifest_df = pd.DataFrame(manifest_rows).sort_values(by=["base_dataset_code", "noise_case_code"], ignore_index=True)
    case_catalog_df = _build_case_catalog().sort_values(by="code", ignore_index=True)
    summary_df = (
        manifest_df.groupby(["noise_case_code", "noise_group"], as_index=False)[
            ["num_rows", "observed_u_noise_std_mv", "observed_i_noise_std_ma", "voltage_outlier_count", "current_outlier_count"]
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
        .rename(columns={"num_rows": "total_rows"})
    )

    manifest_df.to_csv(OUTPUT_TABLE_DIR / "noise_injection_manifest.csv", index=False)
    case_catalog_df.to_csv(OUTPUT_TABLE_DIR / "noise_case_catalog.csv", index=False)
    summary_df.to_csv(OUTPUT_TABLE_DIR / "noise_case_rollup.csv", index=False)
    print(f"Saved manifest to: {(OUTPUT_TABLE_DIR / 'noise_injection_manifest.csv').relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
