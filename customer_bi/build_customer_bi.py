import csv
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path


BASE_MONTHS = {f"2025-{month:02d}" for month in range(1, 13)}
# 当前期只含完整月份；2026-08 仅含 8 月 1 日，不完整，排除出期间汇总
CURRENT_MONTHS = {f"2026-{month:02d}" for month in range(1, 8)}
BASE_YTD7_MONTHS = {f"2025-{month:02d}" for month in range(1, 8)}
CURRENT_YTD7_MONTHS = {f"2026-{month:02d}" for month in range(1, 8)}
# 不完整尾月单独保留，仅用于展示，不进入期间对比
INCOMPLETE_MONTHS = {"2026-08"}
PERIODS = {
    "2025_full": BASE_MONTHS,
    "2026_current": CURRENT_MONTHS,
    "2025_ytd7": BASE_YTD7_MONTHS,
    "2026_ytd7": CURRENT_YTD7_MONTHS,
}


def number(value):
    try:
        parsed = float(str(value or "").replace(",", "").strip())
        return parsed if math.isfinite(parsed) else 0.0
    except (TypeError, ValueError):
        return 0.0


def customer_tier(revenue):
    if revenue >= 200000:
        return "A"
    if revenue >= 150000:
        return "B"
    if revenue >= 100000:
        return "C"
    return "D"


def classify_customer(base_active, current_active):
    if base_active and current_active:
        return "留存"
    if base_active:
        return "流失候选"
    if current_active:
        return "新增"
    return "未活跃"


def assign_anonymous_codes(customer_names):
    width = max(4, len(str(max(1, len(customer_names)))))
    return {
        customer_id: {
            "anonymous_customer_code": f"客户-{index:0{width}d}",
            "customer_id": customer_id,
            "customer_name": customer_names[customer_id],
        }
        for index, customer_id in enumerate(sorted(customer_names), 1)
    }


def empty_metric():
    return {"revenue": 0.0, "cost": 0.0, "profit": 0.0, "orders_set": set(), "rows": 0, "pieces": 0.0, "weight": 0.0, "tickets": 0.0}


