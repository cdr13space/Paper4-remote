from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.utils.io_utils import read_table


def extract_ocv_points_from_rest(
    df: pd.DataFrame,
    rest_threshold_a: float = 0.5,
    soc_round_digits: int = 3,
    default_temperature_k: float = 298.15,
) -> pd.DataFrame:
    if "soc" not in df.columns:
        raise KeyError("OCV extraction requires a 'soc' column.")

    rest_df = df.loc[df["current_a"].abs() <= rest_threshold_a].copy()
    if rest_df.empty:
        raise ValueError("No rest samples found for OCV extraction.")

    if "temperature_k" not in rest_df.columns:
        rest_df["temperature_k"] = default_temperature_k

    rest_df["soc_bin"] = rest_df["soc"].round(soc_round_digits)
    return (
        rest_df.groupby(["soc_bin", "temperature_k"], as_index=False)
        .agg(ocv_v=("voltage_v", "mean"), count=("voltage_v", "size"))
        .rename(columns={"soc_bin": "soc"})
        .sort_values(["temperature_k", "soc"])
        .reset_index(drop=True)
    )


def load_ocv_loop(path_like: str | Path, sheet_name: str) -> pd.DataFrame:
    df = read_table(path_like, sheet_name=sheet_name)
    columns = {str(column).strip().lower(): column for column in df.columns}
    soc_col = columns.get("soc")
    ocv_col = columns.get("ocv")
    if soc_col is None or ocv_col is None:
        raise KeyError(f"Expected 'SOC' and 'OCV' columns in {path_like}::{sheet_name}")
    ocv_df = pd.DataFrame(
        {
            "soc": pd.to_numeric(df[soc_col], errors="coerce") / 100.0,
            "temperature_k": 298.15,
            "ocv_v": pd.to_numeric(df[ocv_col], errors="coerce"),
        }
    )
    return ocv_df.dropna().sort_values("soc").reset_index(drop=True)


def load_ocv_table(path_like: str | Path, sheet_name: str | None = None) -> pd.DataFrame:
    path = Path(path_like)
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        if sheet_name is None:
            raise ValueError("sheet_name is required when loading an Excel OCV table.")
        return load_ocv_loop(path_like, sheet_name=sheet_name)

    df = read_table(path_like)
    required = ["soc", "temperature_k", "ocv_v"]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise KeyError(f"Expected OCV columns {required} in {path_like}, missing {missing}")
    ocv_df = df[required].apply(pd.to_numeric, errors="coerce")
    return ocv_df.dropna().sort_values(["temperature_k", "soc"]).reset_index(drop=True)
