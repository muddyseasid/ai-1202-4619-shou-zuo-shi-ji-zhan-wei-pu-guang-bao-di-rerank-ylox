"""M3 许可吊销与出摊窗口单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from craftfair.db_store import FairQuotaLedger
from craftfair.seed_loader import load_crf_baseline_seed
from craftfair.booth_catalog.service import CraftBoothCatalogService
from craftfair.permit_status_gate.service import CraftBoothRestrictionService


class TestCraftBoothRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FairQuotaLedger(Path(self._tmp.name) / "craftfair.sqlite3")
        load_crf_baseline_seed(self.store.connection)
        self.cat = CraftBoothCatalogService(self.store.connection)
        self.svc = CraftBoothRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_crf_restriction(
            {
                "item_id": "CRF-1901",
                "reason": "CRF_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_crf_items()
        vis_start = self.svc.evaluate_crf_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_crf_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("CRF-1901", vis_start.crf_visible_ids)
        self.assertIn("CRF-1901", vis_end.crf_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'CRF-1907', 'title': '东廊B08 独立柴烧陶器手作展位 青年驻地窑', 'zone': '新锐陶艺', 'code': 'STALL-B08', 'tags': ['独立柴烧陶器手作展位', '茶器', '手作', '新锐'], 'base_metric': 220.0, 'base_score': 0.89, 'exposure_pos': 5, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_crf_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_crf_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_crf_restriction(
            {
                "item_id": "CRF-1901",
                "reason": "CRF_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_crf_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_crf_items(self.cat.list_crf_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("CRF-1901", vis.crf_visible_ids)
        self.assertNotIn("CRF-1905", vis.crf_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_crf_rest_gen()
        res = self.svc.set_crf_restriction(
            {
                "item_id": "CRF-1901",
                "reason": "CRF_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_crf_restriction(
            {
                "item_id": "CRF-1905",
                "reason": "CRF_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_crf_items(self.cat.list_crf_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("CRF-1905", vis.crf_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_crf_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_crf_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_crf_items(self.cat.list_crf_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.crf_all_masked)
        self.assertEqual(len(vis.crf_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_crf_restriction(
                {
                    "item_id": "CRF-1901",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
