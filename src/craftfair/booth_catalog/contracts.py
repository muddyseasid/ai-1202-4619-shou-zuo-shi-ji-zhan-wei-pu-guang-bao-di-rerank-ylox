from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothCatalogItem:
    booth_id: str
    booth_title: str
    craft_genre: str
    booth_code: str
    crf_tags: Tuple[str, ...]
    dwell_seconds: float
    crf_base_score: float
    booth_exp_pos: int
    booth_is_new: bool
    crf_win_start: str
    crf_win_end: str
    crf_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_crf_item(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "title": self.booth_title,
            "craft_genre": self.craft_genre,
            "spec_code": self.booth_code,
            "tags": list(self.crf_tags),
            "dwell_seconds": self.dwell_seconds,
            "crf_base_score": self.crf_base_score,
            "exposure_pos": self.booth_exp_pos,
            "is_new": self.booth_is_new,
            "window_start": self.crf_win_start,
            "window_end": self.crf_win_end,
            "extra_meta": dict(self.crf_meta),
        }


@dataclass(frozen=True)
class CraftBoothRejectedRow:
    crf_row_idx: int
    crf_cand_id: str
    crf_block_reason: str
    crf_detail: str

    def serialize_crf_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.crf_row_idx,
            "candidate_id": self.crf_cand_id,
            "reason_code": self.crf_block_reason,
            "detail": self.crf_detail,
        }


@dataclass(frozen=True)
class CraftBoothStageSummary:
    crf_batch_id: str
    crf_accepted_n: int
    crf_rejected_rows: Tuple[CraftBoothRejectedRow, ...]

    def serialize_crf_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.crf_batch_id,
            "accepted_count": self.crf_accepted_n,
            "rejected": [r.serialize_crf_rejected() for r in self.crf_rejected_rows],
        }


@dataclass(frozen=True)
class CraftBoothEditionRecord:
    crf_generation: int
    crf_item_n: int
    crf_source_action: str
    crf_pub_at: str

    def serialize_crf_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.crf_generation,
            "item_count": self.crf_item_n,
            "source_action": self.crf_source_action,
            "published_at": self.crf_pub_at,
        }
