"""手作市集展位曝光保底重排后端服务包。"""

from craftfair.db_store import FairQuotaLedger, resolve_crf_db_path
from craftfair.pipeline import BoothLineupPipeline
from craftfair.seed_loader import load_crf_baseline_seed, load_crf_dirty_bundle

PACKAGE_NAME = "craftfair"
SERVICE_TITLE = "手作市集展位曝光保底重排"
DEFAULT_PORT = 18258
DEFAULT_ENDPOINT = "/api/v1/booths"
METRIC_FIELD = "dwell_seconds"
METRIC_UNIT = "sec"
ALT_METRIC_UNIT = "min"
ZONE_FIELD = "craft_genre"
ARCHETYPE_MODE = "diversity"
RESULT_COLLECTION_KEY = "booth_lineup"


def describe_crf_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "FairQuotaLedger",
    "BoothLineupPipeline",
    "describe_crf_package",
    "load_crf_baseline_seed",
    "load_crf_dirty_bundle",
    "resolve_crf_db_path",
]
