from __future__ import annotations

import pandas as pd


def build_parameter_surface(
    params_df: pd.DataFrame,
    soc_digits: int = 2,
    temperature_digits: int = 1,
) -> pd.DataFrame:
    required = {"soc", "direction", "temperature_k", "r0_ohm", "r1_ohm", "r2_ohm", "c1_f", "c2_f"}
    missing = required.difference(params_df.columns)
    if missing:
        raise KeyError(f"Missing columns for parameter surface: {sorted(missing)}")

    surface = params_df.copy()
    surface["soc_bin"] = surface["soc"].round(soc_digits)
    surface["temperature_bin"] = surface["temperature_k"].round(temperature_digits)

    return (
        surface.groupby(["soc_bin", "temperature_bin", "direction"], as_index=False)
        .agg(
            r0_ohm=("r0_ohm", "mean"),
            r1_ohm=("r1_ohm", "mean"),
            r2_ohm=("r2_ohm", "mean"),
            c1_f=("c1_f", "mean"),
            c2_f=("c2_f", "mean"),
            count=("r0_ohm", "size"),
        )
        .rename(columns={"soc_bin": "soc", "temperature_bin": "temperature_k"})
        .sort_values(["direction", "temperature_k", "soc"])
        .reset_index(drop=True)
    )
