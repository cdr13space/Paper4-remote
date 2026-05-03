from __future__ import annotations

from pathlib import Path

from _common import ensure_output_dirs, load_config
from src.identification.dcr_summary import (
    build_dcr_r0_surface,
    compute_static_dcr_samples,
    default_dcr_sources,
    filter_dcr_samples,
)
from src.identification.static_dcr import compute_static_dcr_from_segments
from src.preprocessing.data_loader import load_identification_series
from src.preprocessing.pulse_segmentation import segment_current_pulses, segments_to_frame
from src.utils.io_utils import resolve_path, write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    segments_path = resolve_path(Path(config["paths"]["processed_dir"]) / "charge_segments" / "channel1_segments.csv")
    if segments_path.exists():
        import pandas as pd

        segments_df = pd.read_csv(segments_path)
    else:
        dcr_df = load_identification_series(
            config["paths"]["dcr_sample_file"],
            channel=1,
            default_initial_soc=float(config["estimation"]["initial_soc"]),
            default_temperature_k=float(config["battery"]["nominal_temperature_k"]),
        )
        segments_df = segments_to_frame(
            segment_current_pulses(
                dcr_df,
                current_threshold_a=float(config["preprocessing"]["pulse_current_threshold_a"]),
                min_length=int(config["preprocessing"]["pulse_min_length"]),
            )
        )

    dcr_df = compute_static_dcr_from_segments(segments_df)
    sample_output = write_table(dcr_df, Path(config["paths"]["params_dir"]) / "static_dcr_channel1.csv")

    all_samples = compute_static_dcr_samples(
        sources=default_dcr_sources(),
        current_threshold_a=float(config["preprocessing"]["pulse_current_threshold_a"]),
        min_length=int(config["preprocessing"]["pulse_min_length"]),
    )
    filtered_samples = filter_dcr_samples(
        all_samples,
        min_r0_ohm=float(config["dcr"]["min_r0_ohm"]),
        max_r0_ohm=float(config["dcr"]["max_r0_ohm"]),
    )
    summary_df = build_dcr_r0_surface(
        filtered_samples,
        soc_digits=int(config["dcr"]["soc_round_digits"]),
        temperature_digits=int(config["dcr"]["temperature_round_digits"]),
    )

    samples_output = write_table(filtered_samples, Path(config["paths"]["dcr_samples_file"]))
    summary_output = write_table(summary_df, Path(config["paths"]["dcr_summary_file"]))
    print(f"Saved single-run static DCR results to {sample_output}.")
    print(f"Saved aggregated DCR samples with {len(filtered_samples)} rows to {samples_output}.")
    print(f"Saved aggregated DCR summary with {len(summary_df)} rows to {summary_output}.")


if __name__ == "__main__":
    main()
