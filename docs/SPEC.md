# 手作市集展位曝光保底重排接口与数据契约规范

## 1. 服务定位

- **包名**：`craftfair`
- **使用角色**：文创市集线上导览运营
- **主业务对象**：市集摊主推荐流与新锐匠人曝光保底配额
- **主业务结果**：满足品类多样性与长尾保底配额的逛展摊位序列
- **核心指标字段**：`dwell_seconds`（标准单位 `sec`，兼容辅助单位 `min`，换算倍率 `60.0`）
- **业务分区字段**：`craft_genre`

## 2. SQLite WAL 数据表清单

| 表名 | 角色 | 主键 / 唯一约束 |
| --- | --- | --- |
| `crf_edition_ledger` | 四维世代台账（lexicon/catalog/restriction/telemetry） | `PRIMARY KEY (crf_domain_slot)` |
| `crf_lexicon_rules` | 词典映射与生效时间窗规则 | `PRIMARY KEY (crf_rule_id)` |
| `crf_active_booths` | 在线主目录记录 | `PRIMARY KEY (booth_id)` |
| `crf_staged_booths` | 暂存待发布批次（坏行已隔离） | `PRIMARY KEY (crf_batch_id, booth_id)` |
| `crf_catalog_snapshots` | 历史目录世代全量快照 | `PRIMARY KEY (crf_generation)` |
| `crf_restriction_rules` | 禁售/停权独立约束表（不随目录回滚覆盖） | `PRIMARY KEY (booth_id, crf_win_start)` |
| `crf_telemetry_feed` | 双时点（采样/到达）遥测与实验观测流水 | 索引 `(booth_id, crf_sampled_at)` |
| `crf_issued_receipts` | 已签发回执与四维世代摘要台账 | `PRIMARY KEY (crf_receipt_id)` |
| `crf_coldstart_ledger` | 新锐摊位冷启动保底池（按目录世代隔离的曝光下限登记） | `PRIMARY KEY (crf_cat_gen, booth_id)` |
| `crf_exposure_settlements` | 按回执实际入选累计的曝光对账流水（同回执幂等） | `PRIMARY KEY (crf_receipt_id, booth_id)` |
| `crf_runtime_state` | 授权凭据、Schema 版本与熔断开关状态 | `PRIMARY KEY (crf_state_key)` |

## 3. HTTP API 端点与状态码

- `GET /healthz` → `200 OK`：返回 WAL 模式、各表计数、四维世代与熔断状态。
- `GET /routes` → `200 OK`：返回全部已注册路由清单。
- `GET /api/v1/editions` → `200 OK`：返回当前四维世代号与有效 Schema。
- `GET|POST /api/v1/booths` → `200 OK`：执行主查询，返回 `booth_lineup`、词典解析、可见性决策、召回轨迹、遥测摘要及绑定世代的 `receipt`。
- `POST /api/v1/lexicon` → `200 OK` / `400 Bad Request`：写入或更新词典规则并递增 `lexicon` 世代。
- `POST /api/v1/catalog/stage` → `200 OK`：校验待发布批次，合法行写入暂存表，非法行原样返回至 `rejected`。
- `POST /api/v1/catalog/publish` → `200 OK` / `409 Conflict`：校验 `expected_generation` 乐观锁后签发新世代。
- `POST /api/v1/catalog/restore` → `200 OK` / `409 Conflict`：按历史快照恢复主目录并继续递增目录世代号，保留独立禁售约束。
- `POST /api/v1/restrictions` / `POST /api/v1/grants` / `POST /api/v1/telemetry` → `200 OK`：分别推进 `restriction` / `telemetry` 世代。
- `GET /api/v1/receipts/<receipt_id>` → `200 OK`（有效） / `409 Conflict`（世代已漂移） / `404 Not Found`。
- `POST /api/v1/receipts/<receipt_id>/feedback` → `200 OK` / `409 Conflict`（陈旧回执拦截）。
- `GET /api/v1/guarantee/ledger` → `200 OK`：返回当前目录世代的新锐冷启动保底池、各摊位按回执对账的实际累计曝光与缺口。

## 4. CLI 子命令约定

- `python3 -m craftfair init-db [--force]`：建表并幂等装载 `sample_data/baseline_seed.json`。
- `python3 -m craftfair status`：打印当前数据库状态与四维世代。
- `python3 -m craftfair schedule-booths --query "..." [--at ...] [--zone ...]`：执行单次查询并输出结构化 JSON。
- `python3 -m craftfair demo-dirty`：一键演示脏查询退化、零结果轨迹与坏行隔离。
- `python3 -m craftfair stage / publish / restore / verify-receipt / feedback`：直接从终端验证目录发布、回滚与回执防漂移。
