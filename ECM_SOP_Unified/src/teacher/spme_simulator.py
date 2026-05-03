from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TeacherSimulationSeed:
    soc: float
    direction: str
    source_file: str


def pybamm_available() -> bool:
    try:
        import pybamm  # noqa: F401
    except Exception:
        return False
    return True


def extract_dcr_soc_grid(dcr_directory: str | Path) -> list[TeacherSimulationSeed]:
    directory = Path(dcr_directory)
    seeds: list[TeacherSimulationSeed] = []
    pattern = re.compile(r"_(charge|discharge)_(\d+)\.csv$", re.IGNORECASE)
    for path in sorted(directory.rglob("*.csv")):
        match = pattern.search(path.name)
        if match is None:
            continue
        direction = match.group(1).lower()
        soc = float(match.group(2)) / 100.0
        seeds.append(TeacherSimulationSeed(soc=soc, direction=direction, source_file=str(path)))
    unique = {(seed.soc, seed.direction): seed for seed in seeds}
    return list(unique.values())


def require_pybamm() -> None:
    if pybamm_available():
        return
    raise RuntimeError(
        "PyBaMM is not installed in the current environment. "
        "The teacher pipeline will automatically fall back to cached SOP_predict_data profiles."
    )
