import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from craftfair.fair_query.contracts import CraftBoothParsedQuery
from craftfair.permit_status_gate.contracts import CraftBoothVisibilitySnapshot
from craftfair.quota_scheduler.contracts import CraftBoothRankingPlan
from craftfair.exposure_ledger.contracts import CraftBoothEditionVector, CraftBoothReceiptCheck, ExposureReceipt
from craftfair.exposure_ledger.guarantee_store import CraftBoothGuaranteeStore
from craftfair.exposure_ledger.lineup_audit import (
    crf_atomic_write_json,
    crf_build_receipt_id,
    crf_compare_editions,
    crf_compute_edition_digest,
)


class CraftBoothStaleReceiptError(RuntimeError):
    def __init__(self, crf_chk: CraftBoothReceiptCheck) -> None:
        super().__init__(crf_chk.crf_block_reason)
        self.crf_check = crf_chk


class CraftBoothAuditService:
    def __init__(self, crf_conn: sqlite3.Connection) -> None:
        self._crf_conn = crf_conn
        self._crf_guarantee = CraftBoothGuaranteeStore(crf_conn)

    def read_crf_editions(self) -> CraftBoothEditionVector:
        crf_rows = self._crf_conn.execute("SELECT crf_domain_slot, crf_generation FROM crf_edition_ledger").fetchall()
        crf_vals = {str(sl): int(gn) for sl, gn in crf_rows}
        return CraftBoothEditionVector(
            crf_lex_g=crf_vals.get("lexicon", 1),
            crf_cat_g=crf_vals.get("catalog", 1),
            crf_res_g=crf_vals.get("restriction", 1),
            crf_tel_g=crf_vals.get("telemetry", 1),
        )

    def issue_crf_receipt(
        self,
        crf_parsed: CraftBoothParsedQuery,
        crf_vis: CraftBoothVisibilitySnapshot,
        crf_plan: CraftBoothRankingPlan,
        crf_cat_gen: int,
        crf_tel_gen: int,
        crf_at: str,
        crf_export: Optional[Path] = None,
    ) -> ExposureReceipt:
        crf_editions = CraftBoothEditionVector(
            crf_lex_g=crf_parsed.crf_lex_gen,
            crf_cat_g=crf_cat_gen,
            crf_res_g=crf_vis.crf_rest_gen,
            crf_tel_g=crf_tel_gen,
        )
        crf_iids = tuple(e.booth_id for e in crf_plan.crf_entries)
        crf_dig = crf_compute_edition_digest(crf_editions, crf_iids, crf_plan.crf_outcome_code)
        crf_rid = crf_build_receipt_id(crf_at, crf_parsed.booth_query, crf_dig)
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT OR REPLACE INTO crf_issued_receipts "
                "(crf_receipt_id, crf_issued_at, crf_query_text, crf_outcome_code, crf_editions_json, crf_edition_digest, crf_result_ids_json, crf_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT crf_feedback_cnt FROM crf_issued_receipts WHERE crf_receipt_id = ?), 0))",
                (
                    crf_rid,
                    crf_at,
                    crf_parsed.booth_query,
                    crf_plan.crf_outcome_code,
                    json.dumps(crf_editions.serialize_crf_editions(), sort_keys=True),
                    crf_dig,
                    json.dumps(list(crf_iids), ensure_ascii=False),
                    crf_rid,
                ),
            )
            # 回执签发即按实际入选名单对账；同回执重复签发幂等，不重复累计曝光。
            crf_settle = self._crf_guarantee.settle_crf_receipt(crf_rid, crf_cat_gen, crf_iids, crf_at)
        crf_slip = ExposureReceipt(
            crf_receipt_id=crf_rid,
            crf_issued_at=crf_at,
            crf_query_text=crf_parsed.booth_query,
            crf_outcome_code=crf_plan.crf_outcome_code,
            crf_editions=crf_editions,
            crf_edition_digest=crf_dig,
            crf_item_ids=crf_iids,
            crf_feedback_cnt=0,
            crf_settled_ids=crf_settle.crf_settled_ids,
            crf_settlement_duplicate=crf_settle.crf_duplicate,
        )
        if crf_export is not None:
            crf_atomic_write_json(crf_export, crf_slip.serialize_crf_receipt())
        return crf_slip

    def load_crf_receipt(self, crf_receipt_id: str) -> Optional[ExposureReceipt]:
        crf_row = self._crf_conn.execute(
            "SELECT crf_receipt_id, crf_issued_at, crf_query_text, crf_outcome_code, crf_editions_json, crf_edition_digest, crf_result_ids_json, crf_feedback_cnt "
            "FROM crf_issued_receipts WHERE crf_receipt_id = ?",
            (crf_receipt_id,),
        ).fetchone()
        if crf_row is None:
            return None
        crf_ed = json.loads(crf_row[4])
        crf_settle_rows = self._crf_conn.execute(
            "SELECT booth_id FROM crf_exposure_settlements WHERE crf_receipt_id = ? ORDER BY booth_id ASC",
            (crf_receipt_id,),
        ).fetchall()
        crf_settled = tuple(str(r[0]) for r in crf_settle_rows)
        return ExposureReceipt(
            crf_receipt_id=crf_row[0],
            crf_issued_at=crf_row[1],
            crf_query_text=crf_row[2],
            crf_outcome_code=crf_row[3],
            crf_editions=CraftBoothEditionVector(
                crf_lex_g=int(crf_ed["lexicon"]),
                crf_cat_g=int(crf_ed["catalog"]),
                crf_res_g=int(crf_ed["restriction"]),
                crf_tel_g=int(crf_ed["telemetry"]),
            ),
            crf_edition_digest=crf_row[5],
            crf_item_ids=tuple(json.loads(crf_row[6])),
            crf_feedback_cnt=int(crf_row[7]),
            crf_settled_ids=crf_settled,
        )

    def verify_crf_receipt(self, crf_receipt_id: str) -> CraftBoothReceiptCheck:
        crf_slip = self.load_crf_receipt(crf_receipt_id)
        if crf_slip is None:
            return CraftBoothReceiptCheck(crf_receipt_id=crf_receipt_id, crf_valid=False, crf_block_reason="CRF_RECEIPT_NOT_FOUND")
        crf_live = self.read_crf_editions()
        return crf_compare_editions(crf_receipt_id, crf_slip.crf_editions, crf_live)

    def submit_crf_feedback(self, crf_receipt_id: str, crf_note: str, crf_at: str) -> Dict[str, Any]:
        crf_chk = self.verify_crf_receipt(crf_receipt_id)
        if not crf_chk.crf_valid:
            raise CraftBoothStaleReceiptError(crf_chk)
        with self._crf_conn:
            self._crf_conn.execute(
                "UPDATE crf_issued_receipts SET crf_feedback_cnt = crf_feedback_cnt + 1 WHERE crf_receipt_id = ?",
                (crf_receipt_id,),
            )
            self._crf_conn.execute(
                "INSERT INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(crf_state_key) DO UPDATE SET crf_state_json=excluded.crf_state_json, crf_updated_at=excluded.crf_updated_at",
                (f"crf_fb:{crf_receipt_id}", json.dumps({"note": crf_note, "at": crf_at}, ensure_ascii=False), crf_at),
            )
        crf_upd = self.load_crf_receipt(crf_receipt_id)
        return {
            "receipt_id": crf_receipt_id,
            "accepted": True,
            "feedback_count": crf_upd.crf_feedback_cnt if crf_upd else 1,
            "live_editions": crf_chk.crf_live_ed,
        }
