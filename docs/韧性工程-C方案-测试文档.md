# 韧性工程 C 方案 · 测试文档

> 范围：**P0 + P1 + P2 一次做完**（LLM / 抓取 HTTP / Playwright / AI HOT / 企微与 smoke / 前端 Abort）。  
> 目标：验证「超时 + 退避抖动重试（幂等）+ 熔断 + 降级 + 舱壁」在本仓库真实调用链上的行为，而不是只测工具函数。  
> 状态：实现前验收规格；实现后按本表执行，全部通过才算 C 方案落地。

---

## 1. 测试分层与命令

| 层级 | 目录 / 入口 | 目的 | 是否打外网 |
|---|---|---|---|
| L1 单测 | `backend/tests/test_resilience.py` | 策略原语：超时、退避、抖动、熔断状态机、舱壁、fallback | 否（全 mock） |
| L2 接入单测 | `backend/tests/test_resilience_*.py` | 各调用点是否走 `resilient_*`、错误是否降级 | 否 |
| L3 接口/冒烟 | `scripts/daily_smoke.py` + 本地 TestClient | 页面关键路径不因单依赖挂掉而 500 | 默认否；可选弱网 |
| L4 混沌手测 | 下文 §7 | 人为拖慢/拒绝下游，观察熔断与舱壁隔离 | 可控注入 |

```bash
# L1 + L2（实现后）
cd backend && python3 -m unittest discover -s tests -p 'test_resilience*.py' -v

# 全量回归（防回归）
cd backend && python3 -m unittest discover -s tests -v

# L3 只读冒烟（需服务已起）
SMOKE_NOTIFY_ON_EVENT=false python3 scripts/daily_smoke.py
```

**通过标准**：L1/L2 全部绿；L3 健康检查与 briefing/featured/logistics 在「依赖故障注入」下仍返回 200（可带空块/errors）；L4 清单全部勾选。

---

## 2. 依赖池约定（测试必须按池断言）

| 池名 `name` | 默认超时 | 最大重试 | 退避 | 熔断开路条件（建议默认） | 舱壁并发 | 降级行为 |
|---|---|---|---|---|---|---|
| `llm` | 场景 10–30s | 2（仅幂等读） | 指数 + 全抖动 | 连续失败 ≥5 → open 60s | 4 | 保留原文 / 跳过精炼·审核·翻译 |
| `http_scrape` | connect 6s / read 15–20s | 2（仅 GET） | 同上 | 按 host，失败 ≥5 → open 120s | 12 | 跳过该源，记 errors |
| `playwright` | goto≤20s 总预算 | **0** | — | 失败 ≥3 → open 180s | 2 | 空正文 / 列表失败 |
| `aihot` | 15s | 2（GET） | 同上 | ≥5 → open 60s | 2 | AI 块为空，其余模块正常 |
| `webhook` | 10s | ≤1（须幂等/去重） | 固定短延迟 | ≥3 → open 300s | 1 | 只打日志，不挡主流程 |
| `local_smoke` | 15s/接口 | 0–1 | — | — | 2 | 报告项标失败 |

环境变量命名约定（实现时）：`RESILIENCE_<POOL>_*`，例如 `RESILIENCE_LLM_TIMEOUT=20`、`RESILIENCE_LLM_MAX_RETRIES=2`。测试用临时 env 覆盖，避免污染生产默认。

---

## 3. L1 · 原语单测清单

文件：`backend/tests/test_resilience.py`（待建）

### 3.1 超时（禁止无限等）

| ID | 用例 | 步骤 | 期望 |
|---|---|---|---|
| T-01 | 同步超时 | mock 函数 `sleep(10)`，策略 timeout=0.2s | 在 ≤0.5s 内抛出约定异常（如 `ResilienceTimeout`），不挂死 |
| T-02 | 异步超时 | `asyncio.sleep(10)` 包进 `resilient_call` | 同上；事件循环可继续调度其他任务 |
| T-03 | 缺省 timeout | 未传 timeout 的调用 | 使用池默认值，**禁止** `None` 无限等（断言传入底层的 timeout 非空） |

### 3.2 退避 + 抖动重试（且仅幂等）

