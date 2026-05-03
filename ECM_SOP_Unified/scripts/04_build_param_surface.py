from __future__ import annotations

from pathlib import Path

import pandas as pd

from _common import ensure_output_dirs, load_config
from src.identification.param_surface import build_parameter_surface
from src.utils.io_utils import resolve_path, write_table


def main() -> None:
    config = load_config()
    ensure_output_dirs(config)

    online_path = resolve_path(Path(config["paths"]["params_dir"]) / "online_identification.csv")
    df = pd.read_csv(online_path)
    valid = df.dropna(subset=["soc", "r0_ohm", "r1_ohm", "r2_ohm", "c1_f", "c2_f"]).copy()
    valid = valid[(valid[["r0_ohm", "r1_ohm", "r2_ohm", "c1_f", "c2_f"]] > 0).all(axis=1)]
    surface = build_parameter_surface(valid)
    write_table(surface, Path(config["paths"]["params_dir"]) / "param_surface.csv")
    print(f"Saved parameter surface with {len(surface)} rows.")


if __name__ == "__main__":
    main()
