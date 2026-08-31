# 客户经营 BI 独立子路由

日期：2026-08-04

## 目标

在现有晨间星闻服务上增加独立展示路由，托管已上传的**匿名版**客户经营 BI 看板。不改动日报功能与页面。

## 决策

| 项 | 选择 |
|---|---|
| 版本 | 仅匿名版 |
| 入口 | 仅 URL，不加 `daily.html` 导航 |
| 打开方式 | 独立容器 `customer-bi`（nginx，宿主机 **8011**） |
| 与日报关系 | **进程级隔离**：不挂在 `morning-news` / uvicorn 上 |

## 实现要点

1. `docker-compose` 增加 `customer-bi` 服务：nginx:alpine，只挂载匿名 HTML  
2. `morning-news` **不**提供 `/customer-bi`，不打包该 HTML，避免 14MB 页面占用推送进程  
3. 不暴露实名版、映射表、`node_modules`

## 已知限制

- 看板内嵌约 1.5 万客户 / ~14MB JSON，浏览器首次 `JSON.parse` 可能卡住数秒至更久；属页面本身重量，与日报无关。

## 非目标

- 不改日报抓取、精选、推送、鉴权
- 不提供实名版路由
- 不在 `/daily` 加导航或 iframe
