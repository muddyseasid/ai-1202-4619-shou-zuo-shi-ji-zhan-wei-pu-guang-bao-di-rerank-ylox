import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.booth_recall.contracts import CraftBoothRecallResult
from craftfair.exposure_ledger.guarantee_store import CraftBoothGuaranteeStore
from craftfair.footfall_signals.contracts import CraftBoothSignalBundle
from craftfair.quota_scheduler.contracts import CraftBoothRankingPlan
from craftfair.quota_scheduler.tail_guarantee import crf_select_entries


class CraftBoothRankerService:
    def __init__(self, crf_conn: Optional[sqlite3.Connection] = None) -> None:
        self._crf_conn = crf_conn
        self._crf_guarantee = CraftBoothGuaranteeStore(crf_conn) if crf_conn is not None else None

    def is_crf_breaker_tripped(self) -> bool:
        if self._crf_conn is None:
            return False
        crf_row = self._crf_conn.execute(
            "SELECT crf_state_json FROM crf_runtime_state WHERE crf_state_key = ?",
            ("crf_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(crf_row[0]).get("tripped", False)) if crf_row else False

    def trip_crf_breaker(self, crf_rsn: str, crf_at: str) -> Dict[str, Any]:
        if self._crf_conn is None:
            return {"tripped": True, "reason": crf_rsn}
        crf_doc = json.dumps({"tripped": True, "reason": crf_rsn}, ensure_ascii=False)
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(crf_state_key) DO UPDATE SET crf_state_json=excluded.crf_state_json, crf_updated_at=excluded.crf_updated_at",
                ("crf_experiment_breaker", crf_doc, crf_at),
            )
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = crf_generation + 1, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_at, "restriction"),
            )
        return {"tripped": True, "reason": crf_rsn}

    def reset_crf_breaker(self, crf_at: str) -> Dict[str, Any]:
        if self._crf_conn is None:
            return {"tripped": False}
        crf_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(crf_state_key) DO UPDATE SET crf_state_json=excluded.crf_state_json, crf_updated_at=excluded.crf_updated_at",
                ("crf_experiment_breaker", crf_doc, crf_at),
            )
        return {"tripped": False}

    def rank_crf_candidates(
        self,
        crf_rec: CraftBoothRecallResult,
        booth_stalls: Sequence[CraftBoothCatalogItem],
        crf_bundle: CraftBoothSignalBundle,
        crf_limit: int = 5,
        crf_subj: str = "",
        crf_layer: str = "",
        crf_at: str = "2026-12-02T10:00:00Z",
    ) -> CraftBoothRankingPlan:
        if not crf_rec.crf_hits:
            crf_ref = "CRF_REFUSED_NO_AUTHORIZED_EVIDENCE" if "diversity" == "dialog_rag" else ""
            return CraftBoothRankingPlan(crf_outcome_code=crf_rec.crf_status, crf_entries=(), crf_answer=crf_ref)
        crf_imap = {it.booth_id: it for it in booth_stalls}
        crf_cat_gen = self._read_crf_catalog_generation()
        crf_deficit = self._read_crf_deficit(crf_cat_gen)
        crf_ents, crf_qts, crf_gmeta = crf_select_entries(
            crf_rec.crf_hits,
            crf_imap,
            crf_bundle.crf_signals,
            crf_limit=crf_limit,
            crf_deficit_map=crf_deficit,
            crf_at=crf_at,
        )
        crf_gmeta = dict(crf_gmeta)
        crf_gmeta["catalog_generation"] = crf_cat_gen
        return CraftBoothRankingPlan(
            crf_outcome_code=crf_rec.crf_status,
            crf_entries=tuple(crf_ents),
            crf_quotas=crf_qts,
            crf_guarantee=crf_gmeta,
        )

    def _read_crf_catalog_generation(self) -> int:
        if self._crf_conn is None:
            return 1
        crf_row = self._crf_conn.execute(
            "SELECT crf_generation FROM crf_edition_ledger WHERE crf_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(crf_row[0]) if crf_row else 1

    def _read_crf_deficit(self, crf_cat_gen: int) -> Dict[str, int]:
        if self._crf_guarantee is None:
            return {}
        return self._crf_guarantee.read_crf_deficit_map(crf_cat_gen)
