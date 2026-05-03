from __future__ import annotations

import argparse
from copy import deepcopy
import zlib
from pathlib import Path

import pandas as pd
import yaml

from minimal_revision.evaluate_minimal import MODE_LABELS, compute_metrics, run_proposed_method
from minimal_revision.export_tables_figures import export_figures, export_noise_sweep_figure, export_tables
from minimal_revision.noise_injection import inject_noise
from minimal_revision.profiles import load_udds_profile, make_low_excitation_profile


ROOT = Path(__file__).resolve().parent


def load_config(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _config_with_noise_scale(config: dict, scale: float) -> dict:
    cfg = deepcopy(config)
    noise = cfg.setdefault("noise", {})
    base_noise = config.get("noise", {})
    noise["voltage_high_std_V"] = float(base_noise.get("voltage_high_std_V", 0.010)) * scale
    noise["current_high_ratio_full_scale"] = float(base_noise.get("current_high_ratio_full_scale", 0.005)) * scale
    return cfg


def run_noise_level_sweep(profile: pd.DataFrame, config: dict) -> tuple[
    dict[str, pd.DataFrame],
    dict[tuple[str, str, int], pd.DataFrame],
    list[tuple[str, str]],
]:
    levels = [
        ("Low", 0.25),
        ("Medium", 0.60),
        ("High", 1.00),
        ("1.5x High", 1.50),
    ]
    seeds = [101, 131, 173, 211, 257]
    base_voltage_mv = 1000.0 * float(config.get("noise", {}).get("voltage_high_std_V", 0.010))
    base_current_pct = 100.0 * float(config.get("noise", {}).get("current_high_ratio_full_scale", 0.005))
    level_titles = [
        (name, f"{name}\n{base_voltage_mv * scale:.1f} mV, {base_current_pct * scale:.3f}% FS")
        for name, scale in levels
    ]

    reference_results: dict[str, pd.DataFrame] = {}
    ref_cfg = _config_with_noise_scale(config, 0.0)
    ref_profile = inject_noise(profile, "clean", ref_cfg, seed=seeds[0])
    for mode in ("full_proposed",):
        reference_results[mode] = run_proposed_method(ref_profile, ref_cfg, method_mode=mode)

    sweep_results: dict[tuple[str, str, int], pd.DataFrame] = {}
    for level_name, scale in levels:
        cfg = _config_with_noise_scale(config, scale)
        for seed in seeds:
            noisy = inject_noise(profile, "dual_noise", cfg, seed=seed)
            for mode in ("full_proposed",):
                sweep_results[(level_name, mode, seed)] = run_proposed_method(noisy, cfg, method_mode=mode)
    return reference_results, sweep_results, level_titles


def main() -> None:
    parser = argparse.ArgumentParser(description="Run minimal revision Ro estimation experiments.")
    parser.add_argument("--config", default="configs/minimal_revision.yaml")
    args = parser.parse_args()
    config = load_config(ROOT / args.config)

    udds = load_udds_profile(ROOT / config["data"]["udds_profile"])
    low = make_low_excitation_profile(udds, config)
    profiles = {"UDDS": udds, "Low-excitation": low}
    cases = ["clean", "u_high", "i_high", "dual_noise"]
    modes = ["plain_ffrls", "gate_only", "without_correction", "without_pe_gate", "full_proposed"]

    results: dict[tuple[str, str, str], pd.DataFrame] = {}
    metrics: list[dict[str, object]] = []
    for profile_name, profile in profiles.items():
        for case in cases:
            seed = 31 + zlib.crc32(f"{profile_name}:{case}".encode("utf-8")) % 10000
            noisy = inject_noise(profile, case, config, seed=seed)
            for mode in modes:
                if mode != "plain_ffrls" and mode not in {"gate_only", "full_proposed", "without_correction", "without_pe_gate"}:
                    continue
                result = run_proposed_method(noisy, config, method_mode=mode)
                key = (profile_name, case, mode)
                results[key] = result
                metrics.append(compute_metrics(result, method_name=MODE_LABELS[mode], config=config))

    metrics_df = pd.DataFrame(metrics)
    table_cases = [
        ("UDDS", "Clean", "Plain FF-RLS"),
        ("UDDS", "Clean", "Proposed"),
        ("UDDS", "U-high", "Plain FF-RLS"),
        ("UDDS", "U-high", "Proposed"),
        ("UDDS", "Dual-noise", "Plain FF-RLS"),
        ("UDDS", "Dual-noise", "Proposed"),
        ("Low-excitation", "I-high", "Plain FF-RLS"),
        ("Low-excitation", "I-high", "Proposed"),
        ("Low-excitation", "Dual-noise", "Plain FF-RLS"),
        ("Low-excitation", "Dual-noise", "Proposed"),
    ]
    table1_rows = []
    for profile, case, method in table_cases:
        row = metrics_df[(metrics_df["Profile"] == profile) & (metrics_df["Case"] == case) & (metrics_df["Method"] == method)]
        if not row.empty:
            table1_rows.append(row.iloc[0])
    table1 = pd.DataFrame(table1_rows)[
        [
            "Profile",
            "Case",
            "Method",
            "Ro MAE (mOhm)",
            "Ro RMSE (mOhm)",
            "Stable ratio (%)",
            "Ro 95% coverage (%)",
            "Median Ro CI width (mOhm)",
        ]
    ]

    ablation_methods = ["Plain FF-RLS", "PE gate only", "w/o correction", "w/o PE gate", "Proposed"]
    table2 = metrics_df[
        (metrics_df["Profile"] == "Low-excitation")
        & (metrics_df["Case"] == "Dual-noise")
        & (metrics_df["Method"].isin(ablation_methods))
    ].copy()
    table2["Ro correction"] = table2["Method"].map(
        {"Plain FF-RLS": "No", "PE gate only": "No", "w/o correction": "No", "w/o PE gate": "Yes", "Proposed": "Yes"}
    )
    table2["PE gate"] = table2["Method"].map(
        {"Plain FF-RLS": "No", "PE gate only": "Yes", "w/o correction": "Yes", "w/o PE gate": "No", "Proposed": "Yes"}
    )
    table2["Ro CI"] = table2["Method"].map(
        {"Plain FF-RLS": "No", "PE gate only": "No", "w/o correction": "Yes", "w/o PE gate": "Yes", "Proposed": "Yes"}
    )
    table2 = table2[
        [
            "Method",
            "Ro correction",
            "PE gate",
            "Ro CI",
            "Ro MAE (mOhm)",
            "Stable ratio (%)",
            "Ro 95% coverage (%)",
            "Median Ro CI width (mOhm)",
        ]
    ]

    table_dir = ROOT / config["outputs"]["table_dir"]
    figure_dir = ROOT / config["outputs"]["figure_dir"]
    export_tables(table1, table2, table_dir)
    export_figures(results, figure_dir)
    reference_results, sweep_results, level_titles = run_noise_level_sweep(udds, config)
    export_noise_sweep_figure(reference_results, sweep_results, level_titles, figure_dir)

    metrics_df.to_csv(table_dir / "all_minimal_metrics.csv", index=False)
    print(f"Wrote tables to {table_dir}")
    print(f"Wrote figures to {figure_dir}")


if __name__ == "__main__":
    main()
