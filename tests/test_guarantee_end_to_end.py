"""端到端：回执对账闭环 —— 每次签发回执按实际入选累计曝光并驱动下一轮保底排序。"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Tuple

from craftfair.db_store import FairQuotaLedger
from craftfair.http_app import create_crf_http_server
from craftfair.pipeline import BoothLineupPipeline
from craftfair.seed_loader import load_crf_baseline_seed


class TestGuaranteeSettlementLoop(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "craftfair_e2e.sqlite3"
        self.store = FairQuotaLedger(self.db_path)
        load_crf_baseline_seed(self.store.connection)
        self.pipe = BoothLineupPipeline(self.store)
        self.server = create_crf_http_server("127.0.0.1", 0, self.pipe)
        self.port = int(self.server.server_address[1])
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)
        self.store.close()
        self._tmp.cleanup()

    def _http(self, method: str, path: str, body: Dict[str, Any] | None = None) -> Tuple[int, Dict[str, Any]]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return int(err.code), json.loads(err.read().decode("utf-8"))

    def test_receipt_settlement_feeds_next_ranking(self) -> None:
        """连续查询中，回执按实际入选累计曝光，缺口变化反映在下一轮保底决策与台账。"""
        st, led0 = self._http("GET", "/api/v1/guarantee/ledger")
        self.assertEqual(st, 200)
        self.assertTrue(all(e["settled_exposures"] == 0 for e in led0["entries"]))

        seen: Dict[str, int] = {}
        for i in range(6):
            st, qr = self._http(
                "POST",
                "/api/v1/booths",
                {"text": "柴烧茶器摊 手作", "at": f"2026-12-02T10:{i:02d}:00Z", "limit": 2},
            )
            self.assertEqual(st, 200)
            self.assertLessEqual(len(qr["booth_lineup"]), 2)
            # 回执携带本次实际入选的对账摘要。
            settlement = qr["receipt"]["exposure_settlement"]
            self.assertEqual(settlement["catalog_generation"], 1)
            for bid in settlement["settled_booth_ids"]:
                seen[bid] = seen.get(bid, 0) + 1

        st, led1 = self._http("GET", "/api/v1/guarantee/ledger")
        self.assertEqual(st, 200)
        ledger_map = {e["booth_id"]: e["settled_exposures"] for e in led1["entries"]}
        # 台账累计与各回执实际入选对账完全一致。
        self.assertEqual(ledger_map, {**{bid: 0 for bid in ledger_map}, **seen})
        # 保底轮转后，至少两个不同新锐摊位拿到过曝光，而非总被同一个占位。
        self.assertGreaterEqual(len(seen), 2)

    def test_duplicate_receipt_settlement_is_idempotent(self) -> None:
        """同一回执 ID 重放时对账幂等、曝光不翻倍。

        注意：不同时间的查询会因缺口变化产生不同名单与回执 ID（闭环生效）；
        幂等性针对的是同一张回执被重复签发/重放的场景。
        """
        body = {"text": "柴烧茶器摊 手作", "at": "2026-12-02T10:00:00Z", "limit": 3}
        _, q1 = self._http("POST", "/api/v1/booths", body)
        rid = q1["receipt"]["receipt_id"]
        before = {e["booth_id"]: e["settled_exposures"]
                  for e in self.pipe.read_crf_guarantee_ledger()["entries"]}

        # 直接复用已落库回执做二次 settle，模拟回执重放。
        res = self.pipe.crf_guarantee.settle_crf_receipt(
            rid, 1, q1["receipt"]["item_ids"], "2026-12-02T10:00:00Z",
        )
        self.assertTrue(res.crf_duplicate)
        self.assertEqual(res.crf_settled_ids, ())
        after = {e["booth_id"]: e["settled_exposures"]
                 for e in self.pipe.read_crf_guarantee_ledger()["entries"]}
        self.assertEqual(before, after)

    def test_publish_rotates_pool_and_invalidates_old_receipt(self) -> None:
        """目录发布重建保底池；旧回执核验返回 409，新池曝光从零起算。"""
        _, qr = self._http("POST", "/api/v1/booths",
                           {"text": "柴烧茶器摊 手作", "at": "2026-12-02T10:00:00Z", "limit": 3})
        rid = qr["receipt"]["receipt_id"]
        rows = [{
            "item_id": "CRF-2001", "title": "东廊B09 新锐柴烧陶艺展位", "zone": "新锐陶艺",
            "code": "STALL-B09", "tags": ["独立柴烧陶器手作展位", "新锐"],
            "base_metric": 175.0, "base_score": 0.78, "exposure_pos": 8, "is_new": True,
            "window_start": "2026-12-02T08:00:00Z", "window_end": "2026-12-02T12:00:00Z",
        }]
        self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-g1", "rows": rows, "at": "2026-12-02T10:30:00Z"})
        st_pub, pub = self._http("POST", "/api/v1/catalog/publish",
                                 {"batch_id": "e2e-g1", "expected_generation": 1, "at": "2026-12-02T10:31:00Z"})
        self.assertEqual(st_pub, 200)
        self.assertEqual(pub["generation"], 2)

        st_v, chk = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v, 409)
        self.assertIn("catalog", chk["mismatched_slots"])

        st_l, led = self._http("GET", "/api/v1/guarantee/ledger")
        self.assertEqual(st_l, 200)
        self.assertEqual(led["catalog_generation"], 2)
        self.assertIn("CRF-2001", [e["booth_id"] for e in led["entries"]])
        self.assertTrue(all(e["settled_exposures"] == 0 for e in led["entries"]))


if __name__ == "__main__":
    unittest.main()
