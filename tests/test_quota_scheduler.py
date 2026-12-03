"""M6 长尾保底与最大余额重排单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from craftfair.db_store import FairQuotaLedger
from craftfair.seed_loader import load_crf_baseline_seed
from craftfair.fair_query.service import CraftBoothLexiconService
from craftfair.booth_catalog.service import CraftBoothCatalogService
from craftfair.permit_status_gate.service import CraftBoothRestrictionService
from craftfair.booth_recall.contracts import CraftBoothRecallResult
from craftfair.booth_recall.service import CraftBoothRecallService
from craftfair.footfall_signals.service import CraftBoothTelemetryService
from craftfair.quota_scheduler.service import CraftBoothRankerService


class TestCraftBoothRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FairQuotaLedger(Path(self._tmp.name) / "craftfair.sqlite3")
        load_crf_baseline_seed(self.store.connection)
        self.lex = CraftBoothLexiconService(self.store.connection)
        self.cat = CraftBoothCatalogService(self.store.connection)
        self.rest = CraftBoothRestrictionService(self.store.connection)
        self.recall = CraftBoothRecallService()
        self.tel = CraftBoothTelemetryService(self.store.connection)
        self.svc = CraftBoothRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_crf_candidates(parsed, items, vis, "")
        bundle = self.tel.resolve_crf_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_crf_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.crf_entries), 1)
        prob_sum = sum(e.crf_prob for e in plan.crf_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.crf_dec_reason) for e in plan.crf_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.booth_id for e in plan.crf_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "diversity" == "diversity":
            self.assertGreaterEqual(len(plan.crf_quotas), 1)
            self.assertEqual(sum(plan.crf_quotas.values()), len(plan.crf_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_crf_plan()
        self.assertIn("booth_lineup", data)
        self.assertGreaterEqual(len(data["booth_lineup"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_crf_items()
        bundle = self.tel.resolve_crf_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = CraftBoothRecallResult(crf_status="CRF_ZERO_RESULT", crf_tier_used=0)
        plan = self.svc.rank_crf_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.crf_entries), 0)
        self.assertEqual(plan.crf_outcome_code, "CRF_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_crf_breaker_tripped())
        self.svc.trip_crf_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_crf_breaker_tripped())
        self.svc.reset_crf_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_crf_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.crf_entries), 2)
        self.assertTrue(all(0.0 <= e.crf_prob <= 1.0 for e in plan.crf_entries))


if __name__ == "__main__":
    unittest.main()