| ID | 用例 | 步骤 | 期望 |
|---|---|---|---|
| R-01 | 幂等成功重试 | GET/读操作前 2 次失败、第 3 次成功 | 返回成功；调用次数=3 |
| R-02 | 退避递增 | 记录两次重试间隔 | `delay≈base*2^n`，且落在抖动区间（如 `[0.5d, 1.5d]`） |
| R-03 | 抖动非零 | 固定 seed 跑两次策略 | 两次实际 sleep 不完全相同（或 mock random 被调用） |
| R-04 | 非幂等不重试 | `POST` /「写」类标记 `idempotent=False` | 失败 1 次即停，无第二次调用 |
| R-05 | 耗尽仍失败 | 一直失败 | 抛出最后错误或包装错误；总耗时 ≤ timeout 预算（含重试） |
| R-06 | 超时不无谓重试 | 单次已超时 | 计入失败；是否重试由策略明确（默认：超时可重试若仍幂等且预算允许） |

### 3.3 熔断

| ID | 用例 | 步骤 | 期望 |
|---|---|---|---|
| C-01 | closed→open | 连续失败达 threshold | 状态 `open`；之后调用**不再**执行工厂函数，直接 fallback 或 `CircuitOpen` |
| C-02 | open 期间 | 时间未到 half-open | 0 次下游调用 |
| C-03 | half-open 探活成功 | open 冷却结束，下一次成功 | 回到 `closed`，计数清零 |
| C-04 | half-open 探活失败 | 探活失败 | 重新 `open`，冷却重置 |
| C-05 | 按 key 隔离 | host A 熔断，host B 正常 | B 仍可调用（`http_scrape` 按 host；`llm` 可单池） |
| C-06 | 成功半开后计数 | open 前掺成功 | 连续失败计数被成功清零（滑动或连续策略与实现一致并写死断言） |

### 3.4 降级（fallback）

| ID | 用例 | 步骤 | 期望 |
|---|---|---|---|
| F-01 | 超时走 fallback | 下游挂起 | 返回 fallback 值，不抛到业务顶层（若策略 `raise_on_fallback=False`） |
| F-02 | 熔断走 fallback | 电路 open | 同上，且耗时 ≪ 下游 timeout |
| F-03 | fallback 可调用 | fallback 为 callable | 只在失败时执行一次 |
| F-04 | 无 fallback | 未提供 | 抛出明确异常，错误信息含池名与原因 |

### 3.5 舱壁（bulkhead）

| ID | 用例 | 步骤 | 期望 |
|---|---|---|---|
| B-01 | 池内限流 | `llm` 并发 4，同时丢 8 个慢任务 | 同时执行数 ≤4；其余排队或快速拒绝（与实现约定一致，测试锁死一种） |
| B-02 | 跨池隔离 | `llm` 占满；`http_scrape` 仍可立即获得许可 | scrape 任务启动延迟 ≈0（相对 llm 排队） |
| B-03 | 超时释放许可 | 持锁任务超时 | semaphore 许可被释放，不泄漏（随后仍能跑满并发） |

### 3.6 可观测性（轻量）

| ID | 用例 | 期望 |
|---|---|---|
| O-01 | 指标快照 | `get_circuit_snapshot()` 含各池 state / failures / opened_at |
| O-02 | 健康可选字段 | `/api/health` 在开启时包含 `circuits`（或独立 `/api/admin/resilience`） |

---

## 4. L2 · 接入点测试（C 方案全覆盖）

### 4.1 P0 · LLM + 默认 HTTP + 前端

| ID | 接入点 | 测法 | 期望 |
|---|---|---|---|
| P0-LLM-01 | `routes/llm.py` process | mock OpenAI 挂起 | ≤池超时返回降级结构，不卡死 TestClient |
| P0-LLM-02 | `scrape` clean/compact | mock 超时 | 保留原文 snippet |
| P0-LLM-03 | `scrape` screen/analyze | mock 失败 | 回退规则筛选 / 默认分 |
| P0-LLM-04 | `featured` audit/format | mock 失败 | 审核跳过或保留候选；format 不写空精选（沿用现规则） |
| P0-LLM-05 | `ops_format` | mock 失败 | 返回未 LLM 的卡片字段 |
| P0-LLM-06 | `briefing` 翻译 | mock 失败 | 展示原文，不 500 |
| P0-HTTP-01 | 裸 `AsyncClient` 替换点 | 断言工厂带 default timeout | 无「无限等」client |
| P0-FE-01 | `daily.html` `fetchJson` | 手工或 Playwright：把 API 代理成 delay>timeout | UI 显示错误/空态，不永久转圈 |
| P0-FE-02 | `admin.html` 同上 | 同上 | 按钮可再次点击；有明确失败提示 |

