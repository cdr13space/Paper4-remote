from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from Simulation.plot_utils import plot_voltage_current_curves


NOISE_ROOT = Path(__file__).resolve().parent
DATASET_DIR = NOISE_ROOT / "datasets"
FIGURE_DIR = NOISE_ROOT / "figures"
TABLE_DIR = NOISE_ROOT / "tables"


def _build_title(csv_path: Path) -> str:
    stem = csv_path.stem.replace("_noise_dataset", "")
    return stem.replace("_", " | ")


def main() -> None:
    if not DATASET_DIR.exists():
        raise FileNotFoundError(f"Dataset directory not found: {DATASET_DIR}")

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    TABLE_DIR.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, str]] = []
    dataset_paths = sorted(DATASET_DIR.glob("*_noise_dataset.csv"))
    for csv_path in dataset_paths:
        figure_path = FIGURE_DIR / f"{csv_path.stem}.png"
        fig = plot_voltage_current_curves(
            csv_path=csv_path,
            output_path=figure_path,
            title=_build_title(csv_path),
            current_col="I_meas_a",
            voltage_col="U_meas_v",
        )
        plt.close(fig)
        manifest_rows.append(
            {
                "dataset_file": str(csv_path.relative_to(REPO_ROOT)),
                "figure_file": str(figure_path.relative_to(REPO_ROOT)),
                "title": _build_title(csv_path),
            }
        )
        print(f"[done] {csv_path.name} -> {figure_path.relative_to(REPO_ROOT)}")

    manifest_df = pd.DataFrame(manifest_rows)
    manifest_path = TABLE_DIR / "noise_figure_manifest.csv"
    manifest_df.to_csv(manifest_path, index=False)
    print(f"Saved figure manifest to: {manifest_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