def aggregate_rows(rows):
    customers = {}
    quality = Counter()
    monthly = defaultdict(empty_metric)
    order_rows = Counter()
    for row in rows:
        quality["source_rows"] += 1
        if str(row.get("是否包含内部账户", "")).strip() == "是":
            quality["internal_rows"] += 1
            continue
        customer_id = str(row.get("客户ID", "")).strip()
        if not customer_id:
            quality["blank_customer_rows"] += 1
            continue
        quality["external_rows"] += 1
        customer_name = str(row.get("客户名称", "")).strip()
        order_id = str(row.get("订单号", "")).strip()
        billing_value = str(row.get("账单日期", "")).strip()
        month = billing_value[:7] if len(billing_value) >= 7 else ""
        revenue, cost, profit = number(row.get("销售额")), number(row.get("成本")), number(row.get("利润"))
        if revenue == 0:
            quality["zero_revenue_rows"] += 1
        if revenue < 0:
            quality["negative_revenue_rows"] += 1
        if profit == 0:
            quality["zero_profit_rows"] += 1
        if profit < 0:
            quality["negative_profit_rows"] += 1
        if order_id:
            order_rows[order_id] += 1
        customer = customers.setdefault(customer_id, {
            "customer_name": customer_name,
            "months": defaultdict(empty_metric),
            "periods": defaultdict(empty_metric),
            "departments": defaultdict(float), "sales": defaultdict(float),
            "countries": defaultdict(float), "channels": defaultdict(float),
            "products": defaultdict(float),
            "product_first": {}, "orders_meta": {},
            "first_month": month, "last_month": month,
            "last_bill_date": "", "last_channel": "未填写", "last_product": "未填写",
        })
        if customer_name and not customer["customer_name"]:
            customer["customer_name"] = customer_name
        if month:
            customer["first_month"] = min(customer["first_month"] or month, month)
            customer["last_month"] = max(customer["last_month"] or month, month)
        channel_label = str(row.get("渠道", "")).strip() or "未填写"
        # 源表无独立产品字段：业务类型作为产品线（快递/空运/专线等）
        product_label = str(row.get("业务类型", "")).strip() or "未填写"
        if billing_value and billing_value >= customer.get("last_bill_date", ""):
            customer["last_bill_date"] = billing_value
            customer["last_channel"] = channel_label
            customer["last_product"] = product_label
        # 产品首次出现时间（用于先后顺序）
        prev_first = customer["product_first"].get(product_label)
        if billing_value and (not prev_first or billing_value < prev_first):
            customer["product_first"][product_label] = billing_value
        # 按订单号保留一条轨迹（日期+产品+渠道）
        if order_id and billing_value:
            meta = customer["orders_meta"].get(order_id)
            if not meta or billing_value < meta[0]:
                customer["orders_meta"][order_id] = (billing_value, product_label, channel_label, revenue)
            elif billing_value == meta[0] and abs(revenue) > abs(meta[3]):
                customer["orders_meta"][order_id] = (billing_value, product_label, channel_label, revenue)
        values = {
            "revenue": revenue, "cost": cost, "profit": profit,
            "pieces": number(row.get("件数")), "weight": number(row.get("货量")),
            "tickets": number(row.get("票数")),
        }
        targets = []
        if month:
            targets.extend([customer["months"][month], monthly[month]])
        targets.extend(customer["periods"][name] for name, months in PERIODS.items() if month in months)
        for target in targets:
            for key, value in values.items():
                target[key] += value
            target["rows"] += 1
            if order_id:
                target["orders_set"].add(order_id)
        if month in BASE_MONTHS:
            for field, source in (("departments", "一级部门"), ("countries", "目的国家"), ("channels", "渠道")):
                label = str(row.get(source, "")).strip() or "未填写"
                customer[field][label] += revenue
            customer["products"][product_label] += revenue
            # 优先业务员名称；无名称时回退业务员ID
            sales_label = str(row.get("业务员名称", "")).strip() or str(row.get("业务员ID", "")).strip() or "未填写"
            customer["sales"][sales_label] += revenue
        # 同步累计当前期归属（供新增客户）
        if month in CURRENT_MONTHS or month in CURRENT_YTD7_MONTHS:
            customer.setdefault("sales_current", defaultdict(float))
            customer.setdefault("departments_current", defaultdict(float))
            customer.setdefault("countries_current", defaultdict(float))
            customer.setdefault("channels_current", defaultdict(float))
            customer.setdefault("products_current", defaultdict(float))
            for field, source in (("departments_current", "一级部门"), ("countries_current", "目的国家"), ("channels_current", "渠道")):
                label = str(row.get(source, "")).strip() or "未填写"
                customer[field][label] += revenue
            customer["products_current"][product_label] += revenue
            sales_label = str(row.get("业务员名称", "")).strip() or str(row.get("业务员ID", "")).strip() or "未填写"
            customer["sales_current"][sales_label] += revenue
    # 同一订单号含多条费用明细属正常（一票多明细），非重复统计；财务按明细求和、订单数按订单号去重
    quality["duplicate_order_ids"] = sum(count > 1 for count in order_rows.values())
    quality["duplicate_extra_rows"] = sum(count - 1 for count in order_rows.values() if count > 1)
    for customer in customers.values():
        for metric in list(customer["months"].values()) + list(customer["periods"].values()):
            metric["orders"] = len(metric.pop("orders_set"))
    for metric in monthly.values():
        metric["orders"] = len(metric.pop("orders_set"))
    return {"customers": customers, "quality": dict(quality), "monthly": monthly}


