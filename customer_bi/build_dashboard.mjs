/**
 * 构建「首屏轻量 + 客户核心异步 + 轨迹详情按需」看板。
 * - web/index.html：summary
 * - web/data/customers.json：全量客户核心（含月度，不含下单轨迹等重字段）
 * - web/data/customers-detail.json：orderTrail / productSeq / top*（点详情再加载）
 */
import fs from "node:fs/promises";
import path from "node:path";

const templatePath = process.argv[2] || "customer_bi/dashboard_template.html";
const dataPath = process.argv[3] || "customer_bi/output/dashboard_data.json";
const outDir = process.argv[4] || "customer_bi/web";
const legacyPath =
  process.argv[5] || "customer_bi/output/客户经营BI看板_2025全年对比2026截至0801.html";

const [template, rawData] = await Promise.all([
  fs.readFile(templatePath, "utf8"),
  fs.readFile(dataPath, "utf8"),
]);
if (!template.includes("__DASHBOARD_DATA__")) {
  throw new Error("Dashboard data placeholder is missing");
}

const data = JSON.parse(rawData);

// 核心行：去掉轨迹类重字段，保留筛选/KPI/月度所需全部口径
const customers = data.customers.map((x) => [
  x.code,
  x.status,
  x.tier,
  x.department,
  x.sales,
  x.country,
  x.channel,
  x.product || "未填写",
  x.lastChannel || x.channel || "未填写",
  x.lastProduct || x.product || "未填写",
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
]);

const details = {};
for (const x of data.customers) {
  details[x.code] = {
    topChannels: x.topChannels || [],
    topProducts: x.topProducts || [],
    productSeq: x.productSeq || [],
    orderTrail: x.orderTrail || [],
  };
}

const activeByMonth = {};
for (const c of data.customers) {
  for (const m of c.monthly || []) {
    if ((m.orders || 0) > 0) activeByMonth[m.month] = (activeByMonth[m.month] || 0) + 1;
  }
}

const monthly = data.monthly.map((x) => [
  x.month,
  x.revenue,
  x.cost,
  x.profit,
  x.rows,
  x.pieces,
  x.weight,
  x.tickets,
  x.orders,
  activeByMonth[x.month] || 0,
]);

const uniq = (field) =>
  [...new Set(data.customers.map((x) => x[field]).filter(Boolean))].sort((a, b) =>
    String(a).localeCompare(String(b), "zh-CN")
  );

const overview = {
  baseCustomers: data.customers.filter((c) => (c.baseOrders || 0) > 0).length,
  currentCustomers: data.customers.filter((c) => (c.currentOrders || 0) > 0).length,
  baseRevenue: data.customers.reduce((s, c) => s + (c.baseRevenue || 0), 0),
  currentRevenue: data.customers.reduce((s, c) => s + (c.currentRevenue || 0), 0),
  baseProfit: data.customers.reduce((s, c) => s + (c.baseProfit || 0), 0),
  currentProfit: data.customers.reduce((s, c) => s + (c.currentProfit || 0), 0),
};

const filters = {
  department: uniq("department"),
  country: uniq("country"),
  channel: uniq("channel"),
};

function pack(payload) {
  return JSON.stringify(payload).replaceAll("</script", "<\\/script");
}

const summary = {
  meta: data.meta,
  quality: data.quality,
  monthly,
  rollingWindows: data.rollingWindows,
  filters,
  overview,
  customersUrl: "data/customers.json",
  customersDetailUrl: "data/customers-detail.json",
  customersCount: customers.length,
  loadMode: "async-customers",
};

// 离线单文件仍带齐字段（兼容双击打开）
const embeddedCustomers = data.customers.map((x) => [
  x.code,
  x.status,
  x.tier,
  x.department,
  x.sales,
  x.country,
  x.channel,
  x.product || "未填写",
  x.lastChannel || x.channel || "未填写",
  x.lastProduct || x.product || "未填写",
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
]);
const embedded = {
  ...summary,
  customersUrl: "",
  customersDetailUrl: "",
  loadMode: "embedded",
  customers: embeddedCustomers,
  details,
};

const dataDir = path.join(outDir, "data");
await fs.mkdir(dataDir, { recursive: true });
const htmlPath = path.join(outDir, "index.html");
const customersPath = path.join(dataDir, "customers.json");
const detailPath = path.join(dataDir, "customers-detail.json");

await Promise.all([
  fs.writeFile(htmlPath, template.replace("__DASHBOARD_DATA__", pack(summary)), "utf8"),
  fs.writeFile(customersPath, JSON.stringify(customers), "utf8"),
  fs.writeFile(detailPath, JSON.stringify(details), "utf8"),
  fs.writeFile(legacyPath, template.replace("__DASHBOARD_DATA__", pack(embedded)), "utf8"),
]);

console.log(
  JSON.stringify({
    htmlPath,
    customersPath,
    detailPath,
    legacyPath,
    htmlBytes: Buffer.byteLength(await fs.readFile(htmlPath)),
    customersBytes: Buffer.byteLength(await fs.readFile(customersPath)),
    detailBytes: Buffer.byteLength(await fs.readFile(detailPath)),
    customersCount: customers.length,
  })
);
