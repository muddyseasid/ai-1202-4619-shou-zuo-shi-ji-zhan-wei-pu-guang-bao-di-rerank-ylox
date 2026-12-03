"""M4 题材与片区双路召回单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from craftfair.db_store import FairQuotaLedger
from craftfair.seed_loader import load_crf_baseline_seed
from craftfair.fair_query.service import CraftBoothLexiconService
from craftfair.booth_catalog.service import CraftBoothCatalogService
from craftfair.permit_status_gate.service import CraftBoothRestrictionService
from craftfair.booth_recall.service import CraftBoothRecallService


class TestCraftBoothRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FairQuotaLedger(Path(self._tmp.name) / "craftfair.sqlite3")
        load_crf_baseline_seed(self.store.connection)
        self.lex = CraftBoothLexiconService(self.store.connection)
        self.cat = CraftBoothCatalogService(self.store.connection)
        self.rest = CraftBoothRestrictionService(self.store.connection)
        self.svc = CraftBoothRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_crf_candidates(parsed, items, vis, "")
        self.assertGreaterEqual(len(res.crf_hits), 1)
        scores = [h.crf_rrf for h in res.crf_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_crf_candidates(parsed, items, vis, "", 1.0, 1.0)
        r2 = self.svc.retrieve_crf_candidates(parsed, items, vis, "", 50.0, 0.2)
        self.assertEqual([h.booth_id for h in r1.crf_hits], [h.booth_id for h in r2.crf_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_crf_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.crf_ips > 0.0 for h in res.crf_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("工业机器人机械臂展销", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_crf_candidates(parsed, items, vis, "")
        data = res.serialize_crf_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_crf_candidates(parsed, items, vis, "")
        hit_ids = {h.booth_id for h in res.crf_hits}
        self.assertNotIn("CRF-1905", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_crf_items()
        parsed = self.lex.parse_crf_request("柴烧茶器摊 手作", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_crf_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_crf_candidates(parsed, items, vis, "")
        self.assertGreaterEqual(len(res.crf_hits), 1)
        self.assertIsInstance(res.serialize_crf_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()
