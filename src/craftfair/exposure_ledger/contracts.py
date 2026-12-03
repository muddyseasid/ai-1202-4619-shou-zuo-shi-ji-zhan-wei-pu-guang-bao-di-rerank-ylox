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
    crf_settled_ids: Tuple[str, ...] = field(default_factory=tuple)
    crf_settlement_duplicate: bool = False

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
            "exposure_settlement": {
                "catalog_generation": self.crf_editions.crf_cat_g,
                "settled_booth_ids": list(self.crf_settled_ids),
                "settled_count": len(self.crf_settled_ids),
                "duplicate_receipt": self.crf_settlement_duplicate,
            },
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


@dataclass(frozen=True)
class CraftBoothGuaranteeEntry:
    """单条新锐摊位冷启动保底登记（按目录世代隔离，发布即入池、回滚/再发即换池）。"""

    booth_id: str
    crf_cat_gen: int
    crf_floor: int
    crf_settled: int
    crf_registered_at: str

    @property
    def crf_deficit(self) -> int:
        """距曝光下限尚欠的入选次数；已达下限返回 0。"""
        return max(0, self.crf_floor - self.crf_settled)

    @property
    def crf_fulfilled(self) -> bool:
        return self.crf_settled >= self.crf_floor

    def serialize_crf_guarantee(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "catalog_generation": self.crf_cat_gen,
            "floor_exposures": self.crf_floor,
            "settled_exposures": self.crf_settled,
            "deficit": self.crf_deficit,
            "fulfilled": self.crf_fulfilled,
            "registered_at": self.crf_registered_at,
        }


@dataclass(frozen=True)
class CraftBoothSettlementResult:
    """一次回执签发后的实际入选对账结果（同回执幂等，重复签发不重复累计）。"""

    crf_receipt_id: str
    crf_cat_gen: int
    crf_settled_ids: Tuple[str, ...] = field(default_factory=tuple)
    crf_duplicate: bool = False

    def serialize_crf_settlement(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.crf_receipt_id,
            "catalog_generation": self.crf_cat_gen,
            "settled_booth_ids": list(self.crf_settled_ids),
            "settled_count": len(self.crf_settled_ids),
            "duplicate_receipt": self.crf_duplicate,
        }
