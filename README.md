> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 手作市集展位曝光保底重排（`craftfair`）

面向**文创市集线上导览运营**的纯 Python 3.11 标准库后端服务，围绕**市集摊主推荐流与新锐匠人曝光保底配额**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**满足品类多样性与长尾保底配额的逛展摊位序列**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **新锐冷启动曝光保底**：新锐摊位随目录发布进入按世代隔离的保底池；每次签发回执按**实际入选**累计曝光（同回执幂等），排序时按缺口预留保底槽（普通 1 槽、临近闭市 2 槽），在不挤掉最贴合查询摊位的前提下补足曝光下限，目录换版后旧池冻结、旧回执自动失效。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `fair_query`（手作题材词典解析）**：规整陶艺、织染、金工等题材俗称并保留字符起止位置。
- **M2 `booth_catalog`（市集摊位增量签发）**：隔离缺证照号的新增摊位并支持乐观锁发布与回滚。
- **M3 `permit_status_gate`（许可吊销与出摊窗口）**：按半开出摊时段与市集许可状态拦截吊销或歇业摊位。
- **M4 `booth_recall`（题材与片区双路召回）**：融合题材倒排与展区热度通道并执行 IPS 曝光去偏。
- **M5 `footfall_signals`（停留客流双时点观测）**：读取双时点合规的摊位停留时长，防止未来时段客流穿越。
- **M6 `quota_scheduler`（长尾保底与最大余额重排）**：以防溢出温度校准和最大余额配额法保障新锐匠人保底槽位，并按回执缺口做冷启动预留重排（临近闭市自动扩容）。
- **M7 `exposure_ledger`（曝光配额回执核验）**：签发绑定配额守恒校验与摊位世代的回执并拦截旧单，按实际入选累计新锐曝光、维护世代隔离的冷启动保底池。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m craftfair init-db
PYTHONPATH=src python3 -m craftfair status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m craftfair schedule-booths --query "柴烧茶器摊 手作" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m craftfair demo-dirty

# 3. 启动 HTTP 服务（默认端口 18258）
PYTHONPATH=src python3 -m craftfair serve --host 0.0.0.0 --port 18258
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18258/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
