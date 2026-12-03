import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.permit_status_gate.contracts import (
    CraftBoothAccessGrant,
    CraftBoothRestrictionRule,
    CraftBoothVisibilitySnapshot,
)
from craftfair.permit_status_gate.license_guard import crf_evaluate_visibility


class CraftBoothRestrictionService:
    def __init__(self, crf_conn: sqlite3.Connection) -> None:
        self._crf_conn = crf_conn

    def current_crf_rest_gen(self) -> int:
        crf_row = self._crf_conn.execute(
            "SELECT crf_generation FROM crf_edition_ledger WHERE crf_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(crf_row[0]) if crf_row else 1

    def list_crf_restrictions(self) -> List[CraftBoothRestrictionRule]:
        crf_rows = self._crf_conn.execute(
            "SELECT booth_id, crf_block_reason, crf_win_start, crf_win_end, crf_is_blocked "
            "FROM crf_restriction_rules ORDER BY booth_id ASC, crf_win_start ASC"
        ).fetchall()
        return [
            CraftBoothRestrictionRule(
                booth_id=r[0],
                crf_block_reason=r[1],
                crf_win_start=r[2],
                crf_win_end=r[3],
                crf_is_blocked=bool(r[4]),
            )
            for r in crf_rows
        ]

    def set_crf_restriction(self, crf_payload: Dict[str, Any], crf_at: str) -> Dict[str, Any]:
        crf_tid = str(crf_payload.get("booth_id", crf_payload.get("item_id", ""))).strip()
        crf_rc = str(crf_payload.get("reason", crf_payload.get("reason_code", "CRF_MANUAL_HOLD"))).strip()
        crf_ws = str(crf_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        crf_we = str(crf_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        crf_sp = bool(crf_payload.get("suspended", True))
        if not crf_tid or crf_we <= crf_ws:
            raise ValueError("CRF_INVALID_RESTRICTION")
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_restriction_rules (booth_id, crf_block_reason, crf_win_start, crf_win_end, crf_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(booth_id, crf_win_start) DO UPDATE SET "
                "crf_block_reason=excluded.crf_block_reason, crf_win_end=excluded.crf_win_end, crf_is_blocked=excluded.crf_is_blocked",
                (crf_tid, crf_rc, crf_ws, crf_we, 1 if crf_sp else 0),
            )
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = crf_generation + 1, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_at, "restriction"),
            )
        return {"booth_id": crf_tid, "suspended": crf_sp, "restriction_generation": self.current_crf_rest_gen()}

    def upsert_crf_grant(self, crf_payload: Dict[str, Any], crf_at: str) -> Dict[str, Any]:
        crf_uid = str(crf_payload.get("user_id", "")).strip()
        crf_ten = str(crf_payload.get("tenant", "")).strip()
        crf_rol = str(crf_payload.get("role", "")).strip()
        crf_ws = str(crf_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        crf_we = str(crf_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        crf_rev = bool(crf_payload.get("revoked", False))
        if not crf_uid or crf_we <= crf_ws:
            raise ValueError("CRF_INVALID_GRANT")
        crf_k = f"crf_grant:{crf_uid}"
        crf_doc = json.dumps(
            {"user_id": crf_uid, "tenant": crf_ten, "role": crf_rol, "win_start": crf_ws, "win_end": crf_we, "revoked": crf_rev},
            ensure_ascii=False,
        )
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(crf_state_key) DO UPDATE SET crf_state_json=excluded.crf_state_json, crf_updated_at=excluded.crf_updated_at",
                (crf_k, crf_doc, crf_at),
            )
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = crf_generation + 1, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_at, "restriction"),
            )
        return {"user_id": crf_uid, "revoked": crf_rev, "restriction_generation": self.current_crf_rest_gen()}

    def get_crf_grant(self, crf_uid: Optional[str]) -> Optional[CraftBoothAccessGrant]:
        if not crf_uid:
            return None
        crf_row = self._crf_conn.execute(
            "SELECT crf_state_json FROM crf_runtime_state WHERE crf_state_key = ?",
            (f"crf_grant:{crf_uid}",),
        ).fetchone()
        if crf_row is None:
            return None
        crf_d = json.loads(crf_row[0])
        return CraftBoothAccessGrant(
            crf_user_id=str(crf_d["user_id"]),
            crf_tenant=str(crf_d["tenant"]),
            crf_role=str(crf_d["role"]),
            crf_win_start=str(crf_d["win_start"]),
            crf_win_end=str(crf_d["win_end"]),
            crf_revoked=bool(crf_d["revoked"]),
        )

    def evaluate_crf_items(
        self,
        booth_stalls: Sequence[CraftBoothCatalogItem],
        crf_at: str,
        crf_uid: Optional[str] = None,
    ) -> CraftBoothVisibilitySnapshot:
        crf_gr = self.get_crf_grant(crf_uid)
        crf_vids, crf_blk, crf_am, crf_mr = crf_evaluate_visibility(
            booth_stalls, self.list_crf_restrictions(), crf_at, crf_grant=crf_gr
        )
        return CraftBoothVisibilitySnapshot(
            crf_rest_gen=self.current_crf_rest_gen(),
            crf_visible_ids=tuple(crf_vids),
            crf_blocked=tuple(crf_blk),
            crf_all_masked=crf_am,
            crf_mask_reason=crf_mr,
        )
