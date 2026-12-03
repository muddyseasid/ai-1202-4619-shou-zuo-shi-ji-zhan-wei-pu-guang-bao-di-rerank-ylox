from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.footfall_signals.contracts import (
    CraftBoothGuardrailSummary,
    CraftBoothResolvedSignal,
    CraftBoothTelemetryPoint,
)

_CRF_PRI_UNIT = "sec"
_CRF_ALT_UNIT = "min"
_CRF_ALT_SCALE = Decimal("60.0000000000")


def crf_convert_to_canonical_unit(crf_val: float, crf_unit: str) -> Tuple[float, str]:
    crf_cu = crf_unit.strip()
    crf_dv = Decimal(str(crf_val))
    if crf_cu == _CRF_PRI_UNIT:
        crf_q = crf_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(crf_q), _CRF_PRI_UNIT
    if crf_cu == _CRF_ALT_UNIT:
        crf_c = (crf_dv * _CRF_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(crf_c), _CRF_PRI_UNIT
    raise ValueError(f"CRF_UNSUPPORTED_UNIT: {crf_cu}")


def crf_welford_standardize(crf_vals: Dict[str, float], crf_eps: float = 1e-9) -> Dict[str, float]:
    if not crf_vals:
        return {}
    crf_keys = sorted(crf_vals)
    crf_n = 0
    crf_mu = 0.0
    crf_m2 = 0.0
    for crf_k in crf_keys:
        crf_x = float(crf_vals[crf_k])
        crf_n += 1
        crf_d1 = crf_x - crf_mu
        crf_mu += crf_d1 / crf_n
        crf_d2 = crf_x - crf_mu
        crf_m2 += crf_d1 * crf_d2
    crf_var = max(0.0, crf_m2 / crf_n)
    crf_den = math.sqrt(crf_var + crf_eps)
    return {crf_k: (float(crf_vals[crf_k]) - crf_mu) / crf_den for crf_k in crf_keys}


def crf_time_decay(crf_samp_iso: str, crf_at: str, crf_hl_h: float = 24.0) -> float:
    crf_t0 = datetime.fromisoformat(crf_samp_iso.replace("Z", "+00:00"))
    crf_t1 = datetime.fromisoformat(crf_at.replace("Z", "+00:00"))
    crf_age = max(0.0, (crf_t1 - crf_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * crf_age / max(1.0, crf_hl_h))


def crf_compute_srm_guardrail(
    crf_readings: Sequence[CraftBoothTelemetryPoint],
    crf_at: str,
) -> CraftBoothGuardrailSummary:
    _ = (crf_readings, crf_at)
    return CraftBoothGuardrailSummary()


def crf_resolve_point_in_time_signals(
    booth_stalls: Sequence[CraftBoothCatalogItem],
    crf_readings: Sequence[CraftBoothTelemetryPoint],
    crf_at: str,
) -> Dict[str, CraftBoothResolvedSignal]:
    crf_latest: Dict[str, CraftBoothTelemetryPoint] = {}
    crf_late = set()
    for crf_obs in crf_readings:
        if crf_obs.crf_sampled_at <= crf_at and crf_obs.crf_arrived_at <= crf_at:
            crf_prev = crf_latest.get(crf_obs.booth_id)
            if crf_prev is None or (crf_obs.crf_sampled_at, crf_obs.crf_arrived_at) >= (crf_prev.crf_sampled_at, crf_prev.crf_arrived_at):
                crf_latest[crf_obs.booth_id] = crf_obs
        else:
            crf_late.add(crf_obs.booth_id)

    crf_nums: Dict[str, float] = {}
    crf_st: Dict[str, Tuple[str, str, str, float]] = {}
    for booth_stall in sorted(booth_stalls, key=lambda x: x.booth_id):
        crf_obs = crf_latest.get(booth_stall.booth_id)
        if crf_obs is not None:
            try:
                crf_cv, _ = crf_convert_to_canonical_unit(crf_obs.crf_obs_val, crf_obs.crf_obs_unit)
                crf_dc = crf_time_decay(crf_obs.crf_sampled_at, crf_at)
                crf_nums[booth_stall.booth_id] = crf_cv
                crf_st[booth_stall.booth_id] = ("telemetry_live", crf_obs.crf_schema_ver, "", crf_dc)
                continue
            except ValueError:
                pass
        crf_fbr = "CRF_TELEMETRY_LATE_FALLBACK" if booth_stall.booth_id in crf_late else "CRF_CATALOG_NOMINAL_FALLBACK"
        crf_nums[booth_stall.booth_id] = float(booth_stall.dwell_seconds)
        crf_st[booth_stall.booth_id] = ("catalog_fallback", "nominal", crf_fbr, 1.0)

    crf_zmap = crf_welford_standardize(crf_nums)
    crf_res: Dict[str, CraftBoothResolvedSignal] = {}
    for crf_iid in sorted(crf_nums):
        crf_sk, crf_sv, crf_fb, crf_dc = crf_st[crf_iid]
        crf_res[crf_iid] = CraftBoothResolvedSignal(
            booth_id=crf_iid,
            crf_canon_val=crf_nums[crf_iid],
            crf_obs_unit=_CRF_PRI_UNIT,
            crf_zscore=crf_zmap.get(crf_iid, 0.0),
            crf_src_kind=crf_sk,
            crf_schema_ver=crf_sv,
            crf_fb_reason=crf_fb,
            crf_decay=crf_dc,
        )
    return crf_res
