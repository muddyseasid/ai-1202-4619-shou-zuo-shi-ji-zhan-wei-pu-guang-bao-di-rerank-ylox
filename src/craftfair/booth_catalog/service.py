import json
import sqlite3
from typing import Any, Dict, List, Sequence

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem, CraftBoothEditionRecord, CraftBoothStageSummary
from craftfair.booth_catalog.stall_editions import (
    crf_deserialize_catalog,
    crf_serialize_catalog,
    crf_validate_stage_rows,
)


class CraftBoothCatalogConflictError(RuntimeError):
    pass


class CraftBoothCatalogService:
    def __init__(self, crf_conn: sqlite3.Connection) -> None:
        self._crf_conn = crf_conn

    def current_crf_cat_gen(self) -> int:
        crf_row = self._crf_conn.execute(
            "SELECT crf_generation FROM crf_edition_ledger WHERE crf_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(crf_row[0]) if crf_row else 1

    def list_crf_items(self) -> List[CraftBoothCatalogItem]:
        crf_rows = self._crf_conn.execute(
            "SELECT booth_id, booth_title, craft_genre, booth_code, booth_tags_json, dwell_seconds, "
            "crf_base_score, booth_exp_pos, booth_is_new, crf_win_start, crf_win_end, booth_meta_json "
            "FROM crf_active_booths ORDER BY booth_id ASC"
        ).fetchall()
        return [
            CraftBoothCatalogItem(
                booth_id=r[0],
                booth_title=r[1],
                craft_genre=r[2],
                booth_code=r[3],
                crf_tags=tuple(json.loads(r[4])),
                dwell_seconds=float(r[5]),
                crf_base_score=float(r[6]),
                booth_exp_pos=int(r[7]),
                booth_is_new=bool(r[8]),
                crf_win_start=r[9],
                crf_win_end=r[10],
                crf_meta=json.loads(r[11]),
            )
            for r in crf_rows
        ]

    def stage_crf_batch(self, crf_batch_id: str, crf_rows: Sequence[Dict[str, Any]], crf_at: str) -> CraftBoothStageSummary:
        crf_bid = crf_batch_id.strip()
        if not crf_bid:
            raise ValueError("CRF_EMPTY_BATCH_ID")
        crf_ok, crf_bad = crf_validate_stage_rows(crf_rows)
        with self._crf_conn:
            self._crf_conn.execute("DELETE FROM crf_staged_booths WHERE crf_batch_id = ?", (crf_bid,))
            for booth_stall in crf_ok:
                self._crf_conn.execute(
                    "INSERT INTO crf_staged_booths (crf_batch_id, booth_id, crf_snapshot_json, crf_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (crf_bid, booth_stall.booth_id, json.dumps(booth_stall.serialize_crf_item(), ensure_ascii=False), crf_at),
                )
        return CraftBoothStageSummary(crf_batch_id=crf_bid, crf_accepted_n=len(crf_ok), crf_rejected_rows=tuple(crf_bad))

    def _save_crf_snapshot(self, crf_gen: int, crf_act: str, crf_at: str) -> CraftBoothEditionRecord:
        crf_cur = self.list_crf_items()
        crf_blob = crf_serialize_catalog(crf_cur)
        self._crf_conn.execute(
            "INSERT OR REPLACE INTO crf_catalog_snapshots (crf_generation, crf_source_action, crf_updated_at, crf_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (crf_gen, crf_act, crf_at, crf_blob),
        )
        return CraftBoothEditionRecord(crf_generation=crf_gen, crf_item_n=len(crf_cur), crf_source_action=crf_act, crf_pub_at=crf_at)

    def _upsert_crf_row(self, booth_stall: CraftBoothCatalogItem) -> None:
        self._crf_conn.execute(
            "INSERT INTO crf_active_booths "
            "(booth_id, booth_title, craft_genre, booth_code, booth_tags_json, dwell_seconds, "
            "crf_base_score, booth_exp_pos, booth_is_new, crf_win_start, crf_win_end, booth_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(booth_id) DO UPDATE SET "
            "booth_title=excluded.booth_title, craft_genre=excluded.craft_genre, booth_code=excluded.booth_code, "
            "booth_tags_json=excluded.booth_tags_json, dwell_seconds=excluded.dwell_seconds, "
            "crf_base_score=excluded.crf_base_score, booth_exp_pos=excluded.booth_exp_pos, "
            "booth_is_new=excluded.booth_is_new, crf_win_start=excluded.crf_win_start, "
            "crf_win_end=excluded.crf_win_end, booth_meta_json=excluded.booth_meta_json",
            (
                booth_stall.booth_id,
                booth_stall.booth_title,
                booth_stall.craft_genre,
                booth_stall.booth_code,
                json.dumps(list(booth_stall.crf_tags), ensure_ascii=False),
                booth_stall.dwell_seconds,
                booth_stall.crf_base_score,
                booth_stall.booth_exp_pos,
                1 if booth_stall.booth_is_new else 0,
                booth_stall.crf_win_start,
                booth_stall.crf_win_end,
                json.dumps(booth_stall.crf_meta, ensure_ascii=False),
            ),
        )

    def publish_crf_batch(self, crf_batch_id: str, crf_exp_gen: int, crf_at: str) -> CraftBoothEditionRecord:
        crf_live = self.current_crf_cat_gen()
        if int(crf_exp_gen) != crf_live:
            raise CraftBoothCatalogConflictError(f"CRF_STALE_GENERATION: expected={crf_exp_gen} live={crf_live}")
        crf_staged = self._crf_conn.execute(
            "SELECT crf_snapshot_json FROM crf_staged_booths WHERE crf_batch_id = ? ORDER BY booth_id ASC",
            (crf_batch_id,),
        ).fetchall()
        if not crf_staged:
            raise ValueError(f"CRF_EMPTY_STAGE_BATCH: {crf_batch_id}")
        with self._crf_conn:
            crf_has = self._crf_conn.execute("SELECT 1 FROM crf_catalog_snapshots WHERE crf_generation = ?", (crf_live,)).fetchone()
            if crf_has is None:
                self._save_crf_snapshot(crf_live, "baseline", crf_at)
            for (crf_pstr,) in crf_staged:
                booth_stall = crf_deserialize_catalog("[" + crf_pstr + "]")[0]
                self._upsert_crf_row(booth_stall)
            self._crf_conn.execute("DELETE FROM crf_staged_booths WHERE crf_batch_id = ?", (crf_batch_id,))
            crf_next = crf_live + 1
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = ?, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_next, crf_at, "catalog"),
            )
            return self._save_crf_snapshot(crf_next, f"publish:{crf_batch_id}", crf_at)

    def restore_crf_generation(self, crf_target_gen: int, crf_exp_gen: int, crf_at: str) -> CraftBoothEditionRecord:
        crf_live = self.current_crf_cat_gen()
        if int(crf_exp_gen) != crf_live:
            raise CraftBoothCatalogConflictError(f"CRF_STALE_GENERATION: expected={crf_exp_gen} live={crf_live}")
        crf_snap = self._crf_conn.execute(
            "SELECT crf_snapshot_json FROM crf_catalog_snapshots WHERE crf_generation = ?",
            (int(crf_target_gen),),
        ).fetchone()
        if crf_snap is None:
            raise ValueError(f"CRF_UNKNOWN_SNAPSHOT: {crf_target_gen}")
        booth_stalls = crf_deserialize_catalog(crf_snap[0])
        with self._crf_conn:
            self._crf_conn.execute("DELETE FROM crf_active_booths")
            for booth_stall in booth_stalls:
                self._upsert_crf_row(booth_stall)
            crf_next = crf_live + 1
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = ?, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_next, crf_at, "catalog"),
            )
            return self._save_crf_snapshot(crf_next, f"restore:{crf_target_gen}", crf_at)
