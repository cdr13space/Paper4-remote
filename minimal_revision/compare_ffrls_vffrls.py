from __future__ import annotations

import argparse
from pathlib import Path
import zlib

import numpy as np
import pandas as pd
import yaml

from .baseline_plain_ffrls import run_plain_ffrls, run_plain_vffrls
from .noise_injection import inject_noise
from .profiles import load_udds_profile, make_low_excitation_profile


ROOT = Path(__file__).resolve().parents[1]


def load_config(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _metrics(result: pd.DataFrame, config: dict) -> dict[str, object]:
    cfg = config.get("evaluation", {})
    soc_min = float(cfg.get("soc_min", 0.05))
    soc_max = float(cfg.get("soc_max", 0.95))
    mask = result["soc"].between(soc_min, soc_max, inclusive="both") & result["valid_mask"].fillna(False).astype(bool)
    if not mask.any():
        mask = result["valid_mask"].fillna(False).astype(bool)

    err_mohm = 1000.0 * (
        pd.to_numeric(result.loc[mask, "estimated_Ro_ohm"], errors="coerce")
        - pd.to_numeric(result.loc[mask, "true_Ro_ohm"], errors="coerce")
    )
    est_mohm = 1000.0 * pd.to_numeric(result.loc[mask, "estimated_Ro_ohm"], errors="coerce")
    true_mohm = 1000.0 * pd.to_numeric(result.loc[mask, "true_Ro_ohm"], errors="coerce")
    unstable_pct = 100.0 * float((~np.isfinite(est_mohm) | (est_mohm <= 0.0) | (est_mohm > 20.0)).mean())
    out = {
        "Profile": str(result["profile_name"].iloc[0]),
        "Case": str(result["noise_label"].iloc[0]),
        "Method": str(result["method"].iloc[0]),
        "MAE_mOhm": float(np.nanmean(np.abs(err_mohm))),
        "RMSE_mOhm": float(np.sqrt(np.nanmean(err_mohm**2))),
        "Bias_mOhm": float(np.nanmean(err_mohm)),
        "P95_abs_err_mOhm": float(np.nanpercentile(np.abs(err_mohm), 95.0)),
        "Unstable_pct": unstable_pct,
        "Est_median_mOhm": float(np.nanmedian(est_mohm)),
        "True_median_mOhm": float(np.nanmedian(true_mohm)),
        "eval_count": int(mask.sum()),
    }
    if "lambda_k" in result.columns:
        lam = pd.to_numeric(result.loc[mask, "lambda_k"], errors="coerce")
        out.update(
            {
                "lambda_median": float(np.nanmedian(lam)),
                "lambda_p05": float(np.nanpercentile(lam, 5.0)),
                "lambda_p95": float(np.nanpercentile(lam, 95.0)),
            }
        )
    else:
        out.update({"lambda_median": np.nan, "lambda_p05": np.nan, "lambda_p95": np.nan})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare plain FF-RLS and VFF-RLS baselines.")
    parser.add_argument("--config", default="configs/minimal_revision.yaml")
    parser.add_argument("--out-dir", default="results/minimal_revision")
    args = parser.parse_args()

    config = load_config(ROOT / args.config)
    udds = load_udds_profile(ROOT / config["data"]["udds_profile"])
    low = make_low_excitation_profile(udds, config)
    profiles = {"UDDS": udds, "Low-excitation": low}
    cases = ["clean", "u_high", "i_high", "dual_noise"]

    rows: list[dict[str, object]] = []
    for profile_name, profile in profiles.items():
        for case in cases:
            seed = 31 + zlib.crc32(f"{profile_name}:{case}".encode("utf-8")) % 10000
            noisy = inject_noise(profile, case, config, seed=seed)
            rows.append(_metrics(run_plain_ffrls(noisy, config), config))
            rows.append(_metrics(run_plain_vffrls(noisy, config), config))

    df = pd.DataFrame(rows)
    order = {"Plain FF-RLS": 0, "Plain VFF-RLS": 1}
    df["method_order"] = df["Method"].map(order).fillna(99)
    df = df.sort_values(["Profile", "Case", "method_order"]).drop(columns="method_order")

    summary_rows = []
    for (profile, method), group in df.groupby(["Profile", "Method"], sort=False):
        summary_rows.append(
            {
                "Profile": profile,
                "Method": method,
                "Mean_MAE_mOhm": float(group["MAE_mOhm"].mean()),
                "Mean_RMSE_mOhm": float(group["RMSE_mOhm"].mean()),
                "Worst_MAE_mOhm": float(group["MAE_mOhm"].max()),
                "Mean_P95_abs_err_mOhm": float(group["P95_abs_err_mOhm"].mean()),
                "Mean_unstable_pct": float(group["Unstable_pct"].mean()),
                "Mean_lambda_median": float(group["lambda_median"].mean()) if group["lambda_median"].notna().any() else np.nan,
            }
        )
    summary = pd.DataFrame(summary_rows)

    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    detail_path = out_dir / "ffrls_vs_vffrls_detail.csv"
    summary_path = out_dir / "ffrls_vs_vffrls_summary.csv"
    df.to_csv(detail_path, index=False)
    summary.to_csv(summary_path, index=False)

    print("Detailed comparison:")
    print(df[["Profile", "Case", "Method", "MAE_mOhm", "RMSE_mOhm", "Bias_mOhm", "P95_abs_err_mOhm", "lambda_median"]].to_string(index=False))
    print("\nProfile summary:")
    print(summary.to_string(index=False))
    print(f"\nWrote {detail_path}")
    print(f"Wrote {summary_path}")


if __name__ == "__main__":
    main()