### 4.2 P1 · 抓取管道 + 总预算

| ID | 接入点 | 测法 | 期望 |
|---|---|---|---|
| P1-01 | `http_scrape` GET 重试 | mock 第一次 503、第二次 200 | 成功；仅幂等 GET |
| P1-02 | POST/写不重试 | 若有写接口 | 失败不二次提交 |
| P1-03 | host 熔断 | 连续失败同一 host | 后续该 host 直接跳过；其他 host 继续 |
| P1-04 | Playwright 不重试 | mock PW 失败 | 恰好 1 次；走 httpx/空结果降级 |
| P1-05 | 物流单源 `wait_for` | 单源协程超预算 | 该源 timeout 错误入 `errors`，其他源结果仍在 |
| P1-06 | 刷新总预算 | `LOGISTICS_REFRESH_TOTAL_TIMEOUT` 调小 | 整次刷新结束；不留下无限后台任务 |
| P1-07 | admin scrape 外层预算 | 路由包 `wait_for` | 超时返回可解析错误 JSON，连接释放 |
| P1-08 | admin reformat 外层预算 | 同上 | 同上；不拖死 worker |

### 4.3 P2 · AI HOT / webhook / smoke / 旁路

| ID | 接入点 | 测法 | 期望 |
|---|---|---|---|
| P2-01 | AI HOT 超时/熔断 | mock hang / 连续失败 | daily AI 块空；featured/logistics 仍 200 |
| P2-02 | 汇率 Frankfurter | mock 失败 | logistics 可无汇率字段；errors 有说明 |
| P2-03 | OG / 图片 enrich | mock 慢 | Semaphore 不堵 briefing 主返回 |
| P2-04 | 图床代理 | 目标慢/拒 | ≤10s 错误响应；不拖垮其他请求（舱壁） |
| P2-05 | WeCom webhook | mock 5xx | ≤1 次重试；熔断后静默；主 API 不受影响 |
| P2-06 | smoke 本地拉取 | 某接口超时 | 报告该项 FAIL，其余项继续；总时长有上界 |
| P2-07 | smoke 事件推送 | 熔断 open | `schedule_smoke_notify` 不堆积无限线程（有上限/丢弃策略断言） |

---

## 5. L3 · 用户路径验收（不挂整页）

在「依赖故障」下跑下列路径，**全部期望 HTTP 200 或明确 4xx，禁止无响应/无限 pending**。

| 场景 | 故障注入 | 操作 | 通过标准 |
|---|---|---|---|
| U-01 晨报页 | LLM 全熔断 | 打开 `/daily` | 页面渲染；精选可为缓存/空；无白屏 |
| U-02 晨报页 | 单 scrape host 熔断 | 触发刷新后读 logistics | 其他源条目仍在；errors 可见（管理端或 payload） |
| U-03 晨报页 | AI HOT down | 打开 `/daily` | 物流/精选仍出；AI 区降级 |
| U-04 管理端抓取 | Playwright 池打满+慢 | 点全量抓取 | 有超时/部分成功；UI 可恢复 |
| U-05 管理端排版 | LLM timeout | 点 reformat | 超时错误提示；不永久转圈 |
| U-06 企微 | webhook 拒连 | 触发精选变动推送 | 服务日志告警；daily API 正常 |
| U-07 冒烟 | 关后端某一路由 | 跑 `daily_smoke.py` | 报告非全绿但进程退出码策略明确（文档约定：有失败则非 0） |

前端超时建议默认：**15s**（与 smoke 对齐）；可用 query/`data-timeout` 覆盖。断言：超时后 `AbortError` 被捕获并展示，**不得**未处理 rejection。

---

## 6. 幂等性门禁（重试安全）

重试上线前，下列调用必须标成 **idempotent=true/false**，并有测试锁死：

