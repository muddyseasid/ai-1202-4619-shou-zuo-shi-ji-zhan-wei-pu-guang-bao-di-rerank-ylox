from typing import Sequence

from craftfair.fair_query.contracts import CraftBoothParsedQuery
from craftfair.booth_catalog.contracts import CraftBoothCatalogItem
from craftfair.permit_status_gate.contracts import CraftBoothVisibilitySnapshot
from craftfair.booth_recall.contracts import CraftBoothRecallResult
from craftfair.booth_recall.genre_recall import crf_execute_recall


class CraftBoothRecallService:
    def retrieve_crf_candidates(
        self,
        crf_parsed: CraftBoothParsedQuery,
        booth_stalls: Sequence[CraftBoothCatalogItem],
        crf_vis: CraftBoothVisibilitySnapshot,
        crf_tzone: str = "",
        crf_bscale: float = 1.0,
        crf_sscale: float = 1.0,
    ) -> CraftBoothRecallResult:
        crf_vset = set(crf_vis.crf_visible_ids)
        crf_vitems = [it for it in booth_stalls if it.booth_id in crf_vset]
        return crf_execute_recall(
            crf_vis_items=crf_vitems,
            crf_qterms=crf_parsed.crf_terms,
            crf_tzone=crf_tzone,
            crf_all_masked=crf_vis.crf_all_masked,
            crf_mreason=crf_vis.crf_mask_reason,
            crf_bscale=crf_bscale,
            crf_sscale=crf_sscale,
        )
