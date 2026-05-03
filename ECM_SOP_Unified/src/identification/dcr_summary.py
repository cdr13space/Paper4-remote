from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.identification.static_dcr import compute_static_dcr_from_segments
from src.preprocessing.data_loader import load_dcr_channel
from src.preprocessing.pulse_segmentation import segment_current_pulses, segments_to_frame
from src.utils.io_utils import resolve_path


@dataclass(frozen=True)
class DCRSource:
    label: str
    path: str
    temperature_k: float
    channels: tuple[int, ...] = (1, 2, 3, 4)


class DCRSummaryTable:
    def __init__(self, table: pd.DataFrame) -> None:
        self.table = table.copy()

    def lookup_r0_stats(self, soc: float, temperature_k: float, direction: str) -> dict[str, float] | None:
        subset = self.table.loc[self.table["direction"] == direction]
        if subset.empty:
            return None
        distance = (subset["soc"] - soc).abs() + 0.01 * (subset["temperature_k"] - temperature_k).abs()
        row = subset.iloc[int(np.argmin(distance.to_numpy()))]
        return {key: float(row[key]) for key in row.index if pd.notna(row[key]) and isinstance(row[key], (int, float, np.floating))}

    def lookup_r0_std_ohm(self, soc: float, temperature_k: float, direction: str) -> float | None:
        stats = self.lookup_r0_stats(soc=soc, temperature_k=temperature_k, direction=direction)
        if stats is None:
            return None
        value = stats.get("r0_std_ohm")
        if value is None or not np.isfinite(value):
            return None
        return float(value)

    def lookup_r0_mean_ohm(self, soc: float, temperature_k: float, direction: str) -> float | None:
        stats = self.lookup_r0_stats(soc=soc, temperature_k=temperature_k, direction=direction)
        if stats is None:
            return None
        value = stats.get("r0_mean_ohm")
        if value is None or not np.isfinite(value):
            return None
        return float(value)


def default_dcr_sources() -> list[DCRSource]:
    return [
        DCRSource(label="05c50", path="../DCR代码/1_数据预处理/05c50/0.5C-dcr.csv", temperature_k=298.15),
        DCRSource(label="1c50", path="../DCR代码/1_数据预处理/1c50/1C-dcr.csv", temperature_k=298.15),
        DCRSource(label="1c100", path="../DCR代码/1_数据预处理/1c100/1C-1C.csv", temperature_k=298.15),
    ]


def compute_static_dcr_samples(
    sources: list[DCRSource],
    current_threshold_a: float,
    min_length: int,
) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for source in sources:
        path = resolve_path(source.path)
        if not path.exists():
            continue
        for channel in source.channels:
            channel_df = load_dcr_channel(path, channel=channel)
            segments = segment_current_pulses(
                channel_df,
                current_threshold_a=current_threshold_a,
                min_length=min_length,
            )
            segment_df = segments_to_frame(segments)
            if segment_df.empty:
                continue
            dcr_df = compute_static_dcr_from_segments(segment_df)
            if dcr_df.empty:
                continue
            standardized = pd.DataFrame(
                {
                    "source": source.label,
                    "source_file": str(path),
                    "channel": channel,
                    "temperature_k": source.temperature_k,
                    "soc": pd.to_numeric(dcr_df.get("soc"), errors="coerce"),
                    "direction": dcr_df.get("direction"),
                    "r0_ohm": pd.to_numeric(dcr_df.get("r0_ohm"), errors="coerce"),
                    "mean_current_a": pd.to_numeric(dcr_df.get("mean_current_a"), errors="coerce"),
                }
            )
            rows.append(standardized)
    if not rows:
        return pd.DataFrame(
            columns=[
                "source",
                "source_file",
                "channel",
                "temperature_k",
                "soc",
                "direction",
                "r0_ohm",
            ]
        )
    samples = pd.concat(rows, ignore_index=True)
    samples["r0_ohm"] = pd.to_numeric(samples["r0_ohm"], errors="coerce")
    samples["soc"] = pd.to_numeric(samples["soc"], errors="coerce")
    samples["temperature_k"] = pd.to_numeric(samples["temperature_k"], errors="coerce")
    return samples


def filter_dcr_samples(
    samples_df: pd.DataFrame,
    min_r0_ohm: float,
    max_r0_ohm: float,
) -> pd.DataFrame:
    working = samples_df.copy()
    working = working.replace([np.inf, -np.inf], np.nan)
    working = working.dropna(subset=["soc", "direction", "temperature_k", "r0_ohm"])
    working = working[(working["r0_ohm"] >= min_r0_ohm) & (working["r0_ohm"] <= max_r0_ohm)]
    return working.reset_index(drop=True)


def build_dcr_r0_surface(
    samples_df: pd.DataFrame,
    soc_digits: int,
    temperature_digits: int,
    z_score: float = 1.96,
) -> pd.DataFrame:
    if samples_df.empty:
        return pd.DataFrame(
            columns=[
                "soc",
                "temperature_k",
                "direction",
                "r0_mean_ohm",
                "r0_median_ohm",
                "r0_std_ohm",
                "r0_ci_low_ohm",
                "r0_ci_high_ohm",
                "count",
                "channel_count",
                "source_count",
            ]
        )

    working = samples_df.copy()
    working["soc_bin"] = working["soc"].round(soc_digits)
    working["temperature_bin"] = working["temperature_k"].round(temperature_digits)

    summary = (
        working.groupby(["soc_bin", "temperature_bin", "direction"], as_index=False)
        .agg(
            r0_mean_ohm=("r0_ohm", "mean"),
            r0_median_ohm=("r0_ohm", "median"),
            r0_std_ohm=("r0_ohm", "std"),
            r0_min_ohm=("r0_ohm", "min"),
            r0_max_ohm=("r0_ohm", "max"),
            count=("r0_ohm", "size"),
            channel_count=("channel", "nunique"),
            source_count=("source", "nunique"),
        )
        .rename(columns={"soc_bin": "soc", "temperature_bin": "temperature_k"})
        .sort_values(["direction", "temperature_k", "soc"])
        .reset_index(drop=True)
    )
    summary["r0_std_ohm"] = summary["r0_std_ohm"].fillna(0.0)
    summary["r0_ci_low_ohm"] = np.clip(summary["r0_mean_ohm"] - z_score * summary["r0_std_ohm"], 0.0, None)
    summary["r0_ci_high_ohm"] = summary["r0_mean_ohm"] + z_score * summary["r0_std_ohm"]
    return summary
