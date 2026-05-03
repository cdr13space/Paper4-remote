from __future__ import annotations

import numpy as np
import pandas as pd


def _arr(value, n: int) -> np.ndarray:
    array = np.asarray(value, dtype=float)
    if array.ndim == 0:
        return np.full(n, float(array), dtype=float)
    if len(array) != n:
        raise ValueError("Array inputs must have the same length.")
    return array.astype(float)


def _positive(value: np.ndarray, floor: float = 1.0e-12) -> np.ndarray:
    return np.where(np.isfinite(value) & (value > floor), value, floor)


def compute_sop_voltage_current_limited(
    soc,
    U1,
    U2,
    Ro_nom,
    Ro_lower=None,
    Ro_upper=None,
    R1=None,
    R2=None,
    C1=None,
    C2=None,
    ocv=None,
    ocv_slope=None,
    horizon_N=None,
    gamma=None,
    V_min=None,
    V_max=None,
    I_dis_max=None,
    I_ch_max=None,
) -> pd.DataFrame:
    """Compute voltage-current-limited SOP with optional Ro interval.

    The voltage-limited branch carries Ro uncertainty through Reff. The final
    charge/discharge magnitudes are clipped by engineering current limits.
    """
    n = len(np.asarray(soc))
    u1 = _arr(U1, n)
    u2 = _arr(U2, n)
    ro_nom = _positive(_arr(Ro_nom, n))
    r1 = _arr(0.0 if R1 is None else R1, n)
    r2 = _arr(0.0 if R2 is None else R2, n)
    c1 = _positive(_arr(1.0 if C1 is None else C1, n))
    c2 = _positive(_arr(1.0 if C2 is None else C2, n))
    ocv_v = _arr(ocv, n)
    slope = _arr(0.0 if ocv_slope is None else ocv_slope, n)
    horizon = 1.0 if horizon_N is None else float(horizon_N)
    gamma_value = 0.0 if gamma is None else float(gamma)
    v_min = float(V_min)
    v_max = float(V_max)
    i_dis_limit = float(I_dis_max)
    i_ch_limit = float(I_ch_max)

    alpha1 = np.exp(-horizon / _positive(r1 * c1))
    alpha2 = np.exp(-horizon / _positive(r2 * c2))
    base_dis = ocv_v - alpha1 * u1 - alpha2 * u2 - v_min
    base_ch = v_max - ocv_v + alpha1 * u1 + alpha2 * u2

    def branch(ro: np.ndarray, suffix: str) -> dict[str, np.ndarray]:
        reff = _positive(ro + r1 * (1.0 - alpha1) + r2 * (1.0 - alpha2) + slope * gamma_value * horizon)
        i_dis_vol = np.maximum(base_dis / reff, 0.0)
        m_ch_vol = np.maximum(base_ch / reff, 0.0)
        i_dis = np.minimum(i_dis_vol, i_dis_limit)
        m_ch = np.minimum(m_ch_vol, i_ch_limit)
        return {
            f"R_eff_{suffix}_ohm": reff,
            f"I_dis_{suffix}_voltage_a": i_dis_vol,
            f"M_ch_{suffix}_voltage_a": m_ch_vol,
            f"I_dis_{suffix}_a": i_dis,
            f"I_ch_{suffix}_a": -m_ch,
            f"M_ch_{suffix}_a": m_ch,
            f"P_dis_{suffix}_w": v_min * i_dis,
            f"P_ch_{suffix}_w": v_max * m_ch,
            f"is_current_limited_discharge_{suffix}": i_dis_vol > i_dis_limit,
            f"is_current_limited_charge_{suffix}": m_ch_vol > i_ch_limit,
        }

    out = branch(ro_nom, "nom")
    if Ro_lower is not None and Ro_upper is not None:
        ro_lower = _positive(_arr(Ro_lower, n))
        ro_upper = _positive(_arr(Ro_upper, n))
        out.update(branch(ro_upper, "cons"))
        out.update(branch(ro_lower, "aggr"))
        out["P_dis_lower_w"] = out["P_dis_cons_w"]
        out["P_dis_upper_w"] = out["P_dis_aggr_w"]
        out["P_ch_lower_w"] = out["P_ch_cons_w"]
        out["P_ch_upper_w"] = out["P_ch_aggr_w"]
    return pd.DataFrame(out)

