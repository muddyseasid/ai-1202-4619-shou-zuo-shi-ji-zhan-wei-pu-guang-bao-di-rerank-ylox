"""手作市集展位曝光保底重排 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_CRF_DB_REL = Path("data/craftfair_ledger.sqlite3")
CRF_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_crf_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 CRAFTFAIR_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("CRAFTFAIR_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_CRF_DB_REL


def _build_crf_schema_statements() -> Tuple[str, ...]:
    """构造手作市集展位曝光保底重排所需的 11 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS crf_edition_ledger (
            crf_domain_slot TEXT PRIMARY KEY,
            crf_generation INTEGER NOT NULL,
            crf_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_lexicon_rules (
            crf_rule_id TEXT PRIMARY KEY,
            crf_alias_src TEXT NOT NULL,
            crf_canon_dst TEXT NOT NULL,
            crf_rule_prio INTEGER NOT NULL,
            crf_equiv_grp TEXT NOT NULL,
            crf_eff_start TEXT NOT NULL,
            crf_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_active_booths (
            booth_id TEXT PRIMARY KEY,
            booth_title TEXT NOT NULL,
            craft_genre TEXT NOT NULL,
            booth_code TEXT NOT NULL,
            booth_tags_json TEXT NOT NULL,
            dwell_seconds REAL NOT NULL,
            crf_base_score REAL NOT NULL,
            booth_exp_pos INTEGER NOT NULL,
            booth_is_new INTEGER NOT NULL,
            crf_win_start TEXT NOT NULL,
            crf_win_end TEXT NOT NULL,
            booth_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_staged_booths (
            crf_batch_id TEXT NOT NULL,
            booth_id TEXT NOT NULL,
            crf_snapshot_json TEXT NOT NULL,
            crf_updated_at TEXT NOT NULL,
            PRIMARY KEY (crf_batch_id, booth_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_catalog_snapshots (
            crf_generation INTEGER PRIMARY KEY,
            crf_source_action TEXT NOT NULL,
            crf_updated_at TEXT NOT NULL,
            crf_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_restriction_rules (
            booth_id TEXT NOT NULL,
            crf_block_reason TEXT NOT NULL,
            crf_win_start TEXT NOT NULL,
            crf_win_end TEXT NOT NULL,
            crf_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (booth_id, crf_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_telemetry_feed (
            booth_id TEXT NOT NULL,
            crf_obs_val REAL NOT NULL,
            crf_obs_unit TEXT NOT NULL,
            crf_schema_ver TEXT NOT NULL,
            crf_sampled_at TEXT NOT NULL,
            crf_arrived_at TEXT NOT NULL,
            crf_exp_arm TEXT NOT NULL,
            crf_arm_impr INTEGER NOT NULL,
            crf_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_issued_receipts (
            crf_receipt_id TEXT PRIMARY KEY,
            crf_issued_at TEXT NOT NULL,
            crf_query_text TEXT NOT NULL,
            crf_outcome_code TEXT NOT NULL,
            crf_editions_json TEXT NOT NULL,
            crf_edition_digest TEXT NOT NULL,
            crf_result_ids_json TEXT NOT NULL,
            crf_feedback_cnt INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_coldstart_ledger (
            crf_cat_gen INTEGER NOT NULL,
            booth_id TEXT NOT NULL,
            crf_floor_exposures INTEGER NOT NULL,
            crf_registered_at TEXT NOT NULL,
            PRIMARY KEY (crf_cat_gen, booth_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_exposure_settlements (
            crf_receipt_id TEXT NOT NULL,
            crf_cat_gen INTEGER NOT NULL,
            booth_id TEXT NOT NULL,
            crf_settled_at TEXT NOT NULL,
            PRIMARY KEY (crf_receipt_id, booth_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS crf_runtime_state (
            crf_state_key TEXT PRIMARY KEY,
            crf_state_json TEXT NOT NULL,
            crf_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_crf_tel_item ON crf_telemetry_feed (booth_id, crf_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_crf_rest_item ON crf_restriction_rules (booth_id, crf_is_blocked)",
        "CREATE INDEX IF NOT EXISTS idx_crf_settle_gen ON crf_exposure_settlements (crf_cat_gen, booth_id)",
        "CREATE INDEX IF NOT EXISTS idx_crf_cold_gen ON crf_coldstart_ledger (crf_cat_gen)",
    )


class FairQuotaLedger:
    """管理手作市集展位曝光保底重排的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.crf_db_path = Path(db_path)
        self.crf_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._crf_conn: sqlite3.Connection = sqlite3.connect(
            str(self.crf_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._crf_conn.execute("PRAGMA journal_mode=WAL")
        self._crf_conn.execute("PRAGMA synchronous=NORMAL")
        self._crf_conn.execute("PRAGMA foreign_keys=ON")
        self._crf_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_crf_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._crf_conn

    def initialize_crf_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._crf_conn:
            for ddl_sql in _build_crf_schema_statements():
                self._crf_conn.execute(ddl_sql)
            for slot_name in CRF_EDITION_SLOTS:
                self._crf_conn.execute(
                    "INSERT OR IGNORE INTO crf_edition_ledger (crf_domain_slot, crf_generation, crf_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def fetch_crf_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "crf_lexicon_rules",
            "booths": "crf_active_booths",
            "staged_rows": "crf_staged_booths",
            "snapshots": "crf_catalog_snapshots",
            "restrictions": "crf_restriction_rules",
            "telemetry_points": "crf_telemetry_feed",
            "receipts": "crf_issued_receipts",
            "coldstart_guarantees": "crf_coldstart_ledger",
            "exposure_settlements": "crf_exposure_settlements",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._crf_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_crf_journal_mode(self) -> str:
        row = self._crf_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._crf_conn is not None:
            self._crf_conn.close()
