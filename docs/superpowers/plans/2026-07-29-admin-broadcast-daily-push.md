# Admin 全员每日推送 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每天 08:30 经运小星 Admin 向正式受众推送「正文 text + 入口 template_card」两连发，默认只打测试号，显式 `prod` 才分片全员，并具备急停、失败补发与送达报告。

**Architecture:** 新建 `scripts/notifiers/admin_push.py`（Admin JWT 登录/上传/发送/查批次）+ `scripts/broadcast.py`（分片编排、Kill Switch、状态机、报告）。晨间服务在 `_daily_smoke_push_loop` / 精选补推路径上增加可选 Admin 通道；群 Webhook 可并行保留。全员不直接 `target_scope=all`，而是按部门/名单切片多次 `send`，每片前检查 abort 标志。

**Tech Stack:** Python 3、现有 FastAPI 服务、Admin API（`bot.by56.com:8000/admin`）、unittest、环境变量配置。

## Global Constraints

- 默认 `PUBLISH_SCOPE=test`，禁止无审批自动全员。
- 正式全员一天最多 **1** 次主广播；补发仅限失败名单，最多 **2** 轮。
- 消息形态固定：① `text`（精选 8 + 科技 4）② `template_card`（今日速览 → `SMOKE_DAILY_URL`）。
- 日报链接优先 HTTP：`http://morning.by56.com/daily`（当前 HTTPS 证书不可用）。
- 不在本方案内提交真实密码；凭据只走环境变量 / 本地 `.env`。
- 急停只能停「未发出的片」；已送达消息靠更正推送 + 网页改稿，不假设可撤回。

---

## File Map

| 文件 | 职责 |
|------|------|
| `scripts/notifiers/admin_push.py` | Admin 客户端：login、upload、send、poll batch |
| `scripts/broadcast.py` | 广播编排：受众解析、分片、状态机、报告 |
| `scripts/send_admin_daily.py` | CLI：`python scripts/send_admin_daily.py --scope test\|prod` |
| `backend/settings.py` | 扩展 `load_publish_config()` 读齐新环境变量 |
| `backend/smoke_notify.py` / `scripts/daily_smoke.py` | 08:30 / 精选更新时可选走 Admin 通道 |
| `backend/routes/admin.py` | `POST /api/admin/push-daily-admin`、急停/状态查询 |
| `backend/data/broadcast_runs/` | 当日运行状态 JSON（abort、进度、失败名单） |
| `backend/tests/test_admin_push.py` | 客户端 + 编排单测（全 mock） |
| `docs/开发文档.md` | 补运维说明与检查清单 |
| `.env.example` | 新变量示例（无真实密钥） |

---

## 运行时状态机

```
GREEN  → 正常取下一片发送
YELLOW → 失败率超阈，暂停取片（自动）
RED    → 急停：写 abort=true，拒绝新片
FREEZE → 当日禁止 prod（错文/事故后）
```

状态落盘：`backend/data/broadcast_runs/{date}.json`。

---

## 配置契约（环境变量）

```bash
# Admin
PUBLISH_ADMIN_BASE_URL=http://bot.by56.com:8000/admin
PUBLISH_ADMIN_USER=...
PUBLISH_ADMIN_PASSWORD=...

# 受众
PUBLISH_SCOPE=test                    # test | prod
PUBLISH_TEST_USER_IDS=13652348139     # 逗号分隔
PUBLISH_PROD_DEPT_IDS=                # 逗号分隔；非空则按部门分片
PUBLISH_PROD_USER_IDS=                # 可选：显式用户名单（与部门二选一或合并去重）
PUBLISH_USE_SCOPE_ALL=false           # true 时才允许单次 target_scope=all（默认禁止）

# 分片 / 风控
PUBLISH_CHUNK_SIZE=80                 # 每片人数
PUBLISH_CHUNK_INTERVAL_SECONDS=3      # 片间隔
PUBLISH_FAIL_RATE_YELLOW=0.05         # 单片失败率 ≥ 此值 → YELLOW
PUBLISH_FAIL_RATE_RED=0.15            # 连续 2 片 ≥ 此值 → 自动 RED
PUBLISH_MAX_RETRY_ROUNDS=2
PUBLISH_BANNER_PATH=static/morning-card-banner.png
PUBLISH_DAILY_URL=http://morning.by56.com/daily
PUBLISH_ADMIN_CHANNEL_ENABLED=false   # true 才接入 08:30；默认关，先 CLI
PUBLISH_KEEP_WEBHOOK=true             # true 时群机器人通道仍推
```

