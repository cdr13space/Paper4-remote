from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt

from plot_utils import plot_voltage_current_curves


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plot voltage and current curves for a simulation dataset.")
    parser.add_argument("csv_path")
    parser.add_argument("--output", default=None)
    parser.add_argument("--title", default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    csv_path = Path(args.csv_path)
    output = None if args.output is None else Path(args.output)
    fig = plot_voltage_current_curves(csv_path=csv_path, output_path=output, title=args.title)
    if output is None:
        plt.show()
    plt.close(fig)


if __name__ == "__main__":
    main()
