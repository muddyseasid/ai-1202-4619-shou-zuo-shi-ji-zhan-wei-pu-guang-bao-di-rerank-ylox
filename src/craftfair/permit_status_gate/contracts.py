from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothRestrictionRule:
    booth_id: str
    crf_block_reason: str
    crf_win_start: str
    crf_win_end: str
    crf_is_blocked: bool

    def serialize_crf_restriction(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "reason_code": self.crf_block_reason,
            "win_start": self.crf_win_start,
            "win_end": self.crf_win_end,
            "suspended": self.crf_is_blocked,
        }


@dataclass(frozen=True)
class CraftBoothAccessGrant:
    crf_user_id: str
    crf_tenant: str
    crf_role: str
    crf_win_start: str
    crf_win_end: str
    crf_revoked: bool

    def serialize_crf_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.crf_user_id,
            "tenant": self.crf_tenant,
            "role": self.crf_role,
            "win_start": self.crf_win_start,
            "win_end": self.crf_win_end,
            "revoked": self.crf_revoked,
        }


@dataclass(frozen=True)
class CraftBoothGateDecision:
    booth_id: str
    crf_allowed: bool
    crf_block_reason: str

    def serialize_crf_decision(self) -> Dict[str, Any]:
        return {
            "booth_id": self.booth_id,
            "allowed": self.crf_allowed,
            "reason_code": self.crf_block_reason,
        }


@dataclass(frozen=True)
class CraftBoothVisibilitySnapshot:
    crf_rest_gen: int
    crf_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    crf_blocked: Tuple[CraftBoothGateDecision, ...] = field(default_factory=tuple)
    crf_all_masked: bool = False
    crf_mask_reason: str = ""

    def serialize_crf_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.crf_rest_gen,
            "visible_ids": list(self.crf_visible_ids),
            "blocked": [b.serialize_crf_decision() for b in self.crf_blocked],
            "all_masked": self.crf_all_masked,
            "mask_reason": self.crf_mask_reason,
        }