---

### Task 1: Admin 推送客户端

**Files:**
- Create: `scripts/notifiers/admin_push.py`
- Test: `backend/tests/test_admin_push.py`
- Modify: `scripts/notifiers/__init__.py`（如需导出）

**Interfaces:**
- Produces:
  - `AdminClient(base_url, user, password)`
  - `login() -> str`（JWT）
  - `upload_media(path: Path) -> str`（url）
  - `send(*, targets: list[str], msg_type: str, payload, target_scope: str, selected_depts: list) -> dict`（含 `batch_id`）
  - `get_batch(batch_id: str) -> dict`
  - `wait_batch(batch_id: str, timeout_s: float = 120) -> dict`
  - `markdown_to_admin_text(md: str) -> str`
  - `build_daily_card_payload(*, title: str, desc: str, banner_url: str, daily_url: str) -> dict`

- [ ] **Step 1: 写失败单测（mock urllib）**

覆盖：login 取 token、send 组装 body、`markdown_to_admin_text` 去 markdown 标记、card payload 含 `aspect_ratio=2.25`。

- [ ] **Step 2: 实现 `admin_push.py` 最小可用客户端**

复用此前手推成功的路径：`POST /api/login`、`POST /api/medias/upload`、`POST /api/send`、`GET /api/push-batches/{id}`。

- [ ] **Step 3: 跑测**

```bash
cd /root/weekly_push/smart-people/backend && python3 -m unittest tests.test_admin_push -v
```

Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add scripts/notifiers/admin_push.py backend/tests/test_admin_push.py
git commit -m "$(cat <<'EOF'
feat: add Admin WeCom push client for daily text+card

EOF
)"
```

---

### Task 2: 广播编排器 + Kill Switch

**Files:**
- Create: `scripts/broadcast.py`
- Modify: `backend/tests/test_admin_push.py`（或新建 `test_broadcast.py`）

**Interfaces:**
- Consumes: Task 1 `AdminClient` + `build_daily_push_markdown`
- Produces:
  - `BroadcastState` dataclass：`date, status, abort, slices, success, fail, fail_targets, freeze`
  - `load_state(date) / save_state(state) / request_abort(date) / request_freeze(date)`
  - `resolve_audience(scope: str, config: dict) -> list[AudienceSlice]`
    - `AudienceSlice(name, targets: list[str], target_scope, selected_depts)`
  - `run_daily_broadcast(*, scope, featured, tech, date_str, dry_run=False) -> dict` 报告

**分片规则：**
1. `scope=test` → 仅 `PUBLISH_TEST_USER_IDS`，一片发完。
2. `scope=prod` 且 `PUBLISH_PROD_DEPT_IDS` 非空 → 每部门一片（`target_scope=dept`）。
3. `scope=prod` 且仅有 `PUBLISH_PROD_USER_IDS` → 按 `CHUNK_SIZE` 切用户片（`target_scope=user`）。
4. 仅当 `PUBLISH_USE_SCOPE_ALL=true` 且无部门/名单时才允许 `target_scope=all` 单片（不推荐）。

**每片循环：**
1. 读 state，若 `abort|freeze|status in {RED,FREEZE}` → break  
2. 发 text → `wait_batch` → 记账  
3. 发 card → `wait_batch` → 记账  
4. 片失败率 ≥ YELLOW 阈 → `status=YELLOW` 并 break（人工确认后再续）  
5. 连续 2 片 ≥ RED 阈 → `status=RED` + `abort=true`  
6. `sleep(CHUNK_INTERVAL)`  

- [ ] **Step 1: 单测** — abort 后不再发下一片；test scope 只含测试号；dry_run 不调用 send。

- [ ] **Step 2: 实现 `broadcast.py` + 落盘目录 `backend/data/broadcast_runs/`（gitignore 运行产物可选）。**

- [ ] **Step 3: 跑测 PASS 后 commit**

```bash
git commit -m "$(cat <<'EOF'
feat: add chunked broadcast orchestrator with kill switch

