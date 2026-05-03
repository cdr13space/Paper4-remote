from __future__ import annotations

import os
import runpy
from pathlib import Path

import pandas as pd

from _common import ensure_output_dirs, load_config
from src.utils.io_utils import read_table, resolve_path
from src.utils.smoothing import total_variation


def run_script(relative_path: str) -> None:
    runpy.run_path(str(resolve_path(relative_path)), run_name="__main__")


def summarize_results(config: dict) -> Path:
    results_dir = Path(config["paths"]["results_dir"])
    state_df = read_table(results_dir / "tables" / "state_estimation.csv")
    sop_df = read_table(results_dir / "tables" / "sop_estimation.csv")
    dcr_df = read_table(config["paths"]["dcr_summary_file"])
    teacher_df = read_table(config["paths"]["teacher_boundary_file"])

    summary_lines = [
        "teacher_guided_pipeline=enabled",
        f"teacher_boundary_rows={len(teacher_df)}",
        f"dcr_summary_rows={len(dcr_df)}",
        f"dcr_r0_mean_median_ohm={dcr_df['r0_mean_ohm'].median():.6g}",
        f"dcr_r0_std_median_ohm={dcr_df['r0_std_ohm'].median():.6g}",
    ]

    if "soc_abs_error" in state_df.columns:
        summary_lines.extend(
            [
                f"soc_mae={state_df['soc_abs_error'].mean():.6f}",
                f"soc_max_error={state_df['soc_abs_error'].max():.6f}",
            ]
        )
    if "raw_estimated_soc" in state_df.columns:
        summary_lines.extend(
            [
                f"soc_tv_raw={total_variation(state_df['raw_estimated_soc'].to_numpy()):.6f}",
                f"soc_tv_smoothed={total_variation(state_df['estimated_soc'].to_numpy()):.6f}",
            ]
        )
    if "teacher_soc_anchor" in state_df.columns:
        summary_lines.append("teacher_soc_anchor=used")

    summary_lines.extend(
        [
            f"discharge_current_a={float(sop_df['discharge_current_a'].iloc[0]):.6f}",
            f"charge_current_a={float(sop_df['charge_current_a'].iloc[0]):.6f}",
            f"discharge_active_constraint={sop_df['discharge_active_constraint'].iloc[0]}",
            f"charge_active_constraint={sop_df['charge_active_constraint'].iloc[0]}",
            f"teacher_limit_discharge_a={float(sop_df['teacher_limit_discharge_a'].iloc[0]) if pd.notna(sop_df['teacher_limit_discharge_a'].iloc[0]) else 'None'}",
            f"teacher_limit_charge_a={float(sop_df['teacher_limit_charge_a'].iloc[0]) if pd.notna(sop_df['teacher_limit_charge_a'].iloc[0]) else 'None'}",
            f"discharge_r0_std_ohm={float(sop_df['discharge_r0_std_ohm'].iloc[0]) if pd.notna(sop_df['discharge_r0_std_ohm'].iloc[0]) else 'None'}",
            f"charge_r0_std_ohm={float(sop_df['charge_r0_std_ohm'].iloc[0]) if pd.notna(sop_df['charge_r0_std_ohm'].iloc[0]) else 'None'}",
        ]
    )
    sop_seq_path = results_dir / "tables" / "sop_validation_sequence.csv"
    if resolve_path(sop_seq_path).exists():
        seq_df = read_table(sop_seq_path)
        if "discharge_current_smoothed_a" in seq_df.columns:
            summary_lines.extend(
                [
                    f"sop_discharge_tv_raw={total_variation(seq_df['discharge_current_a'].to_numpy()):.6f}",
                    f"sop_discharge_tv_smoothed={total_variation(seq_df['discharge_current_smoothed_a'].fillna(seq_df['discharge_current_a']).to_numpy()):.6f}",
                    f"sop_charge_tv_raw={total_variation(seq_df['charge_current_a'].to_numpy()):.6f}",
                    f"sop_charge_tv_smoothed={total_variation(seq_df['charge_current_smoothed_a'].fillna(seq_df['charge_current_a']).to_numpy()):.6f}",
                ]
            )

    summary_path = resolve_path(results_dir / "logs" / "full_pipeline_summary.txt")
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return summary_path


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    run_script("scripts/07_teacher_offline.py")
    run_script("scripts/02_static_dcr.py")
    run_script("scripts/05_state_estimation.py")
    run_script("scripts/06_sop_estimation.py")

    if os.getenv("FULL_PIPELINE_RUN_VALIDATION", "1") != "0":
        os.environ.setdefault("SOP_VALIDATION_STRIDE", "300")
        os.environ.setdefault("SOP_VALIDATION_MAX_ROWS", "0")
        run_script("scripts/07_sop_validation.py")

    summary_path = summarize_results(config)
    print(f"Saved full pipeline summary to {summary_path}.")


if __name__ == "__main__":
    main()
