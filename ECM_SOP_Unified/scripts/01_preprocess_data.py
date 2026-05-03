from __future__ import annotations

from pathlib import Path

from _common import ensure_output_dirs, load_config
from src.preprocessing.data_loader import load_identification_series
from src.preprocessing.ocv_extraction import load_ocv_table
from src.preprocessing.pulse_segmentation import segment_current_pulses, segments_to_frame
from src.utils.io_utils import write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    dcr_df = load_identification_series(
        config["paths"]["dcr_sample_file"],
        channel=1,
        default_initial_soc=float(config["estimation"]["initial_soc"]),
        default_temperature_k=float(config["battery"]["nominal_temperature_k"]),
    )
    segments = segment_current_pulses(
        dcr_df,
        current_threshold_a=float(config["preprocessing"]["pulse_current_threshold_a"]),
        min_length=int(config["preprocessing"]["pulse_min_length"]),
    )
    segments_df = segments_to_frame(segments)
    write_table(segments_df, Path(config["paths"]["processed_dir"]) / "charge_segments" / "channel1_segments.csv")

    ocv_df = load_ocv_table(
        config["paths"]["ocv_table_file"],
        sheet_name=config["paths"].get("ocv_discharge_sheet"),
    )
    write_table(ocv_df, Path("data/ocv") / "ocv_discharge_lookup.csv")

    print(f"Saved {len(segments_df)} pulse segments.")
    print("Saved OCV lookup extracted from the configured OCV table.")


if __name__ == "__main__":
    main()
