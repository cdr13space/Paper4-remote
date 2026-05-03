from __future__ import annotations

import numpy as np
import pandas as pd


class TeacherConstraintTable:
    def __init__(self, table: pd.DataFrame) -> None:
        self.table = table.copy()

    def lookup_current_limit(self, soc: float, temperature_k: float, direction: str) -> float | None:
        subset = self.table.loc[self.table["direction"] == direction]
        if subset.empty:
            return None
        distance = (subset["soc"] - soc).abs() + 0.01 * (subset["temperature_k"] - temperature_k).abs()
        row = subset.iloc[int(np.argmin(distance.to_numpy()))]
        value = float(row["max_current_a"])
        return value if direction == "discharge" else -value