def rolling_windows(activity, months, window_size=6):
    def has_activity(values, window):
        return any(values.get(month, {}).get("orders", 0) for month in window)

    def sum_metric(customer_ids, window, metric):
        return sum(activity[customer].get(month, {}).get(metric, 0) for customer in customer_ids for month in window)

    results = []
    for current_end in range(window_size * 2 - 1, len(months)):
        previous = months[current_end - window_size * 2 + 1:current_end - window_size + 1]
        current = months[current_end - window_size + 1:current_end + 1]
        previous_ids = {customer for customer, values in activity.items() if has_activity(values, previous)}
        current_ids = {customer for customer, values in activity.items() if has_activity(values, current)}
        retained = previous_ids & current_ids
        churned = previous_ids - current_ids
        previous_revenue = sum_metric(previous_ids, previous, "revenue")
        current_revenue = sum_metric(current_ids, current, "revenue")
        previous_profit = sum_metric(previous_ids, previous, "profit")
        current_profit = sum_metric(current_ids, current, "profit")
        results.append({
            "previous_window": f"{previous[0]}~{previous[-1]}",
            "current_window": f"{current[0]}~{current[-1]}",
            "previous_customers": len(previous_ids), "current_customers": len(current_ids),
            "retained": len(retained), "churn_candidates": len(previous_ids - current_ids),
            "new_customers": len(current_ids - previous_ids),
            "retention_rate": round(len(retained) / len(previous_ids), 6) if previous_ids else None,
            "customer_churn_rate": round(len(churned) / len(previous_ids), 6) if previous_ids else None,
            "previous_revenue": round(previous_revenue, 2), "current_revenue": round(current_revenue, 2),
            "revenue_change_rate": round(current_revenue / previous_revenue - 1, 6) if previous_revenue else None,
            "churn_base_revenue": round(sum_metric(churned, previous, "revenue"), 2),
            "churn_revenue_rate": round(sum_metric(churned, previous, "revenue") / previous_revenue, 6) if previous_revenue else None,
            "previous_profit": round(previous_profit, 2), "current_profit": round(current_profit, 2),
            "profit_change_rate": round(current_profit / previous_profit - 1, 6) if previous_profit else None,
            "churn_base_profit": round(sum_metric(churned, previous, "profit"), 2),
            "churn_profit_rate": round(sum_metric(churned, previous, "profit") / previous_profit, 6) if previous_profit else None,
            "previous_margin": round(previous_profit / previous_revenue, 6) if previous_revenue else None,
            "current_margin": round(current_profit / current_revenue, 6) if current_revenue else None,
            "retained_revenue_change": round(sum_metric(retained, current, "revenue") - sum_metric(retained, previous, "revenue"), 2),
            "retained_profit_change": round(sum_metric(retained, current, "profit") - sum_metric(retained, previous, "profit"), 2),
        })
    return results


def primary_label(values):
    return max(values, key=values.get) if values else "未填写"


def top_items(values, limit=3):
    return [[key, round(amount, 2)] for key, amount in sorted(values.items(), key=lambda item: -item[1])[:limit]]


def product_sequence(product_first, limit=12):
    ordered = sorted(product_first.items(), key=lambda item: (item[1], item[0]))
    return [name for name, _ in ordered[:limit]]


def order_trail(orders_meta, limit=15):
    ordered = sorted(orders_meta.values(), key=lambda item: (item[0], item[1], item[2]))
    if len(ordered) > limit:
        ordered = ordered[-limit:]
    return [[str(date)[:10], product, channel] for date, product, channel, _revenue in ordered]


