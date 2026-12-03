import math
import re
from typing import Dict, List, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.booth_recall.contracts import CraftBoothRecallHit, CraftBoothRecallResult

_CRF_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def crf_doc_tokens(booth_stall: CraftBoothCatalogItem) -> List[str]:
    crf_pass = str(booth_stall.crf_meta.get("passage", ""))
    crf_comb = f"{booth_stall.booth_title} {booth_stall.booth_code} {' '.join(booth_stall.crf_tags)} {crf_pass}".lower()
    crf_base = _CRF_DOC_TOK_RE.findall(crf_comb)
    crf_pcs = list(crf_base)
    for crf_tk in crf_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in crf_tk) and len(crf_tk) >= 2:
            for crf_bi in range(len(crf_tk) - 1):
                crf_pcs.append(crf_tk[crf_bi:crf_bi + 2])
    return crf_pcs


def crf_query_subterms(crf_terms: Sequence[str]) -> List[str]:
    crf_out: List[str] = []
    crf_seen = set()
    for crf_tm in crf_terms:
        crf_cl = crf_tm.lower().strip()
        if crf_cl and crf_cl not in crf_seen:
            crf_seen.add(crf_cl)
            crf_out.append(crf_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in crf_cl) and len(crf_cl) >= 2:
            for crf_bi in range(len(crf_cl) - 1):
                crf_bg = crf_cl[crf_bi:crf_bi + 2]
                if crf_bg not in crf_seen:
                    crf_seen.add(crf_bg)
                    crf_out.append(crf_bg)
    return crf_out


