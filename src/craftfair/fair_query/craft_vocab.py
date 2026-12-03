import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from craftfair.fair_query.contracts import (
    CraftBoothOverlapWarning,
    CraftBoothTermRule,
    CraftBoothTokenSpan,
)

_CRF_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def crf_project_nfkc_offsets(booth_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    crf_spans: List[Tuple[int, int]] = []
    crf_chars: List[str] = []
    crf_pos = 0
    crf_len = len(booth_query)
    while crf_pos < crf_len:
        crf_end = crf_pos + 1
        while crf_end < crf_len and unicodedata.combining(booth_query[crf_end]):
            crf_end += 1
        crf_cluster = booth_query[crf_pos:crf_end]
        crf_nfkc = unicodedata.normalize("NFKC", crf_cluster)
        crf_bare = "".join(ch for ch in crf_nfkc if not unicodedata.combining(ch))
        crf_low = crf_bare.lower()
        for crf_ch in crf_low:
            crf_chars.append(crf_ch)
            crf_spans.append((crf_pos, crf_end))
        crf_pos = crf_end
    return crf_spans, "".join(crf_chars), crf_chars


def crf_detect_rule_overlaps(crf_rules: Sequence[CraftBoothTermRule]) -> List[CraftBoothOverlapWarning]:
    crf_grouped: Dict[str, List[CraftBoothTermRule]] = {}
    for crf_rule in crf_rules:
        _, crf_k, _ = crf_project_nfkc_offsets(crf_rule.crf_alias_src)
        crf_grouped.setdefault(crf_k.strip(), []).append(crf_rule)
    crf_warns: List[CraftBoothOverlapWarning] = []
    for crf_src in sorted(crf_grouped):
        crf_ord = sorted(crf_grouped[crf_src], key=lambda r: (r.crf_eff_start, r.crf_eff_end, r.crf_rule_id))
        for crf_i in range(len(crf_ord)):
            crf_l = crf_ord[crf_i]
            for crf_j in range(crf_i + 1, len(crf_ord)):
                crf_r = crf_ord[crf_j]
                if crf_r.crf_eff_start < crf_l.crf_eff_end and crf_l.crf_eff_start < crf_r.crf_eff_end:
                    if crf_l.crf_canon_dst != crf_r.crf_canon_dst:
                        crf_warns.append(
                            CraftBoothOverlapWarning(
                                crf_alias_src=crf_src,
                                crf_first_rule=crf_l.crf_rule_id,
                                crf_second_rule=crf_r.crf_rule_id,
                                crf_ov_start=max(crf_l.crf_eff_start, crf_r.crf_eff_start),
                                crf_ov_end=min(crf_l.crf_eff_end, crf_r.crf_eff_end),
                            )
                        )
    return crf_warns


def crf_build_equivalence_classes(crf_rules: Sequence[CraftBoothTermRule]) -> Dict[str, Tuple[str, ...]]:
    crf_parent: Dict[str, str] = {}

    def crf_find(crf_node: str) -> str:
        while crf_parent[crf_node] != crf_node:
            crf_parent[crf_node] = crf_parent[crf_parent[crf_node]]
            crf_node = crf_parent[crf_node]
        return crf_node

    def crf_unite(crf_a: str, crf_b: str) -> None:
        crf_parent.setdefault(crf_a, crf_a)
        crf_parent.setdefault(crf_b, crf_b)
        crf_ra, crf_rb = crf_find(crf_a), crf_find(crf_b)
        if crf_ra != crf_rb:
            if crf_ra < crf_rb:
                crf_parent[crf_rb] = crf_ra
            else:
                crf_parent[crf_ra] = crf_rb

    for crf_rule in sorted(crf_rules, key=lambda r: r.crf_rule_id):
        _, crf_sn, _ = crf_project_nfkc_offsets(crf_rule.crf_alias_src)
        _, crf_cn, _ = crf_project_nfkc_offsets(crf_rule.crf_canon_dst)
        crf_sc, crf_cc = crf_sn.strip(), crf_cn.strip()
        if crf_sc and crf_cc:
            crf_unite(crf_sc, crf_cc)
            if crf_rule.crf_equiv_grp:
                crf_unite(crf_rule.crf_equiv_grp.lower(), crf_cc)

    crf_buckets: Dict[str, List[str]] = {}
    for crf_node in sorted(crf_parent):
        crf_buckets.setdefault(crf_find(crf_node), []).append(crf_node)
    crf_classes: Dict[str, Tuple[str, ...]] = {}
    for crf_members in crf_buckets.values():
        crf_sorted_m = tuple(sorted(set(crf_members)))
        crf_classes[crf_sorted_m[0]] = crf_sorted_m
    return crf_classes


def crf_select_best_rules(crf_rules: Sequence[CraftBoothTermRule], crf_at: str) -> Dict[str, CraftBoothTermRule]:
    crf_active: Dict[str, List[CraftBoothTermRule]] = {}
    for crf_rule in crf_rules:
        if crf_rule.crf_eff_start <= crf_at < crf_rule.crf_eff_end:
            _, crf_ns, _ = crf_project_nfkc_offsets(crf_rule.crf_alias_src)
            crf_key = crf_ns.strip()
            if crf_key:
                crf_active.setdefault(crf_key, []).append(crf_rule)
    crf_chosen: Dict[str, CraftBoothTermRule] = {}
    for crf_key, crf_cands in crf_active.items():
        crf_ranked = sorted(crf_cands, key=lambda r: (-r.crf_rule_prio, r.crf_rule_id))
        crf_chosen[crf_key] = crf_ranked[0]
    return crf_chosen


def crf_rewrite_with_spans(
    booth_query: str,
    crf_active_map: Dict[str, CraftBoothTermRule],
) -> Tuple[str, str, List[CraftBoothTokenSpan], List[str]]:
    crf_cspans, crf_norm_txt, _ = crf_project_nfkc_offsets(booth_query)
    crf_tok_spans: List[CraftBoothTokenSpan] = []
    crf_parts: List[str] = []
    crf_exp: List[str] = []
    crf_seen = set()

    for crf_m in _CRF_TOKEN_RE.finditer(crf_norm_txt):
        crf_ns, crf_ne = crf_m.start(), crf_m.end()
        if crf_ns >= len(crf_cspans) or crf_ne - 1 >= len(crf_cspans):
            continue
        crf_os = crf_cspans[crf_ns][0]
        crf_oe = crf_cspans[crf_ne - 1][1]
        crf_surf = booth_query[crf_os:crf_oe]
        crf_tn = crf_m.group(0)
        crf_hit_rule = crf_active_map.get(crf_tn)
        if crf_hit_rule is None:
            for crf_sk in sorted(crf_active_map, key=lambda k: (-len(k), k)):
                if crf_sk in crf_tn:
                    crf_hit_rule = crf_active_map[crf_sk]
                    break
        if crf_hit_rule is not None:
            _, crf_cn, _ = crf_project_nfkc_offsets(crf_hit_rule.crf_canon_dst)
            crf_rw = crf_cn.strip()
            crf_rid = crf_hit_rule.crf_rule_id
        else:
            crf_rw = crf_tn
            crf_rid = ""
        crf_tok_spans.append(
            CraftBoothTokenSpan(
                crf_surface=crf_surf,
                crf_normalized=crf_tn,
                crf_orig_start=crf_os,
                crf_orig_end=crf_oe,
                crf_rewritten=crf_rw,
                crf_rule_id=crf_rid,
            )
        )
        crf_parts.append(crf_rw)
        for crf_w in crf_rw.split():
            if crf_w and crf_w not in crf_seen:
                crf_seen.add(crf_w)
                crf_exp.append(crf_w)
        if crf_tn and crf_tn not in crf_seen:
            crf_seen.add(crf_tn)
            crf_exp.append(crf_tn)

    return crf_norm_txt, " ".join(crf_parts), crf_tok_spans, crf_exp


def crf_merge_dialog_context(crf_cur_terms: List[str], crf_history: List[str]) -> Tuple[str, ...]:
    crf_extra: List[str] = []
    for crf_hint in crf_history[:2]:
        crf_clean = crf_hint.strip()
        if crf_clean and crf_clean not in crf_cur_terms:
            crf_extra.append(crf_clean)
    return tuple(crf_extra)

