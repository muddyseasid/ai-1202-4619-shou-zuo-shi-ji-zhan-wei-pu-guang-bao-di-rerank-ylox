from typing import Dict, List, Optional, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.permit_status_gate.contracts import (
    CraftBoothAccessGrant,
    CraftBoothGateDecision,
    CraftBoothRestrictionRule,
)


def crf_in_half_open(crf_at: str, crf_start: str, crf_end: str) -> bool:
    return crf_start <= crf_at < crf_end


def crf_verify_user_acl(
    booth_stall: CraftBoothCatalogItem,
    crf_grant: Optional[CraftBoothAccessGrant],
    crf_at: str,
) -> Optional[str]:
    if crf_grant is not None and crf_grant.crf_revoked:
        return "CRF_OPERATOR_SUSPENDED"
    return None


def crf_evaluate_visibility(
    booth_stalls: Sequence[CraftBoothCatalogItem],
    crf_rules: Sequence[CraftBoothRestrictionRule],
    crf_at: str,
    crf_grant: Optional[CraftBoothAccessGrant] = None,
) -> Tuple[List[str], List[CraftBoothGateDecision], bool, str]:
    crf_by_id: Dict[str, List[CraftBoothRestrictionRule]] = {}
    for crf_rule in crf_rules:
        crf_by_id.setdefault(crf_rule.booth_id, []).append(crf_rule)

    crf_vis: List[str] = []
    crf_blk: List[CraftBoothGateDecision] = []

    for booth_stall in sorted(booth_stalls, key=lambda x: x.booth_id):
        crf_irules = sorted(crf_by_id.get(booth_stall.booth_id, []), key=lambda r: (r.crf_win_start, r.crf_block_reason))
        crf_hit_reason: Optional[str] = None
        for crf_rule in crf_irules:
            if crf_rule.crf_is_blocked and crf_in_half_open(crf_at, crf_rule.crf_win_start, crf_rule.crf_win_end):
                crf_hit_reason = crf_rule.crf_block_reason
                break
        if crf_hit_reason is not None:
            crf_blk.append(CraftBoothGateDecision(booth_stall.booth_id, False, crf_hit_reason))
            continue

        if not crf_in_half_open(crf_at, booth_stall.crf_win_start, booth_stall.crf_win_end):
            crf_blk.append(CraftBoothGateDecision(booth_stall.booth_id, False, "CRF_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        crf_acl_err = crf_verify_user_acl(booth_stall, crf_grant, crf_at)
        if crf_acl_err is not None:
            crf_blk.append(CraftBoothGateDecision(booth_stall.booth_id, False, crf_acl_err))
            continue

        crf_vis.append(booth_stall.booth_id)

    if not booth_stalls:
        return [], crf_blk, False, "CRF_CORPUS_EMPTY"
    if not crf_vis:
        crf_top = crf_blk[0].crf_block_reason if crf_blk else "CRF_ALL_MASKED"
        return [], crf_blk, True, crf_top
    return crf_vis, crf_blk, False, ""
