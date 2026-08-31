# 客户经营 BI 看板

## 交付文件

- `output/客户经营BI看板_2025全年对比2026截至0801.html`：离线交互式BI看板，只包含匿名客户数据。
- `output/客户匿名编号映射表.xlsx`：真实客户ID、真实客户名称与匿名客户编号的本地映射。

## 打开方式

直接双击 HTML 文件即可使用。看板不依赖网络，也不会读取映射 Excel。

## 刷新数据

```bash
/Users/z/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 \
  -m customer_bi.build_customer_bi \
  "/absolute/path/to/v_订单信息.csv" \
  --output-dir customer_bi/output

/Users/z/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node \
  customer_bi/build_mapping_workbook.mjs

/Users/z/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node \
  customer_bi/build_dashboard.mjs
```

生成映射 Excel 后，应删除 `output/customer_mapping.json`。该文件只用于生成 Excel，不能发送或放入公开目录。

## 主要口径

- 排除 `是否包含内部账户=是`；
- 客户按 `客户ID` 去重；
- 订单按 `订单号` 去重；
- “流失候选”表示基准窗口有业务、当前窗口无业务，不代表已确认流失；
- 2026年8月只有8月1日数据，不进入完整月份同比；
- 客户跨部门时，以2025年销售额最高的一级部门作为主要归属。

## 隐私边界

- HTML只显示 `客户-00001` 等匿名编号；
- HTML不包含真实客户ID和真实客户名称；
- 业务员在HTML中显示为 `业务员-001` 等匿名编号；
- 映射Excel不得与HTML一起公开分发；
- 从HTML导出的客户明细仍为匿名数据。
