from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothRecallHit:
    booth_id: str
    crf_bm25: float
    crf_sec_raw: float
    crf_rrf: float
    crf_ips: float
    crf_matched: Tuple[str, ...]
    crf_ch_note: str
    crf_tier: int = 0

    def serialize_crf_hit(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "bm25_raw": round(self.crf_bm25, 6),
            "secondary_raw": round(self.crf_sec_raw, 6),
            "rrf_score": round(self.crf_rrf, 6),
            "ips_weight": round(self.crf_ips, 6),
            "matched_terms": list(self.crf_matched),
            "channel_note": self.crf_ch_note,
            "relaxation_tier": self.crf_tier,
        }


@dataclass(frozen=True)
class CraftBoothRecallResult:
    crf_status: str
    crf_tier_used: int
    crf_trace: Tuple[str, ...] = field(default_factory=tuple)
    crf_hits: Tuple[CraftBoothRecallHit, ...] = field(default_factory=tuple)

    def serialize_crf_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.crf_status,
            "relaxation_tier": self.crf_tier_used,
            "relaxation_trace": list(self.crf_trace),
            "hits": [h.serialize_crf_hit() for h in self.crf_hits],
        }
