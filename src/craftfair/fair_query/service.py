import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from craftfair.fair_query.contracts import CraftBoothParsedQuery, CraftBoothTermRule
from craftfair.fair_query.craft_vocab import (
    crf_build_equivalence_classes,
    crf_detect_rule_overlaps,
    crf_merge_dialog_context,
    crf_rewrite_with_spans,
    crf_select_best_rules,
)


class CraftBoothLexiconService:
    def __init__(self, crf_conn: sqlite3.Connection) -> None:
        self._crf_conn = crf_conn

    def current_crf_lex_gen(self) -> int:
        crf_row = self._crf_conn.execute(
            "SELECT crf_generation FROM crf_edition_ledger WHERE crf_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(crf_row[0]) if crf_row else 1

    def list_crf_rules(self) -> List[CraftBoothTermRule]:
        crf_rows = self._crf_conn.execute(
            "SELECT crf_rule_id, crf_alias_src, crf_canon_dst, crf_rule_prio, crf_equiv_grp, crf_eff_start, crf_eff_end "
            "FROM crf_lexicon_rules ORDER BY crf_rule_prio DESC, crf_rule_id ASC"
        ).fetchall()
        return [
            CraftBoothTermRule(
                crf_rule_id=r[0],
                crf_alias_src=r[1],
                crf_canon_dst=r[2],
                crf_rule_prio=int(r[3]),
                crf_equiv_grp=r[4],
                crf_eff_start=r[5],
                crf_eff_end=r[6],
            )
            for r in crf_rows
        ]

    def upsert_crf_rule(self, crf_payload: Dict[str, Any], crf_at: str) -> Dict[str, Any]:
        crf_rid = str(crf_payload.get("rule_id", "")).strip()
        crf_src = str(crf_payload.get("source", crf_payload.get("source_phrase", ""))).strip()
        crf_dst = str(crf_payload.get("canonical", crf_payload.get("canonical_phrase", ""))).strip()
        if not crf_rid or not crf_src or not crf_dst:
            raise ValueError("CRF_INVALID_LEXICON_RULE")
        crf_prio = int(crf_payload.get("priority", 10))
        crf_grp = str(crf_payload.get("equiv_group", "")).strip()
        crf_es = str(crf_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        crf_ee = str(crf_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if crf_ee <= crf_es:
            raise ValueError("CRF_INVALID_EFFECTIVE_WINDOW")
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_lexicon_rules "
                "(crf_rule_id, crf_alias_src, crf_canon_dst, crf_rule_prio, crf_equiv_grp, crf_eff_start, crf_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(crf_rule_id) DO UPDATE SET "
                "crf_alias_src=excluded.crf_alias_src, crf_canon_dst=excluded.crf_canon_dst, "
                "crf_rule_prio=excluded.crf_rule_prio, crf_equiv_grp=excluded.crf_equiv_grp, "
                "crf_eff_start=excluded.crf_eff_start, crf_eff_end=excluded.crf_eff_end",
                (crf_rid, crf_src, crf_dst, crf_prio, crf_grp, crf_es, crf_ee),
            )
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = crf_generation + 1, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_at, "lexicon"),
            )
        crf_gen = self.current_crf_lex_gen()
        crf_ovs = crf_detect_rule_overlaps(self.list_crf_rules())
        return {
            "rule_id": crf_rid,
            "lexicon_generation": crf_gen,
            "overlap_count": len(crf_ovs),
            "overlaps": [o.serialize_crf_overlap() for o in crf_ovs],
        }

    def parse_crf_request(
        self,
        booth_query: str,
        crf_at: str,
        crf_history: Optional[Sequence[str]] = None,
    ) -> CraftBoothParsedQuery:
        crf_rules = self.list_crf_rules()
        crf_amap = crf_select_best_rules(crf_rules, crf_at)
        crf_ntxt, crf_rtxt, crf_sp, crf_exp = crf_rewrite_with_spans(booth_query, crf_amap)
        crf_carry = crf_merge_dialog_context(crf_exp, list(crf_history or ()))
        for crf_ct in crf_carry:
            if crf_ct not in crf_exp:
                crf_exp.append(crf_ct)
        crf_eq = crf_build_equivalence_classes(crf_rules)
        crf_ovs = crf_detect_rule_overlaps(crf_rules)
        return CraftBoothParsedQuery(
            booth_query=booth_query,
            crf_norm_query=crf_ntxt,
            crf_rewritten_query=crf_rtxt,
            crf_lex_gen=self.current_crf_lex_gen(),
            crf_spans=tuple(crf_sp),
            crf_terms=tuple(crf_exp),
            crf_equiv_map=crf_eq,
            crf_overlaps=tuple(crf_ovs),
            crf_carryover=crf_carry,
        )
