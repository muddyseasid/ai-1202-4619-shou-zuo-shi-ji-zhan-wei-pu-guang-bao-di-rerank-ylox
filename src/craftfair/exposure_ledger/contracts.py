from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothEditionVector:
    crf_lex_g: int
    crf_cat_g: int
    crf_res_g: int
    crf_tel_g: int

    def serialize_crf_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.crf_lex_g,
            "catalog": self.crf_cat_g,
            "restriction": self.crf_res_g,
            "telemetry": self.crf_tel_g,
        }


@dataclass(frozen=True)
class ExposureReceipt:
    crf_receipt_id: str
    crf_issued_at: str
    crf_query_text: str
    crf_outcome_code: str
    crf_editions: CraftBoothEditionVector
    crf_edition_digest: str
    crf_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    crf_feedback_cnt: int = 0

    def serialize_crf_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.crf_receipt_id,
            "issued_at": self.crf_issued_at,
            "query_text": self.crf_query_text,
            "outcome_code": self.crf_outcome_code,
            "editions": self.crf_editions.serialize_crf_editions(),
            "edition_digest": self.crf_edition_digest,
            "item_ids": list(self.crf_item_ids),
            "feedback_count": self.crf_feedback_cnt,
        }


@dataclass(frozen=True)
class CraftBoothReceiptCheck:
    crf_receipt_id: str
    crf_valid: bool
    crf_block_reason: str
    crf_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    crf_bound_ed: Dict[str, int] = field(default_factory=dict)
    crf_live_ed: Dict[str, int] = field(default_factory=dict)

    def serialize_crf_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.crf_receipt_id,
            "valid": self.crf_valid,
            "reason_code": self.crf_block_reason,
            "mismatched_slots": list(self.crf_mismatched),
            "bound_editions": dict(self.crf_bound_ed),
            "live_editions": dict(self.crf_live_ed),
        }
