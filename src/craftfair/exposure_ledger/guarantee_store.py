"""新锐摊位冷启动曝光保底池与按回执对账的持久化服务。

设计要点：
- 保底池按目录世代（crf_cat_gen）隔离：目录发布即把当期目录中的新锐摊位登记入池，
  回滚或再次发布产生新世代后另起新池，旧池不再参与在线排序，旧回执随之漂移失效。
- 曝光只在回执签发时按「实际入选」名单累计，同回执重复签发幂等，绝不重复计数。
"""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Sequence

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.exposure_ledger.contracts import (
    CraftBoothGuaranteeEntry,
    CraftBoothSettlementResult,
)

# 单个新锐摊位在当前目录世代内的冷启动曝光下限（按实际入选次数计）。
CRF_GUARANTEE_FLOOR = 3


class CraftBoothGuaranteeStore:
    """管理新锐摊位保底登记、按回执曝光对账与缺口读取。"""

    def __init__(self, crf_conn: sqlite3.Connection, crf_floor: int = CRF_GUARANTEE_FLOOR) -> None:
        self._crf_conn = crf_conn
        self._crf_floor = max(1, int(crf_floor))

    def register_crf_generation_pool(
        self,
        crf_cat_gen: int,
        booth_stalls: Sequence[CraftBoothCatalogItem],
        crf_at: str,
    ) -> List[CraftBoothGuaranteeEntry]:
        """目录发布/回滚落定后，把该世代目录中的新锐摊位整体登记为新保底池。

        同一世代重复登记采用整池替换语义，保证池内集合与当期在线目录严格一致；
        不同世代的池互不影响，旧池保留用于审计但不再参与排序。
        """
        crf_newcomers = [it for it in booth_stalls if it.booth_is_new]
        with self._crf_conn:
            self._crf_conn.execute(
                "DELETE FROM crf_coldstart_ledger WHERE crf_cat_gen = ?",
                (int(crf_cat_gen),),
            )
            for booth_stall in sorted(crf_newcomers, key=lambda it: it.booth_id):
                self._crf_conn.execute(
                    "INSERT INTO crf_coldstart_ledger "
                    "(crf_cat_gen, booth_id, crf_floor_exposures, crf_registered_at) "
                    "VALUES (?, ?, ?, ?)",
                    (int(crf_cat_gen), booth_stall.booth_id, self._crf_floor, crf_at),
                )
        return self.list_crf_pool(crf_cat_gen)

    def list_crf_pool(self, crf_cat_gen: int) -> List[CraftBoothGuaranteeEntry]:
        """读取指定目录世代的保底池，并 LEFT JOIN 对账表得到各摊位实际累计曝光。"""
        crf_rows = self._crf_conn.execute(
            "SELECT g.booth_id, g.crf_cat_gen, g.crf_floor_exposures, g.crf_registered_at, "
            "COALESCE((SELECT COUNT(1) FROM crf_exposure_settlements s "
            "WHERE s.crf_cat_gen = g.crf_cat_gen AND s.booth_id = g.booth_id), 0) AS crf_settled "
            "FROM crf_coldstart_ledger g WHERE g.crf_cat_gen = ? ORDER BY g.booth_id ASC",
            (int(crf_cat_gen),),
        ).fetchall()
        return [
            CraftBoothGuaranteeEntry(
                booth_id=str(r[0]),
                crf_cat_gen=int(r[1]),
                crf_floor=int(r[2]),
                crf_registered_at=str(r[3]),
                crf_settled=int(r[4]),
            )
            for r in crf_rows
        ]

    def read_crf_settled_map(self, crf_cat_gen: int) -> Dict[str, int]:
        """返回当前世代各摊位按回执对账后的实际入选累计曝光。"""
        crf_rows = self._crf_conn.execute(
            "SELECT booth_id, COUNT(1) FROM crf_exposure_settlements "
            "WHERE crf_cat_gen = ? GROUP BY booth_id",
            (int(crf_cat_gen),),
        ).fetchall()
        return {str(iid): int(cnt) for iid, cnt in crf_rows}

    def read_crf_deficit_map(self, crf_cat_gen: int) -> Dict[str, int]:
        """仅返回尚未达到曝光下限的新锐摊位及其缺口（缺口 > 0）。"""
        return {e.booth_id: e.crf_deficit for e in self.list_crf_pool(crf_cat_gen) if e.crf_deficit > 0}

    def settle_crf_receipt(
        self,
        crf_receipt_id: str,
        crf_cat_gen: int,
        crf_selected_ids: Sequence[str],
        crf_at: str,
    ) -> CraftBoothSettlementResult:
        """回执签发时按实际入选名单累计曝光；同回执重复签发整体幂等。

        只对保底池内的新锐摊位记账（非新锐或旧世代摊位不计入保底对账），
        已存在的 (receipt_id, booth_id) 组合通过 INSERT OR IGNORE 跳过。
        """
        crf_pool_ids = {e.booth_id for e in self.list_crf_pool(crf_cat_gen)}
        crf_targets = tuple(
            sorted({iid for iid in crf_selected_ids if iid in crf_pool_ids})
        )
        crf_dup_row = self._crf_conn.execute(
            "SELECT 1 FROM crf_exposure_settlements WHERE crf_receipt_id = ? LIMIT 1",
            (crf_receipt_id,),
        ).fetchone()
        crf_duplicate = crf_dup_row is not None
        crf_inserted: List[str] = []
        with self._crf_conn:
            for crf_iid in crf_targets:
                cur = self._crf_conn.execute(
                    "INSERT OR IGNORE INTO crf_exposure_settlements "
                    "(crf_receipt_id, crf_cat_gen, booth_id, crf_settled_at) VALUES (?, ?, ?, ?)",
                    (crf_receipt_id, int(crf_cat_gen), crf_iid, crf_at),
                )
                if cur.rowcount and cur.rowcount > 0:
                    crf_inserted.append(crf_iid)
        return CraftBoothSettlementResult(
            crf_receipt_id=crf_receipt_id,
            crf_cat_gen=int(crf_cat_gen),
            crf_settled_ids=tuple(crf_inserted),
            crf_duplicate=crf_duplicate,
        )

    def summarize_crf_pools(self) -> List[Dict[str, Any]]:
        """跨世代汇总保底池状态，供健康检查与运维巡检使用。"""
        crf_rows = self._crf_conn.execute(
            "SELECT g.crf_cat_gen, COUNT(1), "
            "SUM(CASE WHEN g.crf_floor_exposures <= COALESCE("
            "(SELECT COUNT(1) FROM crf_exposure_settlements s "
            "WHERE s.crf_cat_gen = g.crf_cat_gen AND s.booth_id = g.booth_id), 0) THEN 1 ELSE 0 END) "
            "FROM crf_coldstart_ledger g GROUP BY g.crf_cat_gen ORDER BY g.crf_cat_gen"
        ).fetchall()
        return [
            {
                "catalog_generation": int(r[0]),
                "guaranteed_booths": int(r[1]),
                "fulfilled_booths": int(r[2] or 0),
            }
            for r in crf_rows
        ]
