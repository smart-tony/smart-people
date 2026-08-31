# 客户经营 BI 子路由实现计划

> **For agentic workers:** 按任务逐步执行；每步保持日报功能不受影响。

**Goal:** 提供公开只读路由 `/customer-bi`，整页返回匿名 BI HTML；零改动日报。

**Architecture:** 与现有 `/daily`、`/all` 相同，单文件 `FileResponse`；Docker 只打进该 HTML。

**Tech Stack:** FastAPI, unittest + TestClient, Docker

---

### Task 1: 路由 + Docker + 测试

**Files:**
- Modify: `backend/server.py`
- Modify: `Dockerfile`
- Modify: `.dockerignore`
- Create: `backend/tests/test_customer_bi_route.py`

- [ ] 增加 `/customer-bi` FileResponse（缺文件 404）
- [ ] Dockerfile 只 COPY 匿名 HTML；dockerignore 不挡该文件
- [ ] 测试：200 且含看板标题；`/daily` 仍 200
