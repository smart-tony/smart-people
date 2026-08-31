import json
import sys
from pathlib import Path


def main(path):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    customers = payload["customers"]
    base = [row for row in customers if row["status"] in {"留存", "流失候选"}]
    current = [row for row in customers if row["status"] in {"留存", "新增"}]
    lost = [row for row in customers if row["status"] == "流失候选"]
    ytd25 = sum(row["revenue"] for row in payload["monthly"] if row["month"] <= "2025-07")
    ytd26 = sum(row["revenue"] for row in payload["monthly"] if "2026-01" <= row["month"] <= "2026-07")
    checks = {
        "base_customers": len(base),
        "current_customers": len(current),
        "lost_candidates": len(lost),
        "lost_base_revenue": round(sum(row["baseRevenue"] for row in lost), 2),
        "ytd25_revenue": round(ytd25, 2),
        "ytd26_revenue": round(ytd26, 2),
        "unique_codes": len({row["code"] for row in customers}),
        "customer_rows": len(customers),
    }
    expected = {
        "base_customers": 11378,
        "current_customers": 10355,
        "lost_candidates": 5494,
        "lost_base_revenue": 82744392.84,
        "ytd25_revenue": 355333249.60,
        "ytd26_revenue": 714809896.36,
    }
    failures = {key: (checks[key], value) for key, value in expected.items() if abs(checks[key] - value) > 0.01}
    if checks["unique_codes"] != checks["customer_rows"]:
        failures["unique_codes"] = (checks["unique_codes"], checks["customer_rows"])
    print(json.dumps({"checks": checks, "failures": failures}, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
