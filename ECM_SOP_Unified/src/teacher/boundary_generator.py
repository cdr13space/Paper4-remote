from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.io_utils import resolve_path


def _direction_from_name(name: str) -> str:
    lowered = name.lower()
    if lowered.startswith("charge_"):
        return "charge"
    if lowered.startswith("discharge_"):
        return "discharge"
    raise ValueError(f"Unable to infer teacher direction from filename: {name}")


def _cycle_from_name(name: str) -> str:
    lowered = name.lower()
    for token in ("udds", "hwft", "hwet", "us06"):
        if token in lowered:
            return token.upper().replace("HWET", "HWFET").replace("HWFT", "HWFET")
    return "UNKNOWN"


def _load_teacher_cache_frames(directory: str | Path, include_gpr_profiles: bool = False) -> list[pd.DataFrame]:
    cache_dir = resolve_path(directory)
    paths = sorted(cache_dir.glob("*.csv"))
    frames: list[pd.DataFrame] = []
    for path in paths:
        if not include_gpr_profiles and "gpr" in path.stem.lower():
            continue
        df = pd.read_csv(path)
        if "Current [A]" not in df.columns or "X-averaged cell temperature [K]" not in df.columns:
            continue
        frame = pd.DataFrame(
            {
                "current_limit_a": pd.to_numeric(df["Current [A]"], errors="coerce").abs(),
                "temperature_k": pd.to_numeric(df["X-averaged cell temperature [K]"], errors="coerce"),
                "negative_concentration_mol_m3": pd.to_numeric(
                    df.get("Negative electrode volume-averaged concentration [mol.m-3]"),
                    errors="coerce",
                ),
            }
        )
        if "SOC" in df.columns:
            frame["soc"] = pd.to_numeric(df["SOC"], errors="coerce")
        frame["direction"] = _direction_from_name(path.stem)
        frame["cycle"] = _cycle_from_name(path.stem)
        frame["source_file"] = path.name
        frames.append(frame.dropna(subset=["current_limit_a", "temperature_k"]))
    return frames


def _attach_soc_from_concentration(frames: list[pd.DataFrame]) -> list[pd.DataFrame]:
    if not frames:
        return frames

    concentration_series = [
        frame["negative_concentration_mol_m3"]
        for frame in frames
        if "soc" not in frame.columns and "negative_concentration_mol_m3" in frame.columns
    ]
    if not concentration_series:
        return frames

    combined = pd.concat(concentration_series, ignore_index=True).dropna()
    if combined.empty:
        return frames

    concentration_min = float(combined.min())
    concentration_max = float(combined.max())
    denominator = concentration_max - concentration_min
    if denominator <= 0.0:
        return frames

    updated_frames: list[pd.DataFrame] = []
    for frame in frames:
        updated = frame.copy()
        if "soc" not in updated.columns:
            updated["soc"] = np.clip(
                (updated["negative_concentration_mol_m3"] - concentration_min) / denominator,
                0.0,
                1.0,
            )
        updated_frames.append(updated)
    return updated_frames


def load_teacher_current_samples(
    directory: str | Path,
    include_gpr_profiles: bool = False,
) -> pd.DataFrame:
    frames = _load_teacher_cache_frames(directory=directory, include_gpr_profiles=include_gpr_profiles)
    frames = _attach_soc_from_concentration(frames)
    if not frames:
        return pd.DataFrame(columns=["soc", "temperature_k", "direction", "current_limit_a", "cycle", "source_file"])

    combined = pd.concat(frames, ignore_index=True)
    combined = combined.replace([np.inf, -np.inf], np.nan)
    combined = combined.dropna(subset=["soc", "temperature_k", "direction", "current_limit_a"])
    combined["soc"] = combined["soc"].clip(0.0, 1.0)
    return combined.reset_index(drop=True)


def build_teacher_current_boundary(
    samples_df: pd.DataFrame,
    soc_digits: int,
    temperature_digits: int,
) -> pd.DataFrame:
    if samples_df.empty:
        return pd.DataFrame(
            columns=[
                "soc",
                "temperature_k",
                "direction",
                "max_current_a",
                "current_mean_a",
                "current_std_a",
                "current_min_a",
                "current_max_a",
                "count",
                "source_files",
            ]
        )

    working = samples_df.copy()
    working["soc_bin"] = working["soc"].round(soc_digits)
    working["temperature_bin"] = working["temperature_k"].round(temperature_digits)

    boundary = (
        working.groupby(["soc_bin", "temperature_bin", "direction"], as_index=False)
        .agg(
            max_current_a=("current_limit_a", "min"),
            current_mean_a=("current_limit_a", "mean"),
            current_std_a=("current_limit_a", "std"),
            current_min_a=("current_limit_a", "min"),
            current_max_a=("current_limit_a", "max"),
            count=("current_limit_a", "size"),
            source_files=("source_file", "nunique"),
        )
        .rename(columns={"soc_bin": "soc", "temperature_bin": "temperature_k"})
        .sort_values(["direction", "temperature_k", "soc"])
        .reset_index(drop=True)
    )
    boundary["current_std_a"] = boundary["current_std_a"].fillna(0.0)
    return boundary
