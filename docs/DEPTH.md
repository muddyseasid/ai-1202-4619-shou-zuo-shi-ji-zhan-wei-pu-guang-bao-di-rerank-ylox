# 手作市集展位曝光保底重排架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（多目标配额重排与长尾曝光保底）
- **服务角色**：面向文创市集线上导览运营，承接市集摊主推荐流与新锐匠人曝光保底配额并输出满足品类多样性与长尾保底配额的逛展摊位序列
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 手作题材词典解析 | 规整陶艺、织染、金工等题材俗称并保留字符起止位置。 | `src/craftfair/fair_query/contracts.py`, `src/craftfair/fair_query/craft_vocab.py`, `src/craftfair/fair_query/service.py` | `tests/test_fair_query.py` |
| M2 | 市集摊位增量签发 | 隔离缺证照号的新增摊位并支持乐观锁发布与回滚。 | `src/craftfair/booth_catalog/contracts.py`, `src/craftfair/booth_catalog/stall_editions.py`, `src/craftfair/booth_catalog/service.py` | `tests/test_booth_catalog.py` |
| M3 | 许可吊销与出摊窗口 | 按半开出摊时段与市集许可状态拦截吊销或歇业摊位。 | `src/craftfair/permit_status_gate/contracts.py`, `src/craftfair/permit_status_gate/license_guard.py`, `src/craftfair/permit_status_gate/service.py` | `tests/test_permit_status_gate.py` |
| M4 | 题材与片区双路召回 | 融合题材倒排与展区热度通道并执行 IPS 曝光去偏。 | `src/craftfair/booth_recall/contracts.py`, `src/craftfair/booth_recall/genre_recall.py`, `src/craftfair/booth_recall/service.py` | `tests/test_booth_recall.py` |
| M5 | 停留客流双时点观测 | 读取双时点合规的摊位停留时长，防止未来时段客流穿越。 | `src/craftfair/footfall_signals/contracts.py`, `src/craftfair/footfall_signals/dwell_feed.py`, `src/craftfair/footfall_signals/service.py` | `tests/test_footfall_signals.py` |
| M6 | 长尾保底与最大余额重排 | 以防溢出温度校准和最大余额配额法保障新锐匠人保底槽位，并按回执缺口做冷启动预留重排。 | `src/craftfair/quota_scheduler/contracts.py`, `src/craftfair/quota_scheduler/tail_guarantee.py`, `src/craftfair/quota_scheduler/service.py` | `tests/test_quota_scheduler.py`, `tests/test_coldstart_guarantee.py` |
| M7 | 曝光配额回执核验 | 签发绑定配额守恒校验与摊位世代的回执并拦截旧单，按实际入选累计新锐曝光并维护世代隔离的保底池。 | `src/craftfair/exposure_ledger/contracts.py`, `src/craftfair/exposure_ledger/lineup_audit.py`, `src/craftfair/exposure_ledger/service.py`, `src/craftfair/exposure_ledger/guarantee_store.py` | `tests/test_exposure_ledger.py`, `tests/test_guarantee_store.py`, `tests/test_guarantee_end_to_end.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/craftfair/permit_status_gate/license_guard.py` | `tests/test_permit_status_gate.py::TestCraftBoothRestriction::test_half_open_window_boundary` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/craftfair/booth_catalog/service.py` | `tests/test_booth_catalog.py::TestCraftBoothCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-24 | 重排阶段按区域份额与新品保底规则平衡排序，避免单一来源垄断前排曝光 | `src/craftfair/quota_scheduler/tail_guarantee.py` | `tests/test_quota_scheduler.py::TestCraftBoothRanker::test_quota_and_diversity_allocation` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/craftfair/exposure_ledger/lineup_audit.py` | `tests/test_exposure_ledger.py::TestCraftBoothAudit::test_atomic_receipt_export_and_reload` |
| TRAP-31 | 排序重排强制执行同区域上限约束，超出配额的候选项延后顺延或让位其他分区 | `src/craftfair/quota_scheduler/tail_guarantee.py` | `tests/test_quota_scheduler.py::TestCraftBoothRanker::test_diversity_zone_cap_enforced` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要，任一上游变更后沿用旧回执立即拦截 | `src/craftfair/exposure_ledger/service.py` | `tests/test_exposure_ledger.py::TestCraftBoothAudit::test_stale_receipt_rejected_after_mutation` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/craftfair/booth_recall/genre_recall.py` | `tests/test_booth_recall.py::TestCraftBoothRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/craftfair/permit_status_gate/service.py` | `tests/test_permit_status_gate.py::TestCraftBoothRestriction::test_restriction_survives_catalog_restore` |
| TRAP-44 | 基于历史展示位次应用逆倾向加权（IPS）消除高位偏置，并对新入库项施加冷启扶植 | `src/craftfair/booth_recall/genre_recall.py` | `tests/test_booth_recall.py::TestCraftBoothRecall::test_ips_debias_and_new_item_boost` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/craftfair/footfall_signals/dwell_feed.py` | `tests/test_footfall_signals.py::TestCraftBoothTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/craftfair/exposure_ledger/service.py` | `tests/test_exposure_ledger.py::TestCraftBoothAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/craftfair/fair_query/service.py` | `tests/test_fair_query.py::TestCraftBoothLexicon::test_dirty_query_graceful_degradation` |
| TRAP-55 | 新锐保底池按目录世代隔离：发布/回滚即重建新池，旧池冻结仅留审计，旧回执随世代漂移失效，曝光不跨世代串账 | `src/craftfair/exposure_ledger/guarantee_store.py` | `tests/test_guarantee_store.py::TestCraftBoothGuaranteeStore::test_publish_rebuilds_isolated_generation_pool` |
| TRAP-56 | 曝光只在回执签发时按实际入选名单累计，同回执重复签发整体幂等（INSERT OR IGNORE），杜绝重放虚增配额 | `src/craftfair/exposure_ledger/guarantee_store.py` | `tests/test_guarantee_store.py::TestCraftBoothGuaranteeStore::test_same_receipt_settlement_is_idempotent` |
| TRAP-57 | 冷启动保底先锁定预留槽、多样性通道仅用剩余名额：保底补位不挤掉最贴合查询的摊位，且名单长度严格不超单次上限 | `src/craftfair/quota_scheduler/tail_guarantee.py` | `tests/test_coldstart_guarantee.py::TestColdStartGuaranteeRanking::test_guarantee_keeps_most_relevant_in_lineup` |
| TRAP-58 | 临近闭市（距出摊窗口结束 ≤2h）自动把单次保底预留从 1 槽提到 2 槽，闭市后回落；缺口大者优先、同缺口按相关度择优 | `src/craftfair/quota_scheduler/tail_guarantee.py` | `tests/test_coldstart_guarantee.py::TestColdStartGuaranteeRanking::test_near_closing_lifts_cap_to_two` |
| TRAP-59 | 保底介入后在最终入选集合内重归一化校准概率，保证概率守恒（和为 1）且取值仍落在 [0,1] | `src/craftfair/quota_scheduler/tail_guarantee.py` | `tests/test_coldstart_guarantee.py::TestColdStartGuaranteeRanking::test_probabilities_renormalize_to_one` |
