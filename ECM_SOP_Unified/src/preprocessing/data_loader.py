from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

from src.utils.io_utils import read_table, resolve_path


CANONICAL_COLUMNS = {
    "time [s]": "time_s",
    "current [a]": "current_a",
    "terminal voltage [v]": "voltage_v",
    "terminal_voltage_v": "voltage_v",
    "x-averaged cell temperature [k]": "temperature_k",
    "soc": "soc",
    "negative electrode volume-averaged concentration [mol.m-3]": "negative_electrode_avg_concentration_mol_m3",
    "positive electrode volume-averaged concentration [mol.m-3]": "positive_electrode_avg_concentration_mol_m3",
    "maximum negative particle surface concentration [mol.m-3]": "negative_particle_surface_concentration_max_mol_m3",
    "maximum negative particle surface concentration": "negative_particle_surface_concentration_max_mol_m3",
}


def _clean_name(name: str) -> str:
    return name.replace("\ufeff", "").strip()


def standardize_columns(df: pd.DataFrame) -> pd.DataFrame:
    rename_map: dict[str, str] = {}
    for column in df.columns:
        cleaned = _clean_name(str(column))
        lowered = cleaned.lower()
        if lowered in CANONICAL_COLUMNS:
            rename_map[column] = CANONICAL_COLUMNS[lowered]
    standardized = df.rename(columns=rename_map)
    return standardized.loc[:, ~standardized.columns.duplicated(keep="last")]


def load_dataframe(path_like: str | Path, **kwargs: object) -> pd.DataFrame:
    df = read_table(path_like, **kwargs)
    df.columns = [_clean_name(str(column)) for column in df.columns]
    return standardize_columns(df)


def load_dynamic_profile(path_like: str | Path) -> pd.DataFrame:
    path = resolve_path(path_like)

    try:
        df = load_dataframe(path)
        if {"time_s", "current_a"}.issubset(df.columns):
            return df[["time_s", "current_a"]].dropna().reset_index(drop=True)
    except Exception:
        pass

    rows: list[dict[str, float]] = []
    with path.open("r", encoding="utf-8-sig", errors="ignore") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [piece.strip() for piece in line.split(",")]
            if len(parts) < 2:
                continue
            try:
                rows.append({"time_s": float(parts[0]), "current_a": float(parts[1])})
            except ValueError:
                continue

    if not rows:
        raise ValueError(f"Unable to parse dynamic profile: {path}")
    return pd.DataFrame(rows)


def _find_channel_column(df: pd.DataFrame, base_name: str, channel: int) -> str:
    candidates = [f"{base_name}{channel}", f"{base_name} {channel}", f"{base_name}_{channel}"]
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    raise KeyError(f"Column not found for {base_name}{channel}")


