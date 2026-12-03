"""手作市集展位曝光保底重排主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from craftfair.db_store import FairQuotaLedger
from craftfair.fair_query.service import CraftBoothLexiconService
from craftfair.booth_catalog.service import CraftBoothCatalogConflictError, CraftBoothCatalogService
from craftfair.permit_status_gate.service import CraftBoothRestrictionService
from craftfair.booth_recall.service import CraftBoothRecallService
from craftfair.footfall_signals.service import CraftBoothTelemetryService
from craftfair.quota_scheduler.service import CraftBoothRankerService
from craftfair.exposure_ledger.service import CraftBoothAuditService, CraftBoothStaleReceiptError
from craftfair.exposure_ledger.guarantee_store import CraftBoothGuaranteeStore


class BoothLineupPipeline:
    """负责手作市集展位曝光保底重排的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: FairQuotaLedger) -> None:
        self.crf_store = store
        self.crf_lock = threading.RLock()
        conn = store.connection
        self.crf_lexicon = CraftBoothLexiconService(conn)
        self.crf_catalog = CraftBoothCatalogService(conn)
        self.crf_restriction = CraftBoothRestrictionService(conn)
        self.crf_recall = CraftBoothRecallService()
        self.crf_telemetry = CraftBoothTelemetryService(conn)
        self.crf_ranker = CraftBoothRankerService(conn)
        self.crf_audit = CraftBoothAuditService(conn)
        self.crf_guarantee = CraftBoothGuaranteeStore(conn)
        # 为初始目录世代补登保底池（幂等），保证未经过发布的基线新锐摊位同样进入保底。
        self._register_crf_generation_pool(self.crf_catalog.current_crf_cat_gen(), at="2026-12-01T00:00:00Z")

    def _register_crf_generation_pool(self, crf_cat_gen: int, at: str) -> None:
        """按指定目录世代的在线目录登记新锐保底池（发布/回滚/初始化共用）。"""
        self.crf_guarantee.register_crf_generation_pool(
            crf_cat_gen,
            self.crf_catalog.list_crf_items(),
            at,
        )

    def read_crf_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.crf_lock:
            editions = self.crf_audit.read_crf_editions()
            return {
                "service": "craftfair",
                "title": "手作市集展位曝光保底重排",
                "mode": "diversity",
                "db_path": str(self.crf_store.crf_db_path),
                "journal_mode": self.crf_store.read_crf_journal_mode(),
                "editions": editions.serialize_crf_editions(),
                "active_schema": self.crf_telemetry.active_crf_schema(),
                "breaker_tripped": self.crf_ranker.is_crf_breaker_tripped(),
                "counts": self.crf_store.fetch_crf_counts(),
            }

    def execute_crf_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.crf_lock:
            parsed = self.crf_lexicon.parse_crf_request(
                query_text,
                at,
                history,
            )
            items = self.crf_catalog.list_crf_items()
            cat_gen = self.crf_catalog.current_crf_cat_gen()
            visibility = self.crf_restriction.evaluate_crf_items(
                items,
                at,
                user_id,
            )
            recall_res = self.crf_recall.retrieve_crf_candidates(
                parsed,
                items,
                visibility,
                zone,
            )
            bundle = self.crf_telemetry.resolve_crf_bundle(items, at)
            plan = self.crf_ranker.rank_crf_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
            )
            slip = self.crf_audit.issue_crf_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.crf_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_crf_plan()
            return {
                "service": "craftfair",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "booth_lineup": plan_data["booth_lineup"],
                "quota_allocation": plan_data["quota_allocation"],
                "coldstart_guarantee": plan_data["coldstart_guarantee"],
                "exposure_settlement": slip.serialize_crf_receipt()["exposure_settlement"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_crf_query(),
                "visibility": visibility.serialize_crf_visibility(),
                "recall": recall_res.serialize_crf_recall(),
                "telemetry": bundle.serialize_crf_bundle(),
                "receipt": slip.serialize_crf_receipt(),
            }

    def upsert_crf_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_lexicon.upsert_crf_rule(payload, at)

    def list_crf_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.crf_lock:
            return [r.serialize_crf_rule() for r in self.crf_lexicon.list_crf_rules()]

    def stage_crf_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.crf_lock:
            summary = self.crf_catalog.stage_crf_batch(batch_id, rows, at)
            return summary.serialize_crf_stage()

    def publish_crf_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.crf_lock:
            edition = self.crf_catalog.publish_crf_batch(batch_id, expected_generation, at)
            # 新锐摊位随目录发布进入保底：为新世代登记全新保底池，旧池与旧回执随之失效。
            self._register_crf_generation_pool(edition.crf_generation, at)
            return edition.serialize_crf_edition()

    def restore_crf_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.crf_lock:
            edition = self.crf_catalog.restore_crf_generation(target_generation, expected_generation, at)
            # 回滚同样落定新世代并重建保底池，世代单调递增，旧回执继续被漂移拦截。
            self._register_crf_generation_pool(edition.crf_generation, at)
            return edition.serialize_crf_edition()

    def list_crf_catalog_items(self) -> List[Dict[str, Any]]:
        with self.crf_lock:
            return [it.serialize_crf_item() for it in self.crf_catalog.list_crf_items()]

    def read_crf_guarantee_ledger(self) -> Dict[str, Any]:
        """读取当前目录世代的新锐保底池与实际入选累计曝光，供运营对账与巡检。"""
        with self.crf_lock:
            crf_gen = self.crf_catalog.current_crf_cat_gen()
            crf_pool = self.crf_guarantee.list_crf_pool(crf_gen)
            return {
                "service": "craftfair",
                "catalog_generation": crf_gen,
                "floor_exposures": self.crf_guarantee._crf_floor,
                "entries": [e.serialize_crf_guarantee() for e in crf_pool],
                "pool_summary": self.crf_guarantee.summarize_crf_pools(),
            }

    def set_crf_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_restriction.set_crf_restriction(payload, at)

    def upsert_crf_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_restriction.upsert_crf_grant(payload, at)

    def ingest_crf_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_telemetry.ingest_crf_point(payload, at)

    def trip_crf_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_ranker.trip_crf_breaker(reason, at)

    def reset_crf_breaker(self, at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_ranker.reset_crf_breaker(at)

    def verify_crf_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.crf_lock:
            chk = self.crf_audit.verify_crf_receipt(receipt_id)
            return chk.serialize_crf_check()

    def submit_crf_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.crf_lock:
            return self.crf_audit.submit_crf_feedback(receipt_id, note, at)


CraftBoothPipelineConflictError = CraftBoothCatalogConflictError
CraftBoothPipelineStaleReceiptError = CraftBoothStaleReceiptError
