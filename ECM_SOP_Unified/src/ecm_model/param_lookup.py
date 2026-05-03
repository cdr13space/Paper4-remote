from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.ecm_model.second_order_ecm import ECMParameters
from src.utils.io_utils import read_table


_COLUMN_ALIASES = {
    "soc": "soc",
    "r0": "r0_ohm",
    "r0_ohm": "r0_ohm",
    "r0_dis": "r0_discharge_ohm",
    "r0_dis_ohm": "r0_discharge_ohm",
    "r0_discharge": "r0_discharge_ohm",
    "r0_discharge_ohm": "r0_discharge_ohm",
    "r0_chg": "r0_charge_ohm",
    "r0_chg_ohm": "r0_charge_ohm",
    "r0_charge": "r0_charge_ohm",
    "r0_charge_ohm": "r0_charge_ohm",
    "r1": "r1_ohm",
    "r1_ohm": "r1_ohm",
    "r2": "r2_ohm",
    "r2_ohm": "r2_ohm",
    "c1": "c1_f",
    "c1_f": "c1_f",
    "c2": "c2_f",
    "c2_f": "c2_f",
}


class ECMParameterLookupTable:
    def __init__(self, table: pd.DataFrame) -> None:
        self.table = table.sort_values("soc").reset_index(drop=True)
        self._soc_grid = self.table["soc"].to_numpy(dtype=float)

    @classmethod
    def from_dataframe(cls, df: pd.DataFrame) -> "ECMParameterLookupTable":
        rename_map: dict[str, str] = {}
        for column in df.columns:
            normalized = str(column).replace("\ufeff", "").strip().lower()
            alias = _COLUMN_ALIASES.get(normalized)
            if alias is not None:
                rename_map[column] = alias

        working = df.rename(columns=rename_map).copy()
        required = {"soc", "r1_ohm", "r2_ohm", "c1_f", "c2_f"}
        has_single_r0 = "r0_ohm" in working.columns
        has_discharge_r0 = "r0_discharge_ohm" in working.columns
        missing = required.difference(working.columns)
        if not has_single_r0 and not has_discharge_r0:
            missing.add("r0_ohm or r0_discharge_ohm")
        if missing:
            raise KeyError(f"Missing ECM parameter columns: {sorted(missing)}")

        columns = list(required)
        if has_single_r0:
            columns.append("r0_ohm")
        if "r0_discharge_ohm" in working.columns:
            columns.append("r0_discharge_ohm")
        if "r0_charge_ohm" in working.columns:
            columns.append("r0_charge_ohm")

        parameter_df = working[columns].apply(pd.to_numeric, errors="coerce").dropna()
        if parameter_df.empty:
            raise ValueError("No valid ECM parameter rows were found.")

        if "r0_discharge_ohm" in parameter_df.columns:
            parameter_df["r0_ohm"] = parameter_df["r0_discharge_ohm"]

        if float(parameter_df["soc"].abs().max()) > 1.0 + 1e-9:
            parameter_df["soc"] = parameter_df["soc"] / 100.0

        parameter_df["soc"] = parameter_df["soc"].clip(lower=0.0, upper=1.0)
        parameter_df = (
            parameter_df.groupby("soc", as_index=False)
            .mean(numeric_only=True)
            .sort_values("soc")
            .reset_index(drop=True)
        )
        return cls(parameter_df)

    @classmethod
    def from_file(
        cls,
        path_like: str | Path,
        sheet_name: str | None = None,
    ) -> "ECMParameterLookupTable":
        df = read_table(path_like, sheet_name=sheet_name)
        return cls.from_dataframe(df)

    @property
    def soc_min(self) -> float:
        return float(self._soc_grid.min())

    @property
    def soc_max(self) -> float:
        return float(self._soc_grid.max())

    def interpolate_row(self, soc: float, direction: str | None = None, current_a: float | None = None) -> dict[str, float]:
        bounded_soc = float(np.clip(soc, self.soc_min, self.soc_max))
        row = {"soc": bounded_soc}
        for column in ("r0_ohm", "r1_ohm", "r2_ohm", "c1_f", "c2_f"):
            row[column] = float(np.interp(bounded_soc, self._soc_grid, self.table[column]))
        for column in ("r0_discharge_ohm", "r0_charge_ohm"):
            if column in self.table.columns:
                row[column] = float(np.interp(bounded_soc, self._soc_grid, self.table[column]))

        selected_r0_column = self._resolve_r0_column(direction=direction, current_a=current_a)
        if selected_r0_column in row:
            row["r0_ohm"] = row[selected_r0_column]
        return row

    def parameters(
        self,
        soc: float,
        capacity_ah: float,
        coulombic_efficiency: float = 1.0,
        direction: str | None = None,
        current_a: float | None = None,
    ) -> ECMParameters:
        row = self.interpolate_row(soc, direction=direction, current_a=current_a)
        return ECMParameters(
            r0_ohm=row["r0_ohm"],
            r1_ohm=row["r1_ohm"],
            r2_ohm=row["r2_ohm"],
            c1_f=row["c1_f"],
            c2_f=row["c2_f"],
            capacity_ah=float(capacity_ah),
            coulombic_efficiency=float(coulombic_efficiency),
        )

    def _resolve_r0_column(self, direction: str | None = None, current_a: float | None = None) -> str:
        if "r0_discharge_ohm" in self.table.columns:
            return "r0_discharge_ohm"
        return "r0_ohm"
