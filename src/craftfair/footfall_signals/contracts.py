from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class CraftBoothTelemetryPoint:
    booth_id: str
    crf_obs_val: float
    crf_obs_unit: str
    crf_schema_ver: str
    crf_sampled_at: str
    crf_arrived_at: str
    crf_exp_arm: str = ""
    crf_arm_impr: int = 0
    crf_arm_fail: int = 0

    def serialize_crf_point(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "raw_value": self.crf_obs_val,
            "unit": self.crf_obs_unit,
            "schema_ver": self.crf_schema_ver,
            "sampled_at": self.crf_sampled_at,
            "ingested_at": self.crf_arrived_at,
            "arm": self.crf_exp_arm,
            "exposures": self.crf_arm_impr,
            "failures": self.crf_arm_fail,
        }


@dataclass(frozen=True)
class CraftBoothResolvedSignal:
    booth_id: str
    crf_canon_val: float
    crf_obs_unit: str
    crf_zscore: float
    crf_src_kind: str
    crf_schema_ver: str
    crf_fb_reason: str = ""
    crf_decay: float = 1.0

    def serialize_crf_signal(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "canonical_value": round(self.crf_canon_val, 6),
            "unit": self.crf_obs_unit,
            "z_score": round(self.crf_zscore, 6),
            "source_kind": self.crf_src_kind,
            "schema_ver": self.crf_schema_ver,
            "fallback_reason": self.crf_fb_reason,
            "decay_factor": round(self.crf_decay, 6),
        }


@dataclass(frozen=True)
class CraftBoothGuardrailSummary:
    crf_ctrl_n: int = 0
    crf_trt_n: int = 0
    crf_trt_fail: int = 0
    crf_chi2: float = 0.0
    crf_fail_rate: float = 0.0
    crf_breached: bool = False
    crf_breach_msg: str = ""

    def serialize_crf_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.crf_ctrl_n,
            "treatment_exposures": self.crf_trt_n,
            "treatment_failures": self.crf_trt_fail,
            "srm_chi2": round(self.crf_chi2, 6),
            "failure_rate": round(self.crf_fail_rate, 6),
            "breached": self.crf_breached,
            "breach_reason": self.crf_breach_msg,
        }


@dataclass(frozen=True)
class CraftBoothSignalBundle:
    crf_tel_gen: int
    crf_active_schema: str
    crf_signals: Dict[str, CraftBoothResolvedSignal] = field(default_factory=dict)
    crf_guardrail: CraftBoothGuardrailSummary = field(default_factory=CraftBoothGuardrailSummary)

    def serialize_crf_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.crf_tel_gen,
            "active_schema": self.crf_active_schema,
            "signals": {k: v.serialize_crf_signal() for k, v in sorted(self.crf_signals.items())},
            "guardrail": self.crf_guardrail.serialize_crf_guardrail(),
        }
