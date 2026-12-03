"""M6 新锐冷启动保底重排行为单元测试（覆盖 TRAP-57 / TRAP-58）。

验证：
- 保底预留槽受单次 cap 与 limit 双重约束，名单不超限、无重复。
- 保底不挤掉最贴合查询的摊位（相关度通道保留前排名额）。
- 临近闭市自动把保底 cap 从 1 提到 2，闭市后回落。
- 概率在最终入选集合内重归一化，和为 1。
"""

from __future__ import annotations

import unittest
from typing import List

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.booth_recall.contracts import CraftBoothRecallHit
from craftfair.footfall_signals.contracts import CraftBoothResolvedSignal
from craftfair.quota_scheduler.tail_guarantee import (
    CRF_GUARANTEE_CLOSING_SLOT_CAP,
    CRF_GUARANTEE_SLOT_CAP,
    crf_is_near_closing,
    crf_select_entries,
)


def _booth(booth_id: str, *, is_new: bool = False, score: float = 0.8, window_end: str = "2027-06-01T00:00:00Z") -> CraftBoothCatalogItem:
    return CraftBoothCatalogItem(
        booth_id=booth_id,
        booth_title=f"{booth_id} 摊位",
        craft_genre="陶艺区",
        booth_code=f"STALL-{booth_id[-3:]}",
        crf_tags=("茶器", "手作"),
        dwell_seconds=200.0,
        crf_base_score=score,
        booth_exp_pos=5,
        booth_is_new=is_new,
        crf_win_start="2026-01-01T00:00:00Z",
        crf_win_end=window_end,
    )


def _hit(booth_id: str, rrf: float) -> CraftBoothRecallHit:
    return CraftBoothRecallHit(
        booth_id=booth_id,
        crf_bm25=rrf * 10.0,
        crf_sec_raw=0.5,
        crf_rrf=rrf,
        crf_ips=1.0,
        crf_matched=("茶器",),
        crf_ch_note="crf_rrf",
    )


def _sig(booth_id: str) -> CraftBoothResolvedSignal:
    return CraftBoothResolvedSignal(
        booth_id=booth_id,
        crf_canon_val=200.0,
        crf_obs_unit="sec",
        crf_zscore=0.0,
        crf_src_kind="crf_observed",
        crf_schema_ver="v2",
    )


