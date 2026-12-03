from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class CraftBoothTermRule:
    crf_rule_id: str
    crf_alias_src: str
    crf_canon_dst: str
    crf_rule_prio: int
    crf_equiv_grp: str
    crf_eff_start: str
    crf_eff_end: str

    def serialize_crf_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.crf_rule_id,
            "source_phrase": self.crf_alias_src,
            "canonical_phrase": self.crf_canon_dst,
            "priority": self.crf_rule_prio,
            "equiv_group": self.crf_equiv_grp,
            "eff_start": self.crf_eff_start,
            "eff_end": self.crf_eff_end,
        }


@dataclass(frozen=True)
class CraftBoothTokenSpan:
    crf_surface: str
    crf_normalized: str
    crf_orig_start: int
    crf_orig_end: int
    crf_rewritten: str
    crf_rule_id: str = ""

    def serialize_crf_span(self) -> Dict[str, Any]:
        return {
            "surface": self.crf_surface,
            "normalized": self.crf_normalized,
            "orig_start": self.crf_orig_start,
            "orig_end": self.crf_orig_end,
            "rewritten": self.crf_rewritten,
            "rule_id": self.crf_rule_id,
        }


@dataclass(frozen=True)
class CraftBoothOverlapWarning:
    crf_alias_src: str
    crf_first_rule: str
    crf_second_rule: str
    crf_ov_start: str
    crf_ov_end: str

    def serialize_crf_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.crf_alias_src,
            "first_rule_id": self.crf_first_rule,
            "second_rule_id": self.crf_second_rule,
            "overlap_start": self.crf_ov_start,
            "overlap_end": self.crf_ov_end,
        }


@dataclass(frozen=True)
class CraftBoothParsedQuery:
    booth_query: str
    crf_norm_query: str
    crf_rewritten_query: str
    crf_lex_gen: int
    crf_spans: Tuple[CraftBoothTokenSpan, ...] = field(default_factory=tuple)
    crf_terms: Tuple[str, ...] = field(default_factory=tuple)
    crf_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    crf_overlaps: Tuple[CraftBoothOverlapWarning, ...] = field(default_factory=tuple)
    crf_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_crf_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.booth_query,
            "normalized_text": self.crf_norm_query,
            "rewritten_text": self.crf_rewritten_query,
            "lexicon_generation": self.crf_lex_gen,
            "spans": [sp.serialize_crf_span() for sp in self.crf_spans],
            "expanded_terms": list(self.crf_terms),
            "equivalence_classes": {k: list(v) for k, v in self.crf_equiv_map.items()},
            "overlaps": [ow.serialize_crf_overlap() for ow in self.crf_overlaps],
            "context_carryover": list(self.crf_carryover),
        }
