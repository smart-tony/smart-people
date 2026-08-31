import fs from "node:fs/promises";
import path from "node:path";

const templatePath = process.argv[2] || "dashboard_template_named.html";
const dataPath = process.argv[3] || "output/实名版_内部机密/dashboard_data_named.json";
const outputPath = process.argv[4] || "output/实名版_内部机密/客户经营BI看板_实名版_内部机密.html";

const [template, rawData] = await Promise.all([
  fs.readFile(templatePath, "utf8"),
  fs.readFile(dataPath, "utf8"),
]);
if (!template.includes("__DASHBOARD_DATA__")) throw new Error("Dashboard data placeholder is missing");
const data = JSON.parse(rawData);
const compact = {
  meta: data.meta,
  quality: data.quality,
  monthly: data.monthly.map((x) => [x.month, x.revenue, x.cost, x.profit, x.rows, x.pieces, x.weight, x.tickets, x.orders]),
  rollingWindows: data.rollingWindows,
  customers: data.customers.map((x) => [
    x.code,
    x.name || x.code,
    x.customerId || "",
    x.status,
    x.tier,
    x.department,
    x.sales,
    x.country,
    x.channel,
    x.product || "未填写",
    x.lastChannel || x.channel || "未填写",
    x.lastProduct || x.product || "未填写",
    x.topChannels || [],
    x.topProducts || [],
    x.productSeq || [],
    x.orderTrail || [],
    x.baseRevenue,
    x.baseProfit,
    x.baseOrders,
    x.currentRevenue,
    x.currentProfit,
    x.currentOrders,
    x.changeRate,
    x.margin,
    x.firstMonth,
    x.lastMonth,
    x.activeMonths,
    x.monthly.map((m) => [m.month, m.revenue, m.profit, m.orders]),
  ]),
};
const safeData = JSON.stringify(compact).replaceAll("</script", "<\\/script");
const output = template.replace("__DASHBOARD_DATA__", safeData);
await fs.mkdir(path.dirname(outputPath), { recursive: true });
await fs.writeFile(outputPath, output, "utf8");
console.log(JSON.stringify({ outputPath, bytes: Buffer.byteLength(output), customers: compact.customers.length }));