EOF
)"
```

---

### Task 3: CLI 一键推送

**Files:**
- Create: `scripts/send_admin_daily.py`
- Modify: `.env.example`
- Modify: `backend/settings.py`（`load_publish_config` 补齐字段）

**Interfaces:**
- CLI:
  ```bash
  python scripts/send_admin_daily.py --scope test
  python scripts/send_admin_daily.py --scope prod --confirm-prod
  python scripts/send_admin_daily.py --dry-run --scope prod
  python scripts/send_admin_daily.py --abort          # 当日急停
  python scripts/send_admin_daily.py --resume         # YELLOW 后继续（需未 abort）
  python scripts/send_admin_daily.py --retry-failed   # 仅失败名单补发
  python scripts/send_admin_daily.py --report         # 打印当日报告
  ```
- `prod` 必须带 `--confirm-prod`，否则 exit 2。
- 拉取内容：本机 `http://127.0.0.1:$PORT` 的 featured/push-top + briefing（`schedule_side_effects=false`）。

- [ ] **Step 1: 实现 CLI，接 Task 2。**

- [ ] **Step 2: 本地 dry-run**

```bash
cd /root/weekly_push/smart-people && python scripts/send_admin_daily.py --scope test --dry-run
```

Expected: 打印受众与将发条数，不调用 Admin send。

- [ ] **Step 3: Commit**

```bash
git commit -m "$(cat <<'EOF'
feat: add send_admin_daily CLI for test/prod broadcast

EOF
)"
```

---

### Task 4: HTTP 管控面（急停 / 状态 / 手动触发）

**Files:**
- Modify: `backend/routes/admin.py`
- Test: `backend/tests/test_admin_push.py`（TestClient）

**Interfaces:**
- `POST /api/admin/push-daily-admin` body: `{ "scope": "test"|"prod", "confirm_prod": bool, "dry_run": bool }`
  - `prod` 且 `confirm_prod!=true` → 400
  - 调用与 CLI 同一 `run_daily_broadcast`
- `POST /api/admin/broadcast/abort` → `request_abort(today)`
- `POST /api/admin/broadcast/freeze` → `request_freeze(today)`
- `GET /api/admin/broadcast/status` → 当日 state JSON

（沿用现有 admin 路由鉴权；若无鉴权则至少依赖内网 + 已有 admin 约定。）

- [ ] **Step 1: 单测 abort 后 status.abort=true；prod 缺 confirm 返回 400。**

- [ ] **Step 2: 实现路由并跑测。**

- [ ] **Step 3: Commit**

```bash
git commit -m "$(cat <<'EOF'
feat: add admin broadcast status and abort endpoints

EOF
)"
```

---

### Task 5: 接入 08:30（默认仍关）

**Files:**
- Modify: `backend/smoke_notify.py` 的 `_run_notify_sync`
- Modify: `scripts/daily_smoke.py`（抽出 `run_daily_admin_push` 或在此调用 broadcast）
- Modify: `docs/开发文档.md`、`.env.example`

**行为：**
```
if PUBLISH_ADMIN_CHANNEL_ENABLED:
    run_daily_broadcast(scope=PUBLISH_SCOPE, ...)
if PUBLISH_KEEP_WEBHOOK:
    原 run_daily_content_push（群机器人）
```

- 定时路径 **禁止** 在 `PUBLISH_SCOPE=prod` 且未另设 `PUBLISH_ALLOW_SCHEDULED_PROD=true` 时自动全员；没有该开关则定时只允许 test，prod 必须人工 CLI/API + `--confirm-prod`。
- 精选变动即时推：Admin 通道默认 **不跟**，避免一天多条轰炸；仅 webhook 或关闭。

