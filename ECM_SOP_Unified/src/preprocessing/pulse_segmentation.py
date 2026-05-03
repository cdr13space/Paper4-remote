from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass
class PulseSegment:
    start_idx: int
    end_idx: int
    length: int
    mean_current_a: float
    direction: str
    soc: float | None
    voltage_before_v: float | None
    voltage_after_v: float | None


def segment_current_pulses(
    df: pd.DataFrame,
    current_threshold_a: float = 5.0,
    min_length: int = 2,
    rest_window: int = 2,
) -> list[PulseSegment]:
    current = df["current_a"].to_numpy(dtype=float)
    voltage = df["voltage_v"].to_numpy(dtype=float)
    soc = df["soc"].to_numpy(dtype=float) if "soc" in df.columns else np.full(len(df), np.nan)

    active = np.abs(current) >= current_threshold_a
    segments: list[PulseSegment] = []
    start: int | None = None

    for idx, is_active in enumerate(active):
        if is_active and start is None:
            start = idx
        if not is_active and start is not None:
            end = idx - 1
            if end - start + 1 >= min_length:
                segments.append(_build_segment(start, end, current, voltage, soc, rest_window))
            start = None

    if start is not None:
        end = len(df) - 1
        if end - start + 1 >= min_length:
            segments.append(_build_segment(start, end, current, voltage, soc, rest_window))
    return segments


def _build_segment(
    start: int,
    end: int,
    current: np.ndarray,
    voltage: np.ndarray,
    soc: np.ndarray,
    rest_window: int,
) -> PulseSegment:
    pre_slice = voltage[max(0, start - rest_window) : start]
    post_slice = voltage[end + 1 : min(len(voltage), end + 1 + rest_window)]
    mean_current = float(np.mean(current[start : end + 1]))
    soc_slice = soc[start : end + 1]
    valid_soc = soc_slice[np.isfinite(soc_slice)]
    soc_value = float(np.mean(valid_soc)) if len(valid_soc) else None
    return PulseSegment(
        start_idx=start,
        end_idx=end,
        length=end - start + 1,
        mean_current_a=mean_current,
        direction="discharge" if mean_current > 0 else "charge",
        soc=soc_value,
        voltage_before_v=float(np.mean(pre_slice)) if len(pre_slice) else None,
        voltage_after_v=float(np.mean(post_slice)) if len(post_slice) else None,
    )


def segments_to_frame(segments: list[PulseSegment]) -> pd.DataFrame:
    return pd.DataFrame([asdict(segment) for segment in segments])
