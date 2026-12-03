from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothRankedEntry:
    booth_id: str
    booth_title: str
    craft_genre: str
    crf_score: float
    crf_prob: float
    crf_sig_val: float
    crf_sig_src: str
    crf_fb_reason: str
    crf_dec_reason: str
    crf_ood: bool = False
    crf_exp_arm: str = ""
    crf_quote: str = ""
    crf_qstart: int = -1
    crf_qend: int = -1
    crf_members: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_crf_entry(self) -> Dict[str, Any]:
        crf_out: Dict[str, Any] = {
            "booth_id": self.booth_id,
            "title": self.booth_title,
            "craft_genre": self.craft_genre,
            "final_score": round(self.crf_score, 6),
            "calibrated_prob": round(self.crf_prob, 6),
            "signal": {
                "value": round(self.crf_sig_val, 6),
                "unit": "sec",
                "source": self.crf_sig_src,
                "fallback_reason": self.crf_fb_reason,
            },
            "decision_reason": self.crf_dec_reason,
            "ood_rejected": self.crf_ood,
        }
        if self.crf_exp_arm:
            crf_out["assigned_arm"] = self.crf_exp_arm
        if self.crf_quote:
            crf_out["citation"] = {
                "quote": self.crf_quote,
                "start": self.crf_qstart,
                "end": self.crf_qend,
            }
        if self.crf_members:
            crf_out["cluster_members"] = list(self.crf_members)
        return crf_out


@dataclass(frozen=True)
class CraftBoothRankingPlan:
    crf_outcome_code: str
    crf_entries: Tuple[CraftBoothRankedEntry, ...] = field(default_factory=tuple)
    crf_quotas: Dict[str, int] = field(default_factory=dict)
    crf_exp_arm: str = ""
    crf_tripped: bool = False
    crf_trip_msg: str = ""
    crf_answer: str = ""
    crf_guarantee: Dict[str, Any] = field(default_factory=dict)

    def serialize_crf_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.crf_outcome_code,
            "booth_lineup": [e.serialize_crf_entry() for e in self.crf_entries],
            "quota_allocation": dict(self.crf_quotas),
            "coldstart_guarantee": dict(self.crf_guarantee),
            "experiment_arm": self.crf_exp_arm,
            "breaker_tripped": self.crf_tripped,
            "breaker_reason": self.crf_trip_msg,
            "grounded_answer": self.crf_answer,
        }
