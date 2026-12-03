import math
from datetime import datetime, timezone
from typing import Dict, List, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.booth_recall.contracts import CraftBoothRecallHit
from craftfair.footfall_signals.contracts import CraftBoothResolvedSignal
from craftfair.quota_scheduler.contracts import CraftBoothRankedEntry

# 单次排序最多为冷启动保底预留的槽位数（普通时段 / 临近闭市时段）。
CRF_GUARANTEE_SLOT_CAP = 1
CRF_GUARANTEE_CLOSING_SLOT_CAP = 2
# 距摊位出摊窗口结束不足该秒数时视为「快闭市」，提高保底预留上限。
CRF_CLOSING_WINDOW_SECONDS = 2 * 60 * 60


def crf_parse_iso_z(crf_ts: str) -> datetime:
    """解析服务内统一的 ISO-8601 UTC（Z）时间戳；非法值退回 max 时间避免误触发闭市。"""
    try:
        return datetime.fromisoformat(str(crf_ts).replace("Z", "+00:00"))
    except ValueError:
        return datetime.max.replace(tzinfo=timezone.utc)


def crf_is_near_closing(
    booth_stalls: Sequence[CraftBoothCatalogItem],
    crf_deficit_ids: Sequence[str],
    crf_at: str,
) -> bool:
    """存在仍欠曝光的新锐摊位，且其中任一摊位距自身出摊窗口结束已进入闭市倒计时。"""
    crf_now = crf_parse_iso_z(crf_at)
    crf_lookup = {it.booth_id: it for it in booth_stalls}
    for crf_iid in crf_deficit_ids:
        booth_stall = crf_lookup.get(crf_iid)
        if booth_stall is None:
            continue
        crf_end = crf_parse_iso_z(booth_stall.crf_win_end)
        crf_remaining = (crf_end - crf_now).total_seconds()
        if 0.0 <= crf_remaining <= float(CRF_CLOSING_WINDOW_SECONDS):
            return True
    return False


def crf_resolve_guarantee_cap(
    booth_stalls: Sequence[CraftBoothCatalogItem],
    crf_deficit_ids: Sequence[str],
    crf_at: str,
) -> Tuple[int, str]:
    """按是否临近闭市决定单次保底预留槽上限，返回 (上限, 决策理由码)。"""
    if crf_deficit_ids and crf_is_near_closing(booth_stalls, crf_deficit_ids, crf_at):
        return CRF_GUARANTEE_CLOSING_SLOT_CAP, "CRF_COLDSTART_NEAR_CLOSING"
    return CRF_GUARANTEE_SLOT_CAP, "CRF_COLDSTART_RESERVE"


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


def crf_build_ranked_entry(
    crf_lg: float,
    crf_pr: float,
    booth_stall: CraftBoothCatalogItem,
    crf_hit: CraftBoothRecallHit,
    crf_sig: CraftBoothResolvedSignal,
    crf_dec_reason: str,
    crf_ood_th: float,
) -> CraftBoothRankedEntry:
    return CraftBoothRankedEntry(
        booth_id=booth_stall.booth_id,
        booth_title=booth_stall.booth_title,
        craft_genre=booth_stall.craft_genre,
        crf_score=crf_lg,
        crf_prob=crf_pr,
        crf_sig_val=crf_sig.crf_canon_val,
        crf_sig_src=crf_sig.crf_src_kind,
        crf_fb_reason=crf_sig.crf_fb_reason,
        crf_dec_reason=crf_dec_reason,
        crf_ood=(crf_hit.crf_rrf < crf_ood_th),
    )


