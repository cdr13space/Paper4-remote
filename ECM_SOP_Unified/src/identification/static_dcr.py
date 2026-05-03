from __future__ import annotations

import pandas as pd


def compute_static_dcr_from_segments(segments_df: pd.DataFrame) -> pd.DataFrame:
    working = segments_df.copy()
    voltage_delta = working["voltage_after_v"] - working["voltage_before_v"]
    current_step = working["mean_current_a"].replace(0.0, pd.NA)
    working["r0_ohm"] = (-voltage_delta / current_step).astype(float)
    return working
