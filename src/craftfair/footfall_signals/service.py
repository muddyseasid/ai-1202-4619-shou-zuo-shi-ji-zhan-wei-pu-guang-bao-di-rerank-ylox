import sqlite3
from typing import Any, Dict, List, Sequence

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.footfall_signals.contracts import CraftBoothSignalBundle, CraftBoothTelemetryPoint
from craftfair.footfall_signals.dwell_feed import (
    crf_compute_srm_guardrail,
    crf_convert_to_canonical_unit,
    crf_resolve_point_in_time_signals,
)


class CraftBoothTelemetryService:
    def __init__(self, crf_conn: sqlite3.Connection) -> None:
        self._crf_conn = crf_conn

    def current_crf_tel_gen(self) -> int:
        crf_row = self._crf_conn.execute(
            "SELECT crf_generation FROM crf_edition_ledger WHERE crf_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(crf_row[0]) if crf_row else 1

    def active_crf_schema(self) -> str:
        crf_row = self._crf_conn.execute(
            "SELECT crf_state_json FROM crf_runtime_state WHERE crf_state_key = ?",
            ("crf_telemetry_schema",),
        ).fetchone()
        return str(crf_row[0]) if crf_row else "v2"

    def list_crf_points(self) -> List[CraftBoothTelemetryPoint]:
        crf_rows = self._crf_conn.execute(
            "SELECT booth_id, crf_obs_val, crf_obs_unit, crf_schema_ver, crf_sampled_at, crf_arrived_at, crf_exp_arm, crf_arm_impr, crf_arm_fail "
            "FROM crf_telemetry_feed ORDER BY crf_sampled_at ASC, crf_arrived_at ASC"
        ).fetchall()
        return [
            CraftBoothTelemetryPoint(
                booth_id=r[0],
                crf_obs_val=float(r[1]),
                crf_obs_unit=r[2],
                crf_schema_ver=r[3],
                crf_sampled_at=r[4],
                crf_arrived_at=r[5],
                crf_exp_arm=r[6],
                crf_arm_impr=int(r[7]),
                crf_arm_fail=int(r[8]),
            )
            for r in crf_rows
        ]

    def ingest_crf_point(self, crf_payload: Dict[str, Any], crf_at: str) -> Dict[str, Any]:
        crf_tid = str(crf_payload.get("booth_id", crf_payload.get("item_id", ""))).strip()
        crf_u = str(crf_payload.get("unit", "sec")).strip()
        crf_sv = str(crf_payload.get("schema_ver", "v2")).strip()
        crf_sa = str(crf_payload.get("sampled_at", crf_at)).strip()
        crf_ia = str(crf_payload.get("ingested_at", crf_at)).strip()
        crf_rv = float(crf_payload.get("value", crf_payload.get("raw_value", 0.0)))
        crf_cv, crf_cu = crf_convert_to_canonical_unit(crf_rv, crf_u)
        crf_arm = str(crf_payload.get("arm", "")).strip()
        crf_exp = int(crf_payload.get("exposures", 0))
        crf_fl = int(crf_payload.get("failures", 0))
        if not crf_tid:
            raise ValueError("CRF_MISSING_TELEMETRY_ID")
        with self._crf_conn:
            self._crf_conn.execute(
                "INSERT INTO crf_telemetry_feed "
                "(booth_id, crf_obs_val, crf_obs_unit, crf_schema_ver, crf_sampled_at, crf_arrived_at, crf_exp_arm, crf_arm_impr, crf_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (crf_tid, crf_rv, crf_u, crf_sv, crf_sa, crf_ia, crf_arm, crf_exp, crf_fl),
            )
            self._crf_conn.execute(
                "INSERT INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(crf_state_key) DO UPDATE SET crf_state_json=excluded.crf_state_json, crf_updated_at=excluded.crf_updated_at",
                ("crf_telemetry_schema", crf_sv, crf_at),
            )
            self._crf_conn.execute(
                "UPDATE crf_edition_ledger SET crf_generation = crf_generation + 1, crf_updated_at = ? WHERE crf_domain_slot = ?",
                (crf_at, "telemetry"),
            )
        return {
            "booth_id": crf_tid,
            "canonical_value": crf_cv,
            "canonical_unit": crf_cu,
            "schema_ver": crf_sv,
            "telemetry_generation": self.current_crf_tel_gen(),
        }

    def resolve_crf_bundle(self, booth_stalls: Sequence[CraftBoothCatalogItem], crf_at: str) -> CraftBoothSignalBundle:
        crf_readings = self.list_crf_points()
        crf_res = crf_resolve_point_in_time_signals(booth_stalls, crf_readings, crf_at)
        crf_grd = crf_compute_srm_guardrail(crf_readings, crf_at)
        return CraftBoothSignalBundle(
            crf_tel_gen=self.current_crf_tel_gen(),
            crf_active_schema=self.active_crf_schema(),
            crf_signals=crf_res,
            crf_guardrail=crf_grd,
        )