- [ ] **Step 1: 单测** — enabled=false 时不调 Admin；scheduled prod 无 allow 标志时跳过并打日志。

- [ ] **Step 2: 实现 + 文档运维手册（见下方检查清单）。**

- [ ] **Step 3: Commit**

```bash
git commit -m "$(cat <<'EOF'
feat: optionally wire Admin daily push into 08:30 loop

EOF
)"
```

---

### Task 6: 上线验收（人工，按阶段）

**不写代码，按清单执行。**

#### 阶段 A — 测试号（必须）

1. 配好 `PUBLISH_*`，`PUBLISH_SCOPE=test`，`PUBLISH_ADMIN_CHANNEL_ENABLED=false`。  
2. `python scripts/send_admin_daily.py --scope test --dry-run`  
3. `python scripts/send_admin_daily.py --scope test`  
4. 企微确认：正文 + 卡片、链接可开、无错别字。  
5. 测急停：开一个假大名单 dry-run 流程中 `--abort`，确认报告停止。

#### 阶段 B — 试点部门（必须）

1. `PUBLISH_PROD_DEPT_IDS=<试点>`，`CHUNK_SIZE` 可小。  
2. `python scripts/send_admin_daily.py --scope prod --confirm-prod`  
3. 看 `GET /api/admin/broadcast/status` 与失败原因。  
4. 必要时 `--retry-failed` 一轮。

#### 阶段 C — 全员（审批后）

1. 书面确认受众：部门列表完整或 `USE_SCOPE_ALL` 经批准。  
2. T-30min 内容冻结 + 链接/横幅预检。  
3. 再跑一遍 test 金丝雀。  
4. 正式：`--scope prod --confirm-prod`，值班盯 status。  
5. 失败率黄灯 → 暂停；错文 → `--abort` + freeze + 更正 text。  
6. 结束后归档报告（成功/失败/不可达）。  
7. 连续 3 个工作日稳定后，再考虑 `PUBLISH_ALLOW_SCHEDULED_PROD=true`。

**成功标准（写进值班约定）：**
- 可投递账号 API 成功 ≥ 99%  
- 无未经确认的重复全员  
- 急停演练通过（至少一次）

---

## 运维检查清单（可打印）

```
[ ] 今日精选 finalized=true，push-top≥1
[ ] PUBLISH_DAILY_URL 可打开
[ ] 横幅文件存在且曾上传成功
[ ] SCOPE=test 金丝雀通过
[ ] prod 有审批记录 / confirm
[ ] 值班在线，知道 abort 命令：
      python scripts/send_admin_daily.py --abort
      或 POST /api/admin/broadcast/abort
[ ] 群机器人是否双通道已确认（KEEP_WEBHOOK）
```

---

## 风险对照（方案内如何消化）

| 风险 | 落地措施 |
|------|----------|
| 误发全员 | 默认 test；prod 要 `--confirm-prod`；定时 prod 另需开关 |
| 错文 | abort + freeze + 更正推送 + 改 `/daily` |
| 限频部分失败 | 分片间隔 + YELLOW/RED + `--retry-failed` |
| 一天多条 | 精选变动不跟 Admin；主广播一天一次 |
| 不可达账号 | 报告单列，不进补发；定期清洗通讯录 |
| 证书/HTTPS | 固定用 HTTP daily URL |

---

## Self-Review

1. **Spec coverage:** 投递保障、监管、急停、每日形态、测试→试点→全员均有对应 Task。  
2. **No placeholders:** 配置键、CLI、API、文件路径已写死。  
3. **Types:** `run_daily_broadcast` / `AdminClient` / `AudienceSlice` 在 Task 1–2 定义，后续任务沿用。

---

## 明确不做（本阶段）

- 不改造运小星 Admin 服务端源码（除非确认有官方 cancel API 再对接）。  
- 不做已读回执分析平台（仅用打开 daily 的现有 track，若有）。  
- 不删除现有群 Webhook 早报（默认双通道可关）。
