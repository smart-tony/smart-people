# 晨间星闻埋点 PostgreSQL 落地

## 存储原则

- 生产环境设置 `TRACKING_DATABASE_URL` 后，所有埋点只写 PostgreSQL 的 `analytics.events`。
- PG 写入失败时接口仍返回成功，避免影响日报阅读；但不会静默回落 SQLite，以免产生两套不一致的数据。
- 未设置 `TRACKING_DATABASE_URL` 时，本地开发和测试继续使用 `data/weeks.db`。
- `event_id` 在 PG 中唯一，前端重试或历史迁移不会重复入库。
- 原始业务事件写 PG；Prometheus 只抓 `/api/track/metrics` 的低基数健康指标。

## 生产配置

在服务器项目目录的 `.env` 中配置，连接串不要提交到 Git：

```env
TRACKING_DATABASE_URL=postgresql://tracking_user:URL编码后的密码@pg-host:5432/morning_news
TRACKING_PG_SCHEMA=analytics
TRACKING_PG_POOL_MAX=8
```

数据库账号至少需要目标数据库的连接权限，以及创建/使用目标 schema、建表、建索引、读写表的权限。应用首次写入时会自动创建 schema、`events` 表和索引。

Docker 部署无需改 `docker-compose.yml`，现有 `env_file: .env` 会把变量传入容器。更新代码后执行：

```bash
docker compose up -d --build morning-news
docker compose logs -f --tail=100 morning-news
```

## 验证

1. 打开 `/daily`，切换板块、打开/关闭详情并点击原文。
2. 查看存储健康：`GET /api/track/metrics`，确认：
   - `morning_tracking_postgres_enabled 1`
   - `morning_tracking_storage_up 1`
   - `morning_tracking_stored_total` 持续增加
3. 在 PG 验证最近事件：

```sql
SELECT event_time, event_name, event_id, user_id, content_id, section_id
FROM analytics.events
ORDER BY id DESC
LIMIT 50;
```

4. 访问 `/analytics` 验证看板仍能读取数据。

如果 `storage_up=0` 或 `insert_failed_total` 增加，先检查连接串、网络、防火墙和数据库授权。应用日志会记录 PG 写入异常，但不会记录连接串。

## 历史 SQLite 数据迁移

先备份 `data/weeks.db`。默认命令只预检，不写 PG：

```bash
python scripts/migrate_tracking_sqlite_to_pg.py
```

确认数量后执行：

```bash
python scripts/migrate_tracking_sqlite_to_pg.py --execute
```

迁移脚本使用旧 SQLite 行号生成稳定的 `legacy_sqlite_<id>` 事件 ID，可安全重复执行。迁移完成并核对无误前，不要删除 SQLite 文件。

## 分析与监控建议

- 日常产品分析：先用项目自带 `/analytics`；需要自助取数时可将 Metabase 或 Apache Superset 只读连接到 PG。
- 运行监控：Prometheus 抓取 `/api/track/metrics`，Grafana 展示入库速率、失败率和存储可用性。
- 不要把 `user_id`、`content_id`、URL 等高基数字段做成 Prometheus label；这些字段保留在 PG 中查询。

## 当前边界

- `mn_share_receive` 的接收端已支持入库，但只有推送系统返回真实接收人身份时才能可靠上报；当前不会用推送数量伪造接收明细。
- 页面只会在宿主系统提供 `window.MN_USER` 时写入用户身份；否则保留匿名 session，避免猜测员工身份。
