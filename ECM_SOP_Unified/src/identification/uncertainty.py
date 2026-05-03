from __future__ import annotations

import numpy as np
import pandas as pd


def estimate_r0_uncertainty(
    theta: np.ndarray,
    covariance: np.ndarray,
    innovation: np.ndarray,
    forgetting_factor: float = 0.999,
    z_score: float = 1.96,
) -> pd.DataFrame:
    theta = np.asarray(theta, dtype=float)
    covariance = np.asarray(covariance, dtype=float)
    innovation = np.asarray(innovation, dtype=float)

    sigma2 = np.full(len(theta), np.nan, dtype=float)
    variance = np.full(len(theta), np.nan, dtype=float)
    std = np.full(len(theta), np.nan, dtype=float)
    lower = np.full(len(theta), np.nan, dtype=float)
    upper = np.full(len(theta), np.nan, dtype=float)

    ew_variance = 0.0
    for idx in range(len(theta)):
        error = innovation[idx]
        if np.isfinite(error):
            ew_variance = forgetting_factor * ew_variance + (1.0 - forgetting_factor) * error**2
        sigma2[idx] = ew_variance

        b1 = theta[idx, 3]
        if not np.isfinite(b1):
            continue

        # In the fitted ARX model, r0 = -b1 directly, so the local Jacobian is
        # dr0 / dtheta = [0, 0, 0, -1, 0, 0].
        gradient = np.array([0.0, 0.0, 0.0, -1.0, 0.0, 0.0])
        variance[idx] = max(float(sigma2[idx] * gradient @ covariance[idx] @ gradient.T), 0.0)
        std[idx] = np.sqrt(variance[idx])
        r0 = -b1
        lower[idx] = r0 - z_score * std[idx]
        upper[idx] = r0 + z_score * std[idx]

    return pd.DataFrame(
        {
            "innovation_variance": sigma2,
            "r0_std_ohm": std,
            "r0_ci_low_ohm": lower,
            "r0_ci_high_ohm": upper,
        }
    )
