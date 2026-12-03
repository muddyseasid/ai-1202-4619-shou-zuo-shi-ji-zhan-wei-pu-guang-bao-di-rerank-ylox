"""M7 新锐冷启动保底池与按回执对账单元测试。

覆盖需求要点：
- 新锐摊位随目录发布进入保底，池按目录世代隔离（TRAP-55）。
- 每次签发回执按实际入选累计曝光，同回执重复签发幂等（TRAP-56）。
- 目录发布/回滚后旧世代池冻结，旧回执因世代漂移失效（TRAP-35 联动）。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from craftfair.db_store import FairQuotaLedger
from craftfair.seed_loader import load_crf_baseline_seed
from craftfair.booth_catalog.service import CraftBoothCatalogService
from craftfair.exposure_ledger.guarantee_store import CRF_GUARANTEE_FLOOR, CraftBoothGuaranteeStore


def _crf_new_row(item_id: str, *, is_new: bool = True, window_end: str = "2027-06-01T00:00:00Z") -> dict:
    return {
        "item_id": item_id,
        "title": f"{item_id} 新锐手作展位",
        "zone": "新锐陶艺",
        "code": f"STALL-{item_id[-3:]}",
        "tags": ["独立柴烧陶器手作展位", "茶器", "新锐"],
        "base_metric": 180.0,
        "base_score": 0.8,
        "exposure_pos": 7,
        "is_new": is_new,
        "window_start": "2026-01-01T00:00:00Z",
        "window_end": window_end,
    }


class TestCraftBoothGuaranteeStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = FairQuotaLedger(Path(self._tmp.name) / "craftfair.sqlite3")
        load_crf_baseline_seed(self.store.connection)
        self.cat = CraftBoothCatalogService(self.store.connection)
        self.svc = CraftBoothGuaranteeStore(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_baseline_newcomers_register_with_floor(self) -> None:
        """基线目录中的新锐摊位进入保底池，带曝光下限且初始累计为零。"""
        pool = self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        newcomer_ids = {it.booth_id for it in self.cat.list_crf_items() if it.booth_is_new}
        self.assertEqual({e.booth_id for e in pool}, newcomer_ids)
        self.assertTrue(all(e.crf_floor == CRF_GUARANTEE_FLOOR for e in pool))
        self.assertTrue(all(e.crf_settled == 0 and e.crf_deficit == CRF_GUARANTEE_FLOOR for e in pool))
        self.assertFalse(any(e.crf_fulfilled for e in pool))

    def test_non_newcomers_never_enter_pool(self) -> None:
        """非新锐（资深）摊位即使入选也不进入保底池。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        pool_ids = {e.booth_id for e in self.svc.list_crf_pool(1)}
        self.assertNotIn("CRF-1901", pool_ids)  # 资深窑主
        self.assertNotIn("CRF-1902", pool_ids)

    def test_publish_rebuilds_isolated_generation_pool(self) -> None:
        """目录发布后新世代另起新池；旧池保留审计但不再被在线世代读取。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        self.cat.stage_crf_batch("b1", [_crf_new_row("CRF-2001")], "2026-12-02T11:00:00Z")
        edition = self.cat.publish_crf_batch("b1", 1, "2026-12-02T11:05:00Z")
        self.assertEqual(edition.crf_generation, 2)
        pool2 = self.svc.register_crf_generation_pool(2, self.cat.list_crf_items(), "2026-12-02T11:05:00Z")
        self.assertIn("CRF-2001", {e.booth_id for e in pool2})
        # 在线只读当前世代；世代 1 的旧池仍可审计回读。
        self.assertEqual({e.crf_cat_gen for e in self.svc.list_crf_pool(1)}, {1})
        self.assertEqual(len(self.svc.summarize_crf_pools()), 2)

    def test_settlement_counts_only_actual_selections(self) -> None:
        """对账只按回执内实际入选的摊位累计，未入选摊位不增曝光。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        res = self.svc.settle_crf_receipt("EXP-A", 1, ["CRF-1903", "CRF-1901"], "2026-12-02T10:00:00Z")
        # CRF-1901 非新锐、不在保底池，不计入保底对账。
        self.assertEqual(res.crf_settled_ids, ("CRF-1903",))
        self.assertFalse(res.crf_duplicate)
        settled = self.svc.read_crf_settled_map(1)
        self.assertEqual(settled, {"CRF-1903": 1})
        deficit = self.svc.read_crf_deficit_map(1)
        self.assertEqual(deficit["CRF-1903"], CRF_GUARANTEE_FLOOR - 1)

    def test_same_receipt_settlement_is_idempotent(self) -> None:
        """同回执重复签发不重复累计（配额按实际入选对账，杜绝虚增曝光）。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        first = self.svc.settle_crf_receipt("EXP-DUP", 1, ["CRF-1903", "CRF-1904"], "2026-12-02T10:00:00Z")
        second = self.svc.settle_crf_receipt("EXP-DUP", 1, ["CRF-1903", "CRF-1904"], "2026-12-02T10:00:00Z")
        self.assertEqual(len(first.crf_settled_ids), 2)
        self.assertTrue(second.crf_duplicate)
        self.assertEqual(second.crf_settled_ids, ())
        self.assertEqual(self.svc.read_crf_settled_map(1), {"CRF-1903": 1, "CRF-1904": 1})

    def test_distinct_receipts_accumulate_until_floor(self) -> None:
        """不同回执逐次累计，达到下限后缺口归零并标记达标。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        for k in range(CRF_GUARANTEE_FLOOR):
            self.svc.settle_crf_receipt(f"EXP-{k}", 1, ["CRF-1903"], f"2026-12-02T10:0{k}:00Z")
        entry = next(e for e in self.svc.list_crf_pool(1) if e.booth_id == "CRF-1903")
        self.assertEqual(entry.crf_settled, CRF_GUARANTEE_FLOOR)
        self.assertEqual(entry.crf_deficit, 0)
        self.assertTrue(entry.crf_fulfilled)
        self.assertNotIn("CRF-1903", self.svc.read_crf_deficit_map(1))

    def test_settlement_scoped_to_generation(self) -> None:
        """曝光对账按世代隔离：旧世代记账不影响新世代池。"""
        self.svc.register_crf_generation_pool(1, self.cat.list_crf_items(), "2026-12-01T00:00:00Z")
        self.svc.settle_crf_receipt("EXP-OLD", 1, ["CRF-1903"], "2026-12-02T10:00:00Z")
        self.cat.stage_crf_batch("b2", [_crf_new_row("CRF-2002")], "2026-12-02T11:00:00Z")
        self.cat.publish_crf_batch("b2", 1, "2026-12-02T11:05:00Z")
        self.svc.register_crf_generation_pool(2, self.cat.list_crf_items(), "2026-12-02T11:05:00Z")
        # 新世代的 CRF-1903 从零开始，旧世代累计不串账。
        entry_g2 = next(e for e in self.svc.list_crf_pool(2) if e.booth_id == "CRF-1903")
        self.assertEqual(entry_g2.crf_settled, 0)
        self.assertEqual(entry_g2.crf_deficit, CRF_GUARANTEE_FLOOR)
        self.assertEqual(self.svc.read_crf_settled_map(2), {})


if __name__ == "__main__":
    unittest.main()