def crf_select_entries(
    crf_hits: Sequence[CraftBoothRecallHit],
    crf_imap: Dict[str, CraftBoothCatalogItem],
    crf_smap: Dict[str, CraftBoothResolvedSignal],
    crf_limit: int,
    crf_temp: float = 1.25,
    crf_ood_th: float = 0.015,
    crf_deficit_map: Dict[str, int] | None = None,
    crf_at: str = "2026-12-02T10:00:00Z",
) -> Tuple[List[CraftBoothRankedEntry], Dict[str, int], Dict[str, object]]:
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
    crf_cand_index = {r[2].booth_id: r for r in crf_cands}

    # ---- 冷启动保底：按回执台账缺口先锁定预留槽，但数量严格受单次 cap 与 limit 约束 ----
    crf_def_map = dict(crf_deficit_map or {})
    crf_deficit_ids = [iid for iid in crf_def_map if crf_def_map.get(iid, 0) > 0]
    crf_cap, crf_cap_reason = crf_resolve_guarantee_cap(
        [r[2] for r in crf_cands], crf_deficit_ids, crf_at
    )
    crf_gmeta: Dict[str, object] = {
        "mode": "CRF_GUARANTEE_INACTIVE",
        "near_closing": crf_cap_reason == "CRF_COLDSTART_NEAR_CLOSING",
        "slot_cap": crf_cap,
        "deficit_before": dict(sorted(crf_def_map.items())),
        "guaranteed_booth_ids": [],
        "decision_reason": "",
    }
    # 缺口大的优先，同缺口按查询相关度（概率降序、ID 升序）择优，避免硬塞最不相关的摊位。
    crf_pick_order = sorted(
        crf_deficit_ids,
        key=lambda iid: (-crf_def_map[iid], -(crf_cand_index[iid][0] if iid in crf_cand_index else -1.0), iid),
    )
    crf_reserved: List[str] = []
    for crf_iid in crf_pick_order:
        if len(crf_reserved) >= min(crf_cap, crf_tn):
            break
        if crf_iid in crf_cand_index:
            crf_reserved.append(crf_iid)
    crf_gset = set(crf_reserved)

    crf_chosen: List[CraftBoothRankedEntry] = []
    crf_used_c: Dict[str, int] = {}
    crf_used_id = set()

    def _crf_bucket(booth_stall: CraftBoothCatalogItem) -> str:
        return "crf_new_explore" if ("diversity" == "feedback" and booth_stall.booth_is_new) else booth_stall.craft_genre

    # ---- 常规多样性配额通道：仅使用扣除保底预留后的剩余名额，最贴合查询的摊位优先 ----
    crf_relevance_budget = crf_tn - len(crf_reserved)
    for crf_pr, crf_lg, booth_stall, crf_hit, crf_sig in crf_cands:
        if len(crf_chosen) >= crf_relevance_budget:
            break
        crf_bk = _crf_bucket(booth_stall)
        if crf_used_c.get(crf_bk, 0) >= crf_qts.get(crf_bk, 1):
            continue
        crf_used_c[crf_bk] = crf_used_c.get(crf_bk, 0) + 1
        crf_used_id.add(booth_stall.booth_id)
        crf_reason = "CRF_COLDSTART_QUOTA" if ("diversity" == "feedback" and booth_stall.booth_is_new) else "CRF_DIVERSITY_QUOTA"
        crf_chosen.append(crf_build_ranked_entry(crf_lg, crf_pr, booth_stall, crf_hit, crf_sig, crf_reason, crf_ood_th))

    # ---- 保底预留通道：把锁定的缺口摊位补入预留槽（跳过已被常规通道自然选中的）----
    crf_actual_reserved: List[str] = []
    for crf_iid in crf_reserved:
        if len(crf_chosen) >= crf_tn:
            break
        if crf_iid in crf_used_id:
            continue
        crf_pr, crf_lg, booth_stall, crf_hit, crf_sig = crf_cand_index[crf_iid]
        crf_used_id.add(crf_iid)
        crf_actual_reserved.append(crf_iid)
        crf_chosen.append(
            crf_build_ranked_entry(crf_lg, crf_pr, booth_stall, crf_hit, crf_sig, crf_cap_reason, crf_ood_th)
        )

    # ---- 溢出补齐：剩余名额按相关度顺延，名单长度严格不超过单次上限 ----
    for crf_pr, crf_lg, booth_stall, crf_hit, crf_sig in crf_cands:
        if len(crf_chosen) >= crf_tn:
            break
        if booth_stall.booth_id not in crf_used_id:
            crf_used_id.add(booth_stall.booth_id)
            crf_chosen.append(
                crf_build_ranked_entry(crf_lg, crf_pr, booth_stall, crf_hit, crf_sig, "CRF_OVERFLOW_RANKED", crf_ood_th)
            )

    # 在最终入选集合内重归一化校准概率，保证概率守恒（和为 1）且取值仍在 [0,1]。
    crf_prob_sum = sum(e.crf_prob for e in crf_chosen)
    if crf_prob_sum > 0.0:
        crf_chosen = [
            CraftBoothRankedEntry(
                booth_id=e.booth_id,
                booth_title=e.booth_title,
                craft_genre=e.craft_genre,
                crf_score=e.crf_score,
                crf_prob=e.crf_prob / crf_prob_sum,
                crf_sig_val=e.crf_sig_val,
                crf_sig_src=e.crf_sig_src,
                crf_fb_reason=e.crf_fb_reason,
                crf_dec_reason=e.crf_dec_reason,
                crf_ood=e.crf_ood,
            )
            for e in crf_chosen
        ]

    if crf_actual_reserved:
        crf_gmeta.update(
            mode="CRF_GUARANTEE_ACTIVE",
            guaranteed_booth_ids=list(crf_actual_reserved),
            decision_reason=crf_cap_reason,
        )
    elif crf_reserved:
        # 有缺口候选但无需让位（常规通道已自然覆盖），记录为观察态而非强制预留。
        crf_gmeta.update(
            mode="CRF_GUARANTEE_OBSERVED",
            guaranteed_booth_ids=[],
            decision_reason=crf_cap_reason,
        )
    return crf_chosen, crf_qts, crf_gmeta


