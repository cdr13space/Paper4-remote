from __future__ import annotations

import numpy as np
import pandas as pd


def recover_ecm_params(theta: np.ndarray, dt_s: float) -> pd.DataFrame:
    theta = np.asarray(theta, dtype=float)
    if theta.ndim != 2 or theta.shape[1] != 6:
        raise ValueError("theta must have shape (n_samples, 6).")

    a1 = theta[:, 0]
    a2 = theta[:, 1]
    b1 = theta[:, 3]  # coefficient of I_k
    b2 = theta[:, 4]  # coefficient of I_{k-1}
    b3 = theta[:, 5]  # coefficient of I_{k-2}

    disc = a1**2 + 4.0 * a2
    valid_disc = disc >= 0.0
    sqrt_disc = np.sqrt(np.clip(disc, 0.0, None))
    alpha1 = (a1 + sqrt_disc) / 2.0
    alpha2 = (a1 - sqrt_disc) / 2.0

    with np.errstate(divide="ignore", invalid="ignore"):
        # For the fitted six-parameter ARX model:
        # V_k = a1*V_{k-1} + a2*V_{k-2} + c + b1*I_k + b2*I_{k-1} + b3*I_{k-2}
        # and the ECM-to-ARX mapping gives b1 = -R0 directly.
        r0 = -b1
        s1 = r0 * a1 - b2
        s2 = b3 - r0 * a2
        denom = alpha2 - alpha1
        beta1 = (s2 - alpha1 * s1) / denom
        beta2 = (alpha2 * s1 - s2) / denom
        r1 = beta1 / (1.0 - alpha1)
        r2 = beta2 / (1.0 - alpha2)
        tau1 = -dt_s / np.log(alpha1)
        tau2 = -dt_s / np.log(alpha2)
        c1 = tau1 / r1
        c2 = tau2 / r2

    valid_alpha = valid_disc & np.isfinite(alpha1) & np.isfinite(alpha2) & (alpha1 > 0.0) & (alpha1 < 1.0) & (alpha2 > 0.0) & (alpha2 < 1.0)
    valid_r0 = np.isfinite(r0)
    valid_rc = valid_alpha & np.isfinite(r1) & np.isfinite(r2) & np.isfinite(c1) & np.isfinite(c2)
    return pd.DataFrame(
        {
            # R0 is directly identifiable from the I_k coefficient and should
            # remain available even when the recovered RC branch is not.
            "r0_ohm": np.where(valid_r0, r0, np.nan),
            "r1_ohm": np.where(valid_rc, r1, np.nan),
            "r2_ohm": np.where(valid_rc, r2, np.nan),
            "tau1_s": np.where(valid_rc, tau1, np.nan),
            "tau2_s": np.where(valid_rc, tau2, np.nan),
            "c1_f": np.where(valid_rc, c1, np.nan),
            "c2_f": np.where(valid_rc, c2, np.nan),
            "alpha1": np.where(valid_alpha, alpha1, np.nan),
            "alpha2": np.where(valid_alpha, alpha2, np.nan),
        }
    )
