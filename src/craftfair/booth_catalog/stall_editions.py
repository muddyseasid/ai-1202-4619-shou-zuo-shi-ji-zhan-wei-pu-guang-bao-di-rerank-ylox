import json
from typing import Any, Dict, List, Sequence, Tuple

from craftfair.booth_catalog.contracts import CraftBoothCatalogItem, CraftBoothRejectedRow

_CRF_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def crf_validate_stage_rows(
    crf_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[CraftBoothCatalogItem], List[CraftBoothRejectedRow]]:
    crf_ok: List[CraftBoothCatalogItem] = []
    crf_bad: List[CraftBoothRejectedRow] = []
    crf_seen_keys = set()

    for crf_idx, crf_rec in enumerate(crf_raw_batch):
        if not isinstance(crf_rec, dict):
            crf_bad.append(CraftBoothRejectedRow(crf_idx, "", "CRF_MALFORMED_ROW", "booth row must be dict"))
            continue
        crf_iid = str(crf_rec.get("booth_id", crf_rec.get("item_id", ""))).strip()
        crf_ttl = str(crf_rec.get("title", crf_rec.get("booth_title", ""))).strip()
        crf_zn = str(crf_rec.get("craft_genre", crf_rec.get("zone", ""))).strip()
        crf_cd = str(crf_rec.get("spec_code", crf_rec.get("code", ""))).strip()

        if crf_iid.lower() in _CRF_EMPTY_SENTINELS:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_MISSING_ID", "missing booth_id"))
            continue
        if crf_iid in crf_seen_keys:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_DUPLICATE_BATCH_ID", "duplicate booth_id"))
            continue
        if crf_ttl.lower() in _CRF_EMPTY_SENTINELS or crf_zn.lower() in _CRF_EMPTY_SENTINELS or crf_cd.lower() in _CRF_EMPTY_SENTINELS:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_MISSING_REQUIRED_FIELD", "booth title/zone/code missing"))
            continue

        crf_rtags = crf_rec.get("tags", [])
        if not isinstance(crf_rtags, list) or not [t for t in crf_rtags if str(t).strip()]:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_EMPTY_TAGS", "booth tags empty"))
            continue
        crf_tags = tuple(str(t).strip() for t in crf_rtags if str(t).strip())

        try:
            crf_mv = float(crf_rec.get("dwell_seconds", crf_rec.get("base_metric", -1.0)))
            crf_sv = float(crf_rec.get("crf_base_score", crf_rec.get("base_score", -1.0)))
            crf_ep = max(1, int(crf_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_INVALID_NUMERIC", "invalid dwell_seconds or score"))
            continue

        if crf_mv < 0.0:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_NEGATIVE_METRIC", f"dwell_seconds {crf_mv} < 0"))
            continue
        if not (0.0 <= crf_sv <= 1.0):
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_SCORE_OUT_OF_RANGE", f"crf_base_score {crf_sv} out of range"))
            continue

        crf_ws = str(crf_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        crf_we = str(crf_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if crf_we <= crf_ws:
            crf_bad.append(CraftBoothRejectedRow(crf_idx, crf_iid, "CRF_INVALID_WINDOW", "crf_win_end <= crf_win_start"))
            continue

        crf_std_keys = {
            "booth_id", "item_id", "title", "booth_title", "craft_genre", "zone",
            "spec_code", "code", "tags", "dwell_seconds", "base_metric",
            "crf_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        crf_meta = dict(crf_rec.get("extra_meta", {})) if isinstance(crf_rec.get("extra_meta"), dict) else {}
        for crf_mk, crf_mv2 in crf_rec.items():
            if crf_mk not in crf_std_keys:
                crf_meta[crf_mk] = crf_mv2

        crf_seen_keys.add(crf_iid)
        crf_ok.append(
            CraftBoothCatalogItem(
                booth_id=crf_iid,
                booth_title=crf_ttl,
                craft_genre=crf_zn,
                booth_code=crf_cd,
                crf_tags=crf_tags,
                dwell_seconds=crf_mv,
                crf_base_score=crf_sv,
                booth_exp_pos=crf_ep,
                booth_is_new=bool(crf_rec.get("is_new", False)),
                crf_win_start=crf_ws,
                crf_win_end=crf_we,
                crf_meta=crf_meta,
            )
        )
    return crf_ok, crf_bad


def crf_serialize_catalog(booth_stalls: Sequence[CraftBoothCatalogItem]) -> str:
    crf_ord = sorted(booth_stalls, key=lambda x: x.booth_id)
    return json.dumps([it.serialize_crf_item() for it in crf_ord], ensure_ascii=False, sort_keys=True)


def crf_deserialize_catalog(crf_blob: str) -> List[CraftBoothCatalogItem]:
    crf_raw = json.loads(crf_blob)
    crf_out: List[CraftBoothCatalogItem] = []
    for crf_e in crf_raw:
        crf_out.append(
            CraftBoothCatalogItem(
                booth_id=str(crf_e["booth_id"]),
                booth_title=str(crf_e["title"]),
                craft_genre=str(crf_e["craft_genre"]),
                booth_code=str(crf_e["spec_code"]),
                crf_tags=tuple(crf_e["tags"]),
                dwell_seconds=float(crf_e["dwell_seconds"]),
                crf_base_score=float(crf_e["crf_base_score"]),
                booth_exp_pos=int(crf_e.get("exposure_pos", 1)),
                booth_is_new=bool(crf_e.get("is_new", False)),
                crf_win_start=str(crf_e["window_start"]),
                crf_win_end=str(crf_e["window_end"]),
                crf_meta=dict(crf_e.get("extra_meta", {})),
            )
        )
    return crf_out
