import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from craftfair.exposure_ledger.contracts import CraftBoothEditionVector, CraftBoothReceiptCheck


def crf_compute_edition_digest(crf_editions: CraftBoothEditionVector, crf_iids: Sequence[str], crf_outc: str) -> str:
    crf_body = json.dumps(
        {"editions": crf_editions.serialize_crf_editions(), "items": list(crf_iids), "outcome": crf_outc, "pkg": "craftfair"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(crf_body.encode("utf-8")).hexdigest()[:24]


def crf_build_receipt_id(crf_at: str, booth_query: str, crf_dig: str) -> str:
    crf_seed = f"{crf_at}|{booth_query}|{crf_dig}|EXP"
    return "EXP-" + hashlib.sha256(crf_seed.encode("utf-8")).hexdigest()[:12].upper()


def crf_compare_editions(
    crf_receipt_id: str,
    crf_bound: CraftBoothEditionVector,
    crf_live: CraftBoothEditionVector,
) -> CraftBoothReceiptCheck:
    crf_bm = crf_bound.serialize_crf_editions()
    crf_lm = crf_live.serialize_crf_editions()
    crf_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if crf_bm[sl] != crf_lm[sl]]
    if crf_diffs:
        return CraftBoothReceiptCheck(
            crf_receipt_id=crf_receipt_id,
            crf_valid=False,
            crf_block_reason="CRF_STALE_EDITION_MISMATCH",
            crf_mismatched=tuple(crf_diffs),
            crf_bound_ed=crf_bm,
            crf_live_ed=crf_lm,
        )
    return CraftBoothReceiptCheck(
        crf_receipt_id=crf_receipt_id,
        crf_valid=True,
        crf_block_reason="CRF_RECEIPT_VALID",
        crf_mismatched=(),
        crf_bound_ed=crf_bm,
        crf_live_ed=crf_lm,
    )


def crf_atomic_write_json(crf_dst: Path, crf_payload: Dict[str, object]) -> Path:
    crf_dst.parent.mkdir(parents=True, exist_ok=True)
    crf_tmp = crf_dst.with_suffix(crf_dst.suffix + ".tmp")
    crf_tmp.write_text(json.dumps(crf_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(crf_tmp, crf_dst)
    return crf_dst
