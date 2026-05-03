from __future__ import annotations

from pathlib import Path

from _common import ensure_output_dirs, load_config
from src.teacher.boundary_generator import build_teacher_current_boundary, load_teacher_current_samples
from src.utils.io_utils import resolve_path, write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    teacher_cfg = config.get("teacher", {})
    samples = load_teacher_current_samples(
        directory=config["paths"]["teacher_profile_dir"],
        include_gpr_profiles=bool(teacher_cfg.get("include_gpr_profiles", False)),
    )
    boundary = build_teacher_current_boundary(
        samples_df=samples,
        soc_digits=int(teacher_cfg.get("soc_round_digits", 2)),
        temperature_digits=int(teacher_cfg.get("temperature_round_digits", 1)),
    )

    output_path = write_table(boundary, Path(config["paths"]["teacher_boundary_file"]))
    summary_path = resolve_path(Path(config["paths"]["results_dir"]) / "logs" / "teacher_offline_summary.txt")
    summary_path.write_text(
        "\n".join(
            [
                f"samples={len(samples)}",
                f"boundary_rows={len(boundary)}",
                f"output_path={output_path}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Saved teacher boundary with {len(boundary)} rows to {output_path}.")


if __name__ == "__main__":
    main()
