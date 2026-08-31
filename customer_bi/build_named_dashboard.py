#!/usr/bin/env python3
"""基于匿名载荷 + 客户映射表，生成实名版看板数据（内部机密）。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "output" / "dashboard_data.json"
MAP_PATH = ROOT / "output" / "客户匿名编号映射表.xlsx"
OUT_DIR = ROOT / "output" / "实名版_内部机密"
OUT_JSON = OUT_DIR / "dashboard_data_named.json"
SALES_MAP_PATH = ROOT / "output" / "sales_mapping.json"


def load_customer_map(path: Path) -> dict[str, dict]:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    headers = [str(h or "").strip() for h in next(rows)]
    idx = {h: i for i, h in enumerate(headers)}
    need = ["匿名客户编号", "真实客户ID", "真实客户名称"]
    for key in need:
        if key not in idx:
            raise SystemExit(f"映射表缺少列: {key}")
    mapping = {}
    for row in rows:
        code = str(row[idx["匿名客户编号"]] or "").strip()
        if not code:
            continue
        mapping[code] = {
            "customer_id": str(row[idx["真实客户ID"]] or "").strip(),
            "customer_name": str(row[idx["真实客户名称"]] or "").strip() or code,
        }
    return mapping


def load_sales_map(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    # expect { "业务员-001": "张三" } or { "id": "业务员-001", "name": "..." }
    if isinstance(raw, dict) and all(isinstance(v, str) for v in raw.values()):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, list):
        out = {}
        for item in raw:
            anon = str(item.get("anonymous_sales_code") or item.get("code") or "").strip()
            name = str(item.get("sales_name") or item.get("name") or item.get("sales_id") or "").strip()
            if anon and name:
                out[anon] = name
        return out
    return {}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    customers = load_customer_map(MAP_PATH)
    sales_map = load_sales_map(SALES_MAP_PATH)

    named = []
    missing_customer = 0
    sales_restored = 0
    for c in data["customers"]:
        code = c["code"]
        info = customers.get(code)
        if not info:
            missing_customer += 1
            name = code
            customer_id = ""
        else:
            name = info["customer_name"] or code
            customer_id = info["customer_id"]
        sales = c.get("sales") or "未填写"
        if sales in sales_map:
            sales = sales_map[sales]
            sales_restored += 1
        named.append({
            **c,
            "code": code,
            "name": name,
            "customerId": customer_id,
            "sales": sales,
            "salesAnon": c.get("sales") or "未填写",
        })

    payload = {
        **data,
        "meta": {
            **data.get("meta", {}),
            "edition": "named",
            "privacy": "内部机密-实名版",
            "customerNamesRestored": len(named) - missing_customer,
            "salesNamesRestored": sales_restored,
            "salesNamesAvailable": bool(sales_map),
        },
        "customers": named,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    note = OUT_DIR / "阅读说明.txt"
    note.write_text(
        "\n".join(
            [
                "客户经营BI看板 · 实名版（内部机密）",
                "",
                f"客户名称已还原：{len(named) - missing_customer} / {len(named)}",
                f"业务员名称已还原：{sales_restored} / {len({c.get('salesAnon') for c in named} - {'未填写'})}",
                "",
                "说明：",
                "1. 客户真实名称来自《客户匿名编号映射表》。",
                "2. 业务员姓名来自 sales_mapping.json（由订单CSV重建时生成）。",
                "3. 本目录不得外发、不得上传公共网盘。",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "customers": len(named),
                "customer_names": len(named) - missing_customer,
                "missing_customer_map": missing_customer,
                "sales_restored": sales_restored,
                "sales_map_loaded": bool(sales_map),
                "output": str(OUT_JSON),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