def _to_numeric(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace("\ufeff", "", regex=False).str.strip()
    cleaned = cleaned.replace({"nan": pd.NA, "None": pd.NA, "": pd.NA})
    return pd.to_numeric(cleaned, errors="coerce")


def _soc_needs_reconstruction(series: pd.Series) -> bool:
    numeric = _to_numeric(series).dropna()
    if numeric.empty:
        return True
    return bool((numeric.max() - numeric.min()) < 1e-6)


def _reconstruct_soc_from_negative_concentration(
    df: pd.DataFrame,
    default_initial_soc: float,
) -> pd.Series | None:
    column = "negative_electrode_avg_concentration_mol_m3"
    if column not in df.columns:
        return None

    concentration = _to_numeric(df[column])
    valid = concentration.dropna()
    if valid.empty:
        return None

    initial_concentration = float(valid.iloc[0])
    empty_concentration = float(valid.min())
    denominator = initial_concentration - empty_concentration
    if abs(denominator) < 1e-12:
        return None

    reconstructed = default_initial_soc * (concentration - empty_concentration) / denominator
    return reconstructed.clip(lower=0.0, upper=1.0)


def _standardize_reference_soc(
    df: pd.DataFrame,
    default_initial_soc: float,
) -> pd.DataFrame:
    working = df.copy()
    if "soc" in working.columns and not _soc_needs_reconstruction(working["soc"]):
        working["soc"] = _to_numeric(working["soc"])
        return working

    reconstructed = _reconstruct_soc_from_negative_concentration(working, default_initial_soc)
    if reconstructed is not None:
        working["soc"] = reconstructed
    return working


def _has_dcr_channel_columns(df: pd.DataFrame, channel: int) -> bool:
    for base_name in ("电流", "电压"):
        try:
            _find_channel_column(df, base_name, channel)
        except KeyError:
            return False
    return True


def load_dcr_channel(path_like: str | Path, channel: int = 1) -> pd.DataFrame:
    df = load_dataframe(path_like)
    if not _has_dcr_channel_columns(df, channel):
        generic_df = load_voltage_timeseries(path_like).copy()
        generic_df.insert(0, "sample_index", range(len(generic_df)))
        if "soc" not in generic_df.columns:
            generic_df["soc"] = pd.NA
        return generic_df[["sample_index", "current_a", "voltage_v", "soc"]]

    current_col = _find_channel_column(df, "电流", channel)
    voltage_col = _find_channel_column(df, "电压", channel)
    soc_col = _find_channel_column(df, "SOC", channel)
    channel_df = pd.DataFrame(
        {
            "sample_index": range(len(df)),
            "current_a": _to_numeric(df[current_col]),
            "voltage_v": _to_numeric(df[voltage_col]),
            "soc": _to_numeric(df[soc_col]),
        }
    )
    return channel_df.dropna(subset=["current_a", "voltage_v"]).reset_index(drop=True)


def load_dcr_channels(path_like: str | Path, channels: Iterable[int] = (1, 2, 3, 4)) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for channel in channels:
        channel_df = load_dcr_channel(path_like, channel)
        channel_df["channel"] = channel
        frames.append(channel_df)
    return pd.concat(frames, ignore_index=True)


def load_voltage_timeseries(
    path_like: str | Path,
    default_initial_soc: float = 0.97,
    default_temperature_k: float = 298.15,
) -> pd.DataFrame:
    df = load_dataframe(path_like)
    required = {"time_s", "current_a", "voltage_v"}
    if not required.issubset(df.columns):
        raise KeyError(f"Expected columns {sorted(required)} in {path_like}")

    working = df.copy()
    if "temperature_k" not in working.columns:
        working["temperature_k"] = float(default_temperature_k)

    numeric_columns = [
        column
        for column in [
            "time_s",
            "current_a",
            "voltage_v",
            "temperature_k",
            "soc",
            "negative_electrode_avg_concentration_mol_m3",
            "positive_electrode_avg_concentration_mol_m3",
            "negative_particle_surface_concentration_max_mol_m3",
        ]
        if column in working.columns
    ]
    for column in numeric_columns:
        working[column] = _to_numeric(working[column])

    working = _standardize_reference_soc(working, default_initial_soc=default_initial_soc)
    keep = [
        column
        for column in [
            "time_s",
            "current_a",
            "voltage_v",
            "temperature_k",
            "soc",
            "negative_electrode_avg_concentration_mol_m3",
            "positive_electrode_avg_concentration_mol_m3",
            "negative_particle_surface_concentration_max_mol_m3",
        ]
        if column in working.columns
    ]
    return working[keep].dropna(subset=["time_s", "current_a", "voltage_v"]).reset_index(drop=True)


def load_identification_series(
    path_like: str | Path,
    channel: int = 1,
    default_initial_soc: float = 0.97,
    default_temperature_k: float = 298.15,
) -> pd.DataFrame:
    df = load_dataframe(path_like)
    if _has_dcr_channel_columns(df, channel):
        channel_df = load_dcr_channel(path_like, channel=channel)
        channel_df["temperature_k"] = float(default_temperature_k)
        return channel_df

    timeseries_df = load_voltage_timeseries(
        path_like,
        default_initial_soc=default_initial_soc,
        default_temperature_k=default_temperature_k,
    ).copy()
    timeseries_df.insert(0, "sample_index", range(len(timeseries_df)))
    if "soc" not in timeseries_df.columns:
        timeseries_df["soc"] = float(default_initial_soc)
    if "temperature_k" not in timeseries_df.columns:
        timeseries_df["temperature_k"] = float(default_temperature_k)
    return timeseries_df