def crf_bm25_scores(
    booth_stalls: Sequence[CraftBoothCatalogItem],
    crf_qterms: Sequence[str],
    crf_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    crf_ndocs = len(booth_stalls)
    if crf_ndocs == 0:
        return {}, {}
    crf_exp_q = crf_query_subterms(crf_qterms)
    crf_tok_map = {it.booth_id: crf_doc_tokens(it) for it in booth_stalls}
    crf_avg = sum(len(t) for t in crf_tok_map.values()) / float(crf_ndocs)
    if crf_avg <= 0.0:
        return {}, {}
    crf_df: Dict[str, int] = {}
    for crf_tlist in crf_tok_map.values():
        for crf_ut in set(crf_tlist):
            crf_df[crf_ut] = crf_df.get(crf_ut, 0) + 1

    crf_scores: Dict[str, float] = {}
    crf_m_map: Dict[str, Tuple[str, ...]] = {}
    for booth_stall in booth_stalls:
        crf_dtoks = crf_tok_map[booth_stall.booth_id]
        crf_dlen = len(crf_dtoks)
        crf_tf: Dict[str, int] = {}
        for crf_t in crf_dtoks:
            crf_tf[crf_t] = crf_tf.get(crf_t, 0) + 1
        crf_tot = 0.0
        crf_matched: List[str] = []
        crf_blob = f"{booth_stall.booth_title} {booth_stall.booth_code} {' '.join(booth_stall.crf_tags)} {booth_stall.crf_meta.get('passage', '')}".lower()
        for crf_qt in crf_exp_q:
            crf_fr = crf_tf.get(crf_qt, 0)
            if crf_fr == 0 and crf_qt in crf_blob:
                crf_fr = 1
            if crf_fr > 0:
                crf_matched.append(crf_qt)
                crf_dfv = crf_df.get(crf_qt, 1)
                crf_idf = math.log(1.0 + (crf_ndocs - crf_dfv + 0.5) / (crf_dfv + 0.5))
                crf_den = crf_fr + 1.5 * (0.25 + 0.75 * (crf_dlen / crf_avg))
                crf_tot += crf_idf * (crf_fr * 2.5) / crf_den
        if crf_tot > 0.0:
            crf_scores[booth_stall.booth_id] = crf_tot * crf_bscale
            crf_m_map[booth_stall.booth_id] = tuple(sorted(set(crf_matched)))
    return crf_scores, crf_m_map


def crf_secondary_channel_score(
    booth_stall: CraftBoothCatalogItem,
    crf_qterms: Sequence[str],
    crf_tzone: str,
    crf_sscale: float = 1.0,
) -> Tuple[float, str]:
    crf_cl = booth_stall.booth_code.lower()
    crf_tt = " ".join(booth_stall.crf_tags).lower()
    crf_ph = 0.50 if any(t and (t in crf_cl or crf_cl.startswith(t)) for t in crf_qterms) else 0.0
    crf_th = sum(1 for t in crf_qterms if t and t in crf_tt)
    crf_co = crf_th / float(max(1, len(crf_qterms)))
    crf_zb = 0.35 if (crf_tzone and booth_stall.craft_genre == crf_tzone) else 0.0
    return (crf_ph + 0.5 * crf_co + crf_zb) * crf_sscale, "crf_diversity_channel"


def crf_ips_weight(crf_exp_pos: int) -> float:
    crf_p = max(1, int(crf_exp_pos))
    crf_prop = 1.0 / math.log2(crf_p + 1.0)
    return min(2.0, 1.0 / crf_prop)


def _crf_dual_pass(
    crf_vis_items: Sequence[CraftBoothCatalogItem],
    crf_qterms: Sequence[str],
    crf_tzone: str,
    crf_bscale: float,
    crf_sscale: float,
    crf_tier: int,
) -> List[CraftBoothRecallHit]:
    crf_pool = [it for it in crf_vis_items if not crf_tzone or it.craft_genre == crf_tzone]
    if not crf_pool:
        return []
    crf_bmap, crf_mmap = crf_bm25_scores(crf_pool, crf_qterms, crf_bscale=crf_bscale)
    if not crf_bmap:
        return []
    crf_smap: Dict[str, float] = {}
    crf_nmap: Dict[str, str] = {}
    for booth_stall in crf_pool:
        if booth_stall.booth_id in crf_bmap:
            crf_sv, crf_nt = crf_secondary_channel_score(booth_stall, crf_qterms, crf_tzone, crf_sscale=crf_sscale)
            crf_smap[booth_stall.booth_id] = crf_sv
            crf_nmap[booth_stall.booth_id] = crf_nt

    crf_bord = sorted(crf_bmap, key=lambda iid: (-crf_bmap[iid], iid))
    crf_sord = sorted(crf_smap, key=lambda iid: (-crf_smap[iid], iid))
    crf_brk = {iid: idx + 1 for idx, iid in enumerate(crf_bord)}
    crf_srk = {iid: idx + 1 for idx, iid in enumerate(crf_sord)}
    crf_imap = {it.booth_id: it for it in crf_pool}

    crf_out: List[CraftBoothRecallHit] = []
    for crf_iid in crf_bord:
        crf_ra = crf_brk[crf_iid]
        crf_rb = crf_srk.get(crf_iid, len(crf_sord) + 1)
        crf_rrf = (1.0 / (60.0 + crf_ra)) + (1.0 / (60.0 + crf_rb))
        crf_iw = crf_ips_weight(crf_imap[crf_iid].booth_exp_pos)
        crf_out.append(
            CraftBoothRecallHit(
                booth_id=crf_iid,
                crf_bm25=crf_bmap[crf_iid],
                crf_sec_raw=crf_smap.get(crf_iid, 0.0),
                crf_rrf=crf_rrf * (0.85 + 0.15 * crf_iw),
                crf_ips=crf_iw,
                crf_matched=crf_mmap.get(crf_iid, ()),
                crf_ch_note=crf_nmap.get(crf_iid, "crf_rrf"),
                crf_tier=crf_tier,
            )
        )
    crf_out.sort(key=lambda h: (-h.crf_rrf, h.booth_id))
    return crf_out


def crf_execute_recall(
    crf_vis_items: Sequence[CraftBoothCatalogItem],
    crf_qterms: Sequence[str],
    crf_tzone: str = "",
    crf_all_masked: bool = False,
    crf_mreason: str = "",
    crf_bscale: float = 1.0,
    crf_sscale: float = 1.0,
) -> CraftBoothRecallResult:
    if crf_all_masked:
        return CraftBoothRecallResult(
            crf_status=crf_mreason or "CRF_ALL_MASKED",
            crf_tier_used=0,
            crf_trace=("crf:all_candidates_masked",),
            crf_hits=(),
        )
    if not crf_vis_items:
        return CraftBoothRecallResult(
            crf_status="CRF_CORPUS_EMPTY",
            crf_tier_used=0,
            crf_trace=("crf:visible_corpus_empty",),
            crf_hits=(),
        )
    crf_trc: List[str] = ["crf:tier0_strict_visible_recall"]
    crf_rhits = _crf_dual_pass(crf_vis_items, crf_qterms, crf_tzone, crf_bscale, crf_sscale, crf_tier=0)

    if not crf_rhits and crf_tzone:
        crf_rhits = _crf_dual_pass(crf_vis_items, crf_qterms, "", crf_bscale, crf_sscale, crf_tier=0)

    if not crf_rhits:
        crf_trc.append("crf:zero_relevant_hits")
        return CraftBoothRecallResult(
            crf_status="CRF_ZERO_RELEVANT_HITS",
            crf_tier_used=0,
            crf_trace=tuple(crf_trc),
            crf_hits=(),
        )
    crf_tu = crf_rhits[0].crf_tier
    crf_code = "CRF_RELAXED_OK" if crf_tu > 0 else "CRF_OK"
    return CraftBoothRecallResult(
        crf_status=crf_code,
        crf_tier_used=crf_tu,
        crf_trace=tuple(crf_trc),
        crf_hits=tuple(crf_rhits),
    )
