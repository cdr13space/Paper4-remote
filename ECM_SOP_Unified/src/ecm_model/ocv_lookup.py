from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.preprocessing.ocv_extraction import load_ocv_loop, load_ocv_table


class OCVLookupTable:
    def __init__(self, table: pd.DataFrame) -> None:
        self.table = table.sort_values(["temperature_k", "soc"]).reset_index(drop=True)

    @classmethod
    def from_dataframe(cls, df: pd.DataFrame) -> "OCVLookupTable":
        required = {"soc", "temperature_k", "ocv_v"}
        missing = required.difference(df.columns)
        if missing:
            raise KeyError(f"Missing OCV columns: {sorted(missing)}")
        return cls(df[list(required)].copy())

    @classmethod
    def from_ocv_loop(cls, path_like: str | Path, sheet_name: str) -> "OCVLookupTable":
        return cls(load_ocv_table(path_like, sheet_name=sheet_name))

    @classmethod
    def from_file(cls, path_like: str | Path, sheet_name: str | None = None) -> "OCVLookupTable":
        return cls(load_ocv_table(path_like, sheet_name=sheet_name))

    def voltage(self, soc: float, temperature_k: float = 298.15) -> float:
        table = self._table_for_temperature(temperature_k)
        return float(np.interp(soc, table["soc"], table["ocv_v"]))

    def slope(self, soc: float, temperature_k: float = 298.15, delta_soc: float = 1e-4) -> float:
        soc_low = max(0.0, soc - delta_soc)
        soc_high = min(1.0, soc + delta_soc)
        if soc_high == soc_low:
            return 0.0
        return (self.voltage(soc_high, temperature_k) - self.voltage(soc_low, temperature_k)) / (soc_high - soc_low)

    def _table_for_temperature(self, temperature_k: float) -> pd.DataFrame:
        temperatures = np.sort(self.table["temperature_k"].unique())
        nearest_temp = temperatures[np.argmin(np.abs(temperatures - temperature_k))]
        return self.table.loc[self.table["temperature_k"] == nearest_temp, ["soc", "ocv_v"]]
