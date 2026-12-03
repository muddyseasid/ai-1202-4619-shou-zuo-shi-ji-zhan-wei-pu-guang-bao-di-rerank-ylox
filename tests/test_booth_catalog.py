"""M2 市集摊位增量签发单元测试（覆盖 TRAP-05 / TRAP-23）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from craftfair.db_store import FairQuotaLedger
from craftfair.seed_loader import load_crf_baseline_seed
from craftfair.booth_catalog.service import CraftBoothCatalogConflictError, CraftBoothCatalogService


class TestCraftBoothCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FairQuotaLedger(Path(self._tmp.name) / "craftfair.sqlite3")
        load_crf_baseline_seed(self.store.connection)
        self.svc = CraftBoothCatalogService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_stage_isolates_dirty_rows(self) -> None:
        """TRAP-05: 暂存批次自动隔离缺编号或非法坏行，同时保留合法行且不改在线目录。"""
        before_ids = {it.booth_id for it in self.svc.list_crf_items()}
        rows = [{'item_id': 'CRF-1907', 'title': '东廊B08 独立柴烧陶器手作展位 青年驻地窑', 'zone': '新锐陶艺', 'code': 'STALL-B08', 'tags': ['独立柴烧陶器手作展位', '茶器', '手作', '新锐'], 'base_metric': 220.0, 'base_score': 0.89, 'exposure_pos': 5, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': '', 'title': '缺摊位证脏记录', 'zone': '陶艺区', 'code': '', 'tags': [], 'base_metric': -15.0, 'base_score': 0.2}]
        summary = self.svc.stage_crf_batch("batch-dirty-01", rows, "2026-12-02T11:00:00Z")
        self.assertEqual(summary.crf_accepted_n, 1)
        self.assertEqual(len(summary.crf_rejected_rows), 1)
        after_ids = {it.booth_id for it in self.svc.list_crf_items()}
        self.assertEqual(before_ids, after_ids)

    def test_optimistic_lock_and_monotonic_restore(self) -> None:
        """TRAP-23: 发布与回滚强制校验预期世代，回滚后目录世代继续单调递增。"""
        valid_rows = [{'item_id': 'CRF-1907', 'title': '东廊B08 独立柴烧陶器手作展位 青年驻地窑', 'zone': '新锐陶艺', 'code': 'STALL-B08', 'tags': ['独立柴烧陶器手作展位', '茶器', '手作', '新锐'], 'base_metric': 220.0, 'base_score': 0.89, 'exposure_pos': 5, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.svc.stage_crf_batch("batch-v2", valid_rows, "2026-12-02T11:00:00Z")
        with self.assertRaises(CraftBoothCatalogConflictError):
            self.svc.publish_crf_batch("batch-v2", expected_gen := 99, "2026-12-02T11:01:00Z")
        pub = self.svc.publish_crf_batch("batch-v2", 1, "2026-12-02T11:02:00Z")
        self.assertEqual(pub.crf_generation, 2)
        with self.assertRaises(CraftBoothCatalogConflictError):
            self.svc.restore_crf_generation(1, 1, "2026-12-02T11:03:00Z")
        rest = self.svc.restore_crf_generation(1, 2, "2026-12-02T11:04:00Z")
        self.assertEqual(rest.crf_generation, 3)
        self.assertEqual(self.svc.current_crf_cat_gen(), 3)

    def test_publish_updates_active_catalog_and_snapshot(self) -> None:
        valid_rows = [{'item_id': 'CRF-1907', 'title': '东廊B08 独立柴烧陶器手作展位 青年驻地窑', 'zone': '新锐陶艺', 'code': 'STALL-B08', 'tags': ['独立柴烧陶器手作展位', '茶器', '手作', '新锐'], 'base_metric': 220.0, 'base_score': 0.89, 'exposure_pos': 5, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        new_id = valid_rows[0]["item_id"]
        self.svc.stage_crf_batch("batch-live", valid_rows, "2026-12-02T11:00:00Z")
        ed = self.svc.publish_crf_batch("batch-live", 1, "2026-12-02T11:05:00Z")
        self.assertEqual(ed.crf_generation, 2)
        ids = {it.booth_id for it in self.svc.list_crf_items()}
        self.assertIn(new_id, ids)

    def test_publish_empty_batch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.publish_crf_batch("non-existent-batch", 1, "2026-12-02T11:05:00Z")

    def test_restore_missing_generation_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.restore_crf_generation(999, 1, "2026-12-02T11:05:00Z")

    def test_stage_empty_batch_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.stage_crf_batch("   ", [], "2026-12-02T11:05:00Z")


if __name__ == "__main__":
    unittest.main()