| 调用 | 幂等？ | 理由 |
|---|---|---|
| 源站列表/详情 GET | 是 | 只读 |
| LLM 筛选/翻译/精炼（同一输入） | 是* | *结果可变但不产生写副作用；允许重试 |
| LLM 后 `save_featured` / `insert_items` | 写路径 | **整段不可盲目重试**；只对 LLM 段重试，写库一次 |
| WeCom markdown POST | 条件幂等 | 仅当带业务去重 key / cooldown 已存在时允许 1 次重试 |
| `POST /api/track` | 否（或业务层去重） | 默认不经 resilience 重试 |
| admin scrape-all | 否 | 外层超时即可，内部按源幂等 GET |

测试 ID **I-01**：扫描/白名单断言——所有 `max_retries>0` 的注册点 `idempotent=True`。

---

## 7. L4 · 混沌手测脚本（实现后）

不必上专业混沌平台；用本地 stub 即可。

### 7.1 故障注入开关（建议）

```text
RESILIENCE_INJECT=1
RESILIENCE_INJECT_LLM=timeout|error|slow
RESILIENCE_INJECT_HOST=example.com
RESILIENCE_INJECT_DELAY_MS=30000
```

仅非生产 env 生效；单测与手测共用。

### 7.2 手测步骤

1. `RESILIENCE_INJECT_LLM=timeout` 重启 → 打开 `/daily` → 确认 ≤前端超时出结果。  
2. 对某 host `error` 连续刷物流刷新 → 观察熔断 open → 日志/健康接口状态 → 冷却后 half-open。  
3. 同时压 LLM 慢请求与 scrape → 确认 scrape 延迟不明显上升（舱壁）。  
4. 断开企微 webhook → 触发推送 → 主站无影响。  
5. 恢复下游 → 一两次成功后 closed。

勾选表：

- [ ] U-01～U-07  
- [ ] 熔断状态可观测  
- [ ] 舱壁隔离肉眼/日志可辨  
- [ ] 注入开关在生产 env 无效  

---

## 8. 非功能与回归护栏

| ID | 项 | 标准 |
|---|---|---|
| NF-01 | 无注入时延迟 | 相对改造前 P50 增加 ≤ 5%（同机对比 smoke 耗时） |
| NF-02 | 线程/任务泄漏 | 连续 50 次超时后，活跃 `create_task`/线程数不单调上涨 |
| NF-03 | 现有单测 | `unittest discover` 全绿（含 briefing/featured/track） |
| NF-04 | 文档 | `开发文档.md` / `接口边界规范.md` 补充韧性池与健康字段说明 |

---

## 9. 退出标准（C 方案完成定义）

同时满足：

1. L1 原语用例 T/R/C/F/B/O 全绿  
2. L2：P0 + P1 + P2 表格用例全绿  
3. L3：U-01～U-07 手测通过  
4. I-01 幂等门禁通过  
5. NF-03 全量回归绿；NF-04 文档已更新  
6. 生产默认：**注入关闭**；熔断/舱壁/超时为开启  

未完成项不得宣称「韧性 C 方案已上线」。

---

## 10. 实现对照（便于写单测时找文件）

| 能力 | 预期实现位置 | 优先改造调用点 |
|---|---|---|
| 共享层 | `backend/resilience.py` | — |
| LLM | wrapper 后替换 | `routes/llm.py`, `routes/scrape.py`, `featured.py`, `ops_format.py`, `routes/briefing.py` |
| HTTP | `resilient_http` / client 工厂 | `routes/scrape.py` AsyncClient、AI HOT、汇率、OG、image proxy |
| Playwright | 沿用 Semaphore(2) + 池策略 | `routes/scrape.py` |
| 总预算 | `asyncio.wait_for` 统一 | `briefing` 刷新、`admin` scrape/reformat |
| Webhook/smoke | 池 `webhook` / `local_smoke` | `scripts/notifiers/wecom.py`, `smoke_notify.py`, `daily_smoke.py` |
| 前端 | `fetchJson` + AbortController | `daily.html`, `admin.html`（可选 `all.html` / `analytics.html`） |
| 测试 | 本文件 §3–§4 | `backend/tests/test_resilience*.py` |

---

## 11. 修订记录

| 日期 | 说明 |
|---|---|
| 2026-07-21 | 初版：C 方案（P0–P2）测试规格，含原语/接入/用户路径/幂等/混沌/退出标准 |
