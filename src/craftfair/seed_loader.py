"""手作市集展位曝光保底重排基线样例数据与脏场景数据装载器。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_CRF_SEED_REL = Path("sample_data/baseline_seed.json")
DEFAULT_CRF_DIRTY_REL = Path("sample_data/dirty_scenario.json")


def locate_crf_asset(rel_path: Path) -> Path:
    """从当前工作目录或包上级目录定位样例 JSON 文件。"""
    if rel_path.is_file():
        return rel_path
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / rel_path
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"CRF_ASSET_NOT_FOUND:{rel_path}")


def load_crf_dirty_bundle(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取脏数据演练包（含脏查询、零结果查询与含坏行的暂存批次）。"""
    target = Path(path) if path is not None else locate_crf_asset(DEFAULT_CRF_DIRTY_REL)
    return json.loads(target.read_text(encoding="utf-8"))


def _seed_crf_is_populated(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(1) FROM crf_active_booths").fetchone()
    return bool(row and int(row[0]) > 0)


def load_crf_baseline_seed(
    conn: sqlite3.Connection,
    seed_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """幂等装载手作市集展位曝光保底重排基线词典、主目录、限制项、授权与遥测读数。"""
    if _seed_crf_is_populated(conn) and not force:
        cat_cnt = int(conn.execute("SELECT COUNT(1) FROM crf_active_booths").fetchone()[0])
        return {"seeded": False, "reason": "already_populated", "booths_count": cat_cnt}

    target = Path(seed_path) if seed_path is not None else locate_crf_asset(DEFAULT_CRF_SEED_REL)
    payload = json.loads(target.read_text(encoding="utf-8"))
    init_at = str(payload.get("seeded_at", "2026-12-01T00:00:00Z"))

    with conn:
        if force:
            for tbl in (
                "crf_lexicon_rules",
                "crf_active_booths",
                "crf_staged_booths",
                "crf_catalog_snapshots",
                "crf_restriction_rules",
                "crf_telemetry_feed",
                "crf_issued_receipts",
                "crf_coldstart_ledger",
                "crf_exposure_settlements",
                "crf_runtime_state",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            for slot in ("lexicon", "catalog", "restriction", "telemetry"):
                conn.execute(
                    "INSERT OR REPLACE INTO crf_edition_ledger (crf_domain_slot, crf_generation, crf_updated_at) VALUES (?, ?, ?)",
                    (slot, 1, init_at),
                )

        for rule in payload.get("lexicon", []):
            conn.execute(
                "INSERT OR REPLACE INTO crf_lexicon_rules "
                "(crf_rule_id, crf_alias_src, crf_canon_dst, crf_rule_prio, crf_equiv_grp, crf_eff_start, crf_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(rule["rule_id"]),
                    str(rule["source"]),
                    str(rule["canonical"]),
                    int(rule.get("priority", 10)),
                    str(rule.get("equiv_group", "")),
                    str(rule.get("eff_start", "2026-01-01T00:00:00Z")),
                    str(rule.get("eff_end", "2027-01-01T00:00:00Z")),
                ),
            )

        snapshot_items = []
        for row in payload.get("items", []):
            extra = dict(row.get("extra_meta", {}))
            tags = list(row.get("tags", []))
            conn.execute(
                "INSERT OR REPLACE INTO crf_active_booths "
                "(booth_id, booth_title, craft_genre, booth_code, booth_tags_json, dwell_seconds, "
                "crf_base_score, booth_exp_pos, booth_is_new, crf_win_start, crf_win_end, booth_meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(row["item_id"]),
                    str(row["title"]),
                    str(row["zone"]),
                    str(row["code"]),
                    json.dumps(tags, ensure_ascii=False),
                    float(row["base_metric"]),
                    float(row["base_score"]),
                    int(row.get("exposure_pos", 1)),
                    1 if row.get("is_new", False) else 0,
                    str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    json.dumps(extra, ensure_ascii=False),
                ),
            )
            snapshot_items.append(
                {
                    "booth_id": str(row["item_id"]),
                    "title": str(row["title"]),
                    "craft_genre": str(row["zone"]),
                    "spec_code": str(row["code"]),
                    "tags": tags,
                    "dwell_seconds": float(row["base_metric"]),
                    "crf_base_score": float(row["base_score"]),
                    "exposure_pos": int(row.get("exposure_pos", 1)),
                    "is_new": bool(row.get("is_new", False)),
                    "window_start": str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    "window_end": str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    "extra_meta": extra,
                }
            )

        conn.execute(
            "INSERT OR REPLACE INTO crf_catalog_snapshots (crf_generation, crf_source_action, crf_updated_at, crf_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (1, "seed_baseline", init_at, json.dumps(snapshot_items, ensure_ascii=False)),
        )

        for rest in payload.get("restrictions", []):
            conn.execute(
                "INSERT OR REPLACE INTO crf_restriction_rules "
                "(booth_id, crf_block_reason, crf_win_start, crf_win_end, crf_is_blocked) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    str(rest["item_id"]),
                    str(rest.get("reason", "CRF_HOLD")),
                    str(rest.get("win_start", "2026-01-01T00:00:00Z")),
                    str(rest.get("win_end", "2027-01-01T00:00:00Z")),
                    1 if rest.get("suspended", True) else 0,
                ),
            )

        for grant in payload.get("grants", []):
            uid = str(grant["user_id"]).strip()
            if uid:
                conn.execute(
                    "INSERT OR REPLACE INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) "
                    "VALUES (?, ?, ?)",
                    (f"crf_grant:{uid}", json.dumps(grant, ensure_ascii=False), init_at),
                )

        for pt in payload.get("telemetry", []):
            conn.execute(
                "INSERT INTO crf_telemetry_feed "
                "(booth_id, crf_obs_val, crf_obs_unit, crf_schema_ver, crf_sampled_at, crf_arrived_at, "
                "crf_exp_arm, crf_arm_impr, crf_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(pt["item_id"]),
                    float(pt["value"]),
                    str(pt.get("unit", "sec")),
                    str(pt.get("schema_ver", "v2")),
                    str(pt.get("sampled_at", init_at)),
                    str(pt.get("ingested_at", init_at)),
                    str(pt.get("arm", "")),
                    int(pt.get("exposures", 0)),
                    int(pt.get("failures", 0)),
                ),
            )

        conn.execute(
            "INSERT OR REPLACE INTO crf_runtime_state (crf_state_key, crf_state_json, crf_updated_at) VALUES (?, ?, ?)",
            ("crf_telemetry_schema", "v2", init_at),
        )

    return {
        "seeded": True,
        "lexicon_count": len(payload.get("lexicon", [])),
        "booths_count": len(payload.get("items", [])),
        "restriction_count": len(payload.get("restrictions", [])),
        "telemetry_count": len(payload.get("telemetry", [])),
        "grant_count": len(payload.get("grants", [])),
    }