class TestColdStartGuaranteeRanking(unittest.TestCase):
    def _build(self, booths: List[CraftBoothCatalogItem], rrfs: List[float]):
        imap = {b.booth_id: b for b in booths}
        smap = {b.booth_id: _sig(b.booth_id) for b in booths}
        hits = tuple(_hit(b.booth_id, r) for b, r in zip(booths, rrfs))
        return imap, smap, hits

    def test_guarantee_respects_limit_and_no_duplicates(self) -> None:
        """TRAP-57: 名单长度不超过单次上限，且无重复摊位。"""
        booths = [_booth("B1", score=0.95), _booth("N1", is_new=True), _booth("N2", is_new=True), _booth("N3", is_new=True)]
        imap, smap, hits = self._build(booths, [0.9, 0.4, 0.3, 0.2])
        deficit = {"N1": 3, "N2": 3, "N3": 3}
        entries, quotas, meta = crf_select_entries(hits, imap, smap, crf_limit=2, crf_deficit_map=deficit)
        self.assertLessEqual(len(entries), 2)
        ids = [e.booth_id for e in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sum(quotas.values()), len(entries))

    def test_guarantee_keeps_most_relevant_in_lineup(self) -> None:
        """保底摊位补位时，最贴合查询的高相关摊位仍然保留在名单里。"""
        booths = [_booth("B1", score=0.97), _booth("B2", score=0.93), _booth("N1", is_new=True, score=0.7)]
        imap, smap, hits = self._build(booths, [0.95, 0.85, 0.25])
        entries, _, meta = crf_select_entries(hits, imap, smap, crf_limit=2, crf_deficit_map={"N1": 3})
        ids = [e.booth_id for e in entries]
        self.assertIn("B1", ids)  # 最贴合摊位不被挤掉
        self.assertIn("N1", ids)  # 缺口新锐拿到保底槽
        self.assertEqual(meta["mode"], "CRF_GUARANTEE_ACTIVE")
        self.assertEqual(meta["guaranteed_booth_ids"], ["N1"])
        reserve = next(e for e in entries if e.booth_id == "N1")
        self.assertEqual(reserve.crf_dec_reason, "CRF_COLDSTART_RESERVE")

    def test_normal_mode_cap_is_one(self) -> None:
        """普通时段单次最多预留 1 个保底槽，即使多个摊位同时欠曝光。"""
        booths = [_booth("B1", score=0.95), _booth("N1", is_new=True), _booth("N2", is_new=True), _booth("N3", is_new=True)]
        imap, smap, hits = self._build(booths, [0.9, 0.4, 0.35, 0.3])
        entries, _, meta = crf_select_entries(
            hits, imap, smap, crf_limit=4, crf_deficit_map={"N1": 3, "N2": 3, "N3": 3},
            crf_at="2026-12-02T10:00:00Z",
        )
        self.assertEqual(meta["slot_cap"], CRF_GUARANTEE_SLOT_CAP)
        self.assertLessEqual(len(meta["guaranteed_booth_ids"]), 1)

    def test_near_closing_lifts_cap_to_two(self) -> None:
        """TRAP-58: 距出摊窗口结束进入闭市倒计时，保底 cap 提升到 2。"""
        closing_end = "2026-12-02T12:00:00Z"
        booths = [
            _booth("B1", score=0.95),
            _booth("N1", is_new=True, window_end=closing_end),
            _booth("N2", is_new=True, window_end=closing_end),
            _booth("N3", is_new=True, window_end=closing_end),
        ]
        imap, smap, hits = self._build(booths, [0.9, 0.4, 0.35, 0.3])
        deficit = {"N1": 3, "N2": 3, "N3": 3}
        self.assertTrue(crf_is_near_closing(booths, list(deficit), "2026-12-02T11:30:00Z"))
        entries, _, meta = crf_select_entries(
            hits, imap, smap, crf_limit=4, crf_deficit_map=deficit,
            crf_at="2026-12-02T11:30:00Z",
        )
        self.assertTrue(meta["near_closing"])
        self.assertEqual(meta["slot_cap"], CRF_GUARANTEE_CLOSING_SLOT_CAP)
        self.assertLessEqual(len(meta["guaranteed_booth_ids"]), 2)

    def test_after_window_close_cap_returns_to_one(self) -> None:
        """窗口已过不再视为临近闭市，cap 回落到普通档。"""
        closing_end = "2026-12-02T12:00:00Z"
        booths = [_booth("B1", score=0.95), _booth("N1", is_new=True, window_end=closing_end)]
        imap, smap, hits = self._build(booths, [0.9, 0.4])
        entries, _, meta = crf_select_entries(
            hits, imap, smap, crf_limit=2, crf_deficit_map={"N1": 3},
            crf_at="2026-12-02T12:30:00Z",
        )
        self.assertFalse(meta["near_closing"])
        self.assertEqual(meta["slot_cap"], CRF_GUARANTEE_SLOT_CAP)

    def test_no_deficit_means_guarantee_inactive(self) -> None:
        """所有新锐已达下限时保底不介入，名单按相关度产出。"""
        booths = [_booth("B1", score=0.95), _booth("N1", is_new=True)]
        imap, smap, hits = self._build(booths, [0.9, 0.4])
        entries, _, meta = crf_select_entries(hits, imap, smap, crf_limit=2, crf_deficit_map={})
        self.assertEqual(meta["mode"], "CRF_GUARANTEE_INACTIVE")
        self.assertEqual(meta["guaranteed_booth_ids"], [])

    def test_probabilities_renormalize_to_one(self) -> None:
        """最终入选集合内校准概率重归一化，和为 1 且取值落在 [0,1]。"""
        booths = [_booth("B1", score=0.95), _booth("B2", score=0.9), _booth("N1", is_new=True, score=0.7)]
        imap, smap, hits = self._build(booths, [0.95, 0.8, 0.3])
        entries, _, _ = crf_select_entries(hits, imap, smap, crf_limit=2, crf_deficit_map={"N1": 3})
        self.assertAlmostEqual(sum(e.crf_prob for e in entries), 1.0, places=6)
        self.assertTrue(all(0.0 <= e.crf_prob <= 1.0 for e in entries))

    def test_largest_deficit_prioritized_tie_broken_by_relevance(self) -> None:
        """缺口更大的摊位优先获保底；同缺口按相关度择优。"""
        booths = [_booth("B1", score=0.95), _booth("N1", is_new=True, score=0.8), _booth("N2", is_new=True, score=0.7)]
        imap, smap, hits = self._build(booths, [0.9, 0.5, 0.45])
        _, _, meta = crf_select_entries(
            hits, imap, smap, crf_limit=2, crf_deficit_map={"N1": 1, "N2": 3},
        )
        self.assertEqual(meta["guaranteed_booth_ids"], ["N2"])


if __name__ == "__main__":
    unittest.main()
