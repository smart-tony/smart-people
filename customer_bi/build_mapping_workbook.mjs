import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const inputPath = process.argv[2] || "customer_bi/output/customer_mapping.json";
const outputPath = process.argv[3] || "customer_bi/output/客户匿名编号映射表.xlsx";
const previewPath = process.argv[4] || "customer_bi/output/customer-mapping-preview.png";
const rows = JSON.parse(await fs.readFile(inputPath, "utf8"));

const codes = new Set(rows.map((row) => row.anonymous_customer_code));
const ids = new Set(rows.map((row) => row.customer_id));
if (codes.size !== rows.length || ids.size !== rows.length) {
  throw new Error("Mapping contains duplicate anonymous codes or customer IDs");
}

const workbook = Workbook.create();
const sheet = workbook.worksheets.add("客户匿名映射");
sheet.showGridLines = false;
sheet.getRange("A1:G1").values = [[
  "匿名客户编号", "真实客户ID", "真实客户名称", "首次账单月份",
  "最后账单月份", "映射生成日期", "映射版本",
]];
sheet.getRangeByIndexes(1, 0, rows.length, 7).values = rows.map((row) => [
  row.anonymous_customer_code, row.customer_id, row.customer_name,
  row.first_billing_month, row.last_billing_month, row.mapping_created_at,
  row.mapping_version,
]);
sheet.getRange(`A1:G${rows.length + 1}`).format.font = { name: "Arial", size: 10 };
sheet.getRange("A1:G1").format = {
  fill: "#174C54",
  font: { bold: true, color: "#FFFFFF", name: "Arial", size: 10 },
  horizontalAlignment: "center",
  verticalAlignment: "center",
  rowHeight: 28,
  borders: { preset: "outside", style: "thin", color: "#174C54" },
};
sheet.getRange(`A2:G${rows.length + 1}`).format.borders = {
  insideHorizontal: { style: "thin", color: "#E1E7E8" },
};
sheet.getRange(`A2:B${rows.length + 1}`).format.numberFormat = "@";
sheet.getRange(`D2:F${rows.length + 1}`).format.numberFormat = "@";
sheet.getRange(`A1:G${rows.length + 1}`).format.rowHeight = 22;
sheet.getRange("A:A").format.columnWidth = 16;
sheet.getRange("B:B").format.columnWidth = 20;
sheet.getRange("C:C").format.columnWidth = 28;
sheet.getRange("D:E").format.columnWidth = 15;
sheet.getRange("F:F").format.columnWidth = 15;
sheet.getRange("G:G").format.columnWidth = 11;
sheet.freezePanes.freezeRows(1);
sheet.tables.add(`A1:G${rows.length + 1}`, true, "CustomerMappingTable").style = "TableStyleMedium2";

const inspection = await workbook.inspect({
  kind: "table",
  range: "客户匿名映射!A1:G8",
  include: "values",
  tableMaxRows: 8,
  tableMaxCols: 7,
  maxChars: 5000,
});
console.log(inspection.ndjson);

await fs.mkdir(path.dirname(outputPath), { recursive: true });
const preview = await workbook.render({ sheetName: "客户匿名映射", range: "A1:G18", scale: 1.5, format: "png" });
await fs.writeFile(previewPath, new Uint8Array(await preview.arrayBuffer()));
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputPath);
console.log(JSON.stringify({ outputPath, previewPath, rows: rows.length }));
