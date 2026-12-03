import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.booth_recall.contracts import CraftBoothRecallHit
from craftfair.footfall_signals.contracts import CraftBoothResolvedSignal
from craftfair.quota_scheduler.contracts import CraftBoothRankedEntry


def crf_stable_softmax(crf_logits: Sequence[float], crf_temp: float = 1.0) -> List[float]:
    if not crf_logits:
        return []
    crf_t = max(1e-6, float(crf_temp))
    crf_sc = [float(x) / crf_t for x in crf_logits]
    crf_pk = max(crf_sc)
    crf_ex = [math.exp(x - crf_pk) for x in crf_sc]
    crf_dn = sum(crf_ex)
    if crf_dn <= 0.0:
        return [1.0 / len(crf_logits) for _ in crf_logits]
    return [v / crf_dn for v in crf_ex]


def crf_hamilton_quota(crf_weights: Dict[str, float], crf_slots: int) -> Dict[str, int]:
    if crf_slots <= 0 or not crf_weights:
        return {}
    crf_tw = sum(max(0.0, v) for v in crf_weights.values())
    if crf_tw <= 0.0:
        crf_ks = sorted(crf_weights)
        crf_base = crf_slots // len(crf_ks)
        crf_rem = crf_slots % len(crf_ks)
        return {k: crf_base + (1 if i < crf_rem else 0) for i, k in enumerate(crf_ks)}
    crf_ex = {k: (max(0.0, v) / crf_tw) * crf_slots for k, v in crf_weights.items()}
    crf_fl = {k: int(math.floor(v)) for k, v in crf_ex.items()}
    crf_left = crf_slots - sum(crf_fl.values())
    crf_rems = sorted(crf_ex.keys(), key=lambda k: (-(crf_ex[k] - crf_fl[k]), k))
    for crf_rk in crf_rems[:crf_left]:
        crf_fl[crf_rk] += 1
    return crf_fl


def crf_select_entries(
    crf_hits: Sequence[CraftBoothRecallHit],
    crf_imap: Dict[str, CraftBoothCatalogItem],
    crf_smap: Dict[str, CraftBoothResolvedSignal],
    crf_limit: int,
    crf_temp: float = 1.25,
    crf_ood_th: float = 0.015,
) -> Tuple[List[CraftBoothRankedEntry], Dict[str, int]]:
    crf_sc: List[Tuple[float, CraftBoothCatalogItem, CraftBoothRecallHit, CraftBoothResolvedSignal]] = []
    for crf_hit in crf_hits:
        booth_stall = crf_imap[crf_hit.booth_id]
        crf_sig = crf_smap[crf_hit.booth_id]
        crf_lg = (crf_hit.crf_rrf * 32.0) + (booth_stall.crf_base_score * 1.4)
        crf_lg += max(-0.5, min(0.5, crf_sig.crf_zscore * 0.2))
        if booth_stall.booth_is_new:
            crf_lg += 0.35
        crf_sc.append((crf_lg, booth_stall, crf_hit, crf_sig))

    crf_probs = crf_stable_softmax([r[0] for r in crf_sc], crf_temp=crf_temp)
    crf_zw: Dict[str, float] = {}
    for crf_idx, (_, booth_stall, _, _) in enumerate(crf_sc):
        crf_bk = "crf_new_explore" if ("diversity" == "feedback" and booth_stall.booth_is_new) else booth_stall.craft_genre
        crf_zw[crf_bk] = crf_zw.get(crf_bk, 0.0) + max(0.1, crf_probs[crf_idx])
    crf_tn = min(crf_limit, len(crf_sc))
    crf_qts = crf_hamilton_quota(crf_zw, crf_tn)

    crf_cands = sorted(
        [(crf_probs[i], crf_sc[i][0], crf_sc[i][1], crf_sc[i][2], crf_sc[i][3]) for i in range(len(crf_sc))],
        key=lambda r: (-r[0], r[2].booth_id),
    )
    crf_chosen: List[CraftBoothRankedEntry] = []
    crf_used_c: Dict[str, int] = {}
    crf_used_id = set()

    for crf_pr, crf_lg, booth_stall, crf_hit, crf_sig in crf_cands:
        crf_bk = "crf_new_explore" if ("diversity" == "feedback" and booth_stall.booth_is_new) else booth_stall.craft_genre
        if crf_used_c.get(crf_bk, 0) < crf_qts.get(crf_bk, 1) and len(crf_chosen) < crf_tn:
            crf_used_c[crf_bk] = crf_used_c.get(crf_bk, 0) + 1
            crf_used_id.add(booth_stall.booth_id)
            crf_chosen.append(
                CraftBoothRankedEntry(
                    booth_id=booth_stall.booth_id,
                    booth_title=booth_stall.booth_title,
                    craft_genre=booth_stall.craft_genre,
                    crf_score=crf_lg,
                    crf_prob=crf_pr,
                    crf_sig_val=crf_sig.crf_canon_val,
                    crf_sig_src=crf_sig.crf_src_kind,
                    crf_fb_reason=crf_sig.crf_fb_reason,
                    crf_dec_reason="CRF_COLDSTART_QUOTA" if ("diversity" == "feedback" and booth_stall.booth_is_new) else "CRF_DIVERSITY_QUOTA",
                    crf_ood=(crf_hit.crf_rrf < crf_ood_th),
                )
            )
    for crf_pr, crf_lg, booth_stall, crf_hit, crf_sig in crf_cands:
        if len(crf_chosen) >= crf_tn:
            break
        if booth_stall.booth_id not in crf_used_id:
            crf_used_id.add(booth_stall.booth_id)
            crf_chosen.append(
                CraftBoothRankedEntry(
                    booth_id=booth_stall.booth_id,
                    booth_title=booth_stall.booth_title,
                    craft_genre=booth_stall.craft_genre,
                    crf_score=crf_lg,
                    crf_prob=crf_pr,
                    crf_sig_val=crf_sig.crf_canon_val,
                    crf_sig_src=crf_sig.crf_src_kind,
                    crf_fb_reason=crf_sig.crf_fb_reason,
                    crf_dec_reason="CRF_OVERFLOW_RANKED",
                    crf_ood=(crf_hit.crf_rrf < crf_ood_th),
                )
            )
    return crf_chosen, crf_qts