def build_public_payload(aggregated, generated_at=None):
    generated_at = generated_at or date.today().isoformat()
    customers = aggregated["customers"]
    mapping = assign_anonymous_codes({key: value["customer_name"] for key, value in customers.items()})
    def sales_key(customer):
        return primary_label(customer["sales"] or customer.get("sales_current", {}))

    sales_names = sorted({sales_key(customer) for customer in customers.values()} - {"未填写"})
    sales_mapping = {name: f"业务员-{index:03d}" for index, name in enumerate(sales_names, 1)}
    # 反向映射：匿名业务员编号 -> 业务员名称（供实名版还原）
    sales_reverse = {anon: name for name, anon in sales_mapping.items()}
    public_customers, private_mapping = [], []
    activity = {}
    for customer_id in sorted(customers):
        customer = customers[customer_id]
        code = mapping[customer_id]["anonymous_customer_code"]
        base = customer["periods"].get("2025_full", empty_metric())
        current = customer["periods"].get("2026_current", empty_metric())
        status = classify_customer(base.get("rows", 0) > 0, current.get("rows", 0) > 0)
        base_revenue, current_revenue = base.get("revenue", 0.0), current.get("revenue", 0.0)
        # 基期无订单的新增客户：用当前期收入归属，避免部门/业务员显示「未填写」
        dept_src = customer["departments"] or customer.get("departments_current", {})
        sales_src = customer["sales"] or customer.get("sales_current", {})
        country_src = customer["countries"] or customer.get("countries_current", {})
        channel_src = customer["channels"] or customer.get("channels_current", {})
        product_src = customer["products"] or customer.get("products_current", {})
        sales_label = primary_label(sales_src)
        public_customers.append({
            "code": code, "status": status, "tier": customer_tier(base_revenue),
            "department": primary_label(dept_src), "sales": sales_mapping.get(sales_label, "未填写"),
            "country": primary_label(country_src), "channel": primary_label(channel_src),
            "product": primary_label(product_src),
            "lastChannel": customer.get("last_channel") or "未填写",
            "lastProduct": customer.get("last_product") or "未填写",
            "topChannels": top_items(channel_src, 3),
            "topProducts": top_items(product_src, 3),
            "productSeq": product_sequence(customer.get("product_first") or {}, 12),
            "orderTrail": order_trail(customer.get("orders_meta") or {}, 15),
            "baseRevenue": round(base_revenue, 2), "baseProfit": round(base.get("profit", 0.0), 2), "baseOrders": base.get("orders", 0),
            "currentRevenue": round(current_revenue, 2), "currentProfit": round(current.get("profit", 0.0), 2), "currentOrders": current.get("orders", 0),
            "changeRate": round(current_revenue / base_revenue - 1, 6) if base_revenue else None,
            "margin": round(current.get("profit", 0.0) / current_revenue, 6) if current_revenue else None,
            "firstMonth": customer["first_month"], "lastMonth": customer["last_month"], "activeMonths": len(customer["months"]),
            "monthly": [{"month": month, "revenue": round(metric["revenue"], 2), "profit": round(metric["profit"], 2), "orders": metric["orders"]} for month, metric in sorted(customer["months"].items())],
        })
        activity[code] = {month: {"orders": metric["orders"], "revenue": metric["revenue"], "profit": metric["profit"]} for month, metric in customer["months"].items()}
        private_mapping.append({
            "anonymous_customer_code": code, "customer_id": customer_id,
            "customer_name": customer["customer_name"], "first_billing_month": customer["first_month"],
            "last_billing_month": customer["last_month"], "mapping_created_at": generated_at, "mapping_version": "1.0",
        })
    months = sorted(aggregated["monthly"])
    payload = {
        "meta": {"generatedAt": generated_at, "dataStart": months[0] if months else "", "dataEnd": months[-1] if months else ""},
        "quality": aggregated["quality"], "customers": public_customers,
        "monthly": [{"month": month, **{key: round(value, 2) if isinstance(value, float) else value for key, value in metric.items()}} for month, metric in sorted(aggregated["monthly"].items())],
        "rollingWindows": rolling_windows(activity, [f"2025-{m:02d}" for m in range(1, 13)] + [f"2026-{m:02d}" for m in range(1, 8)]),
    }
    return payload, private_mapping, sales_reverse


def read_csv(path):
    with open(path, "r", encoding="gb18030", errors="replace", newline="") as handle:
        yield from csv.DictReader(handle)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("--output-dir", default="customer_bi/output")
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    payload, mapping, sales_reverse = build_public_payload(aggregate_rows(read_csv(args.source)), generated_at=date.today().isoformat())
    (output_dir / "dashboard_data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (output_dir / "customer_mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (output_dir / "sales_mapping.json").write_text(json.dumps(sales_reverse, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"customers": len(payload["customers"]), "mapping": len(mapping), "sales_mapping": len(sales_reverse), "output": str(output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
