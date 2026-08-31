import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outDir = "customer_bi/delivery/客户经营BI分析与升级方案包_内部机密";
const outPath = `${outDir}/02_客户经营BI指标口径与实施清单.xlsx`;
await fs.mkdir(outDir, { recursive: true });

const wb = Workbook.create();
const colors = {
  navy: "#174C54", teal: "#28747A", green: "#2C7A5F", red: "#A33F35",
  gold: "#C28A32", light: "#EEF3F3", paleRed: "#FAECE9", paleGold: "#FAF4E8",
  ink: "#172A2E", muted: "#64777B", line: "#DCE5E6", white: "#FFFFFF",
};

function title(sheet, text, subtitle, endCol) {
  sheet.showGridLines = false;
  sheet.getRange(`A1:${endCol}1`).merge();
  sheet.getRange("A1").values = [[text]];
  sheet.getRange("A1").format = { fill: colors.navy, font: { bold: true, color: colors.white, size: 18 }, rowHeight: 34, verticalAlignment: "center" };
  sheet.getRange(`A2:${endCol}2`).merge();
  sheet.getRange("A2").values = [[subtitle]];
  sheet.getRange("A2").format = { fill: colors.light, font: { color: colors.muted, size: 10 }, rowHeight: 25, verticalAlignment: "center" };
  sheet.freezePanes.freezeRows(4);
}

function writeTable(sheet, startRow, headers, rows, tableName, widths) {
  const endRow = startRow + rows.length;
  const endColIndex = headers.length - 1;
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  const endCol = letters[endColIndex];
  sheet.getRange(`A${startRow}:${endCol}${endRow}`).values = [headers, ...rows];
  const header = sheet.getRange(`A${startRow}:${endCol}${startRow}`);
  header.format = { fill: colors.teal, font: { bold: true, color: colors.white }, rowHeight: 26, verticalAlignment: "center", wrapText: true };
  const body = sheet.getRange(`A${startRow}:${endCol}${endRow}`);
  body.format.borders = { insideHorizontal: { style: "thin", color: colors.line }, bottom: { style: "thin", color: colors.line } };
  body.format.verticalAlignment = "center";
  body.format.wrapText = true;
  for (let i = 0; i < widths.length; i++) sheet.getRange(`${letters[i]}:${letters[i]}`).format.columnWidth = widths[i];
  const table = sheet.tables.add(`A${startRow}:${endCol}${endRow}`, true, tableName);
  table.style = "TableStyleMedium2";
  table.showFilterButton = true;
  return { endRow, endCol };
}

const summary = wb.worksheets.add("方案总览");
title(summary, "客户经营BI数据可信度与升级方案", "内部机密 | 方案日期 2026-08-04 | 原始CSV不在本工作簿中", "H");
summary.getRange("A4:H4").values = [["核心判断", "源数据汇总", "期间口径", "筛选联动", "客户归属", "流失原因", "隐私", "推荐动作"]];
summary.getRange("A4:H4").format = { fill: colors.teal, font: { bold: true, color: colors.white }, rowHeight: 26, verticalAlignment: "center", wrapText: true };
summary.getRange("A5:H5").values = [["整体金额可追溯，但筛选与期间口径存在失真", "基本可信，仍需财务对账", "1-7月状态和层级需动态重算", "月度图和滑动窗口未完全联动", "新增客户大量缺少当前归属", "只能判断流失候选", "映射表必须单独保管", "先做数据可信化与明细穿透"]];
summary.getRange("A5:H5").format = { fill: colors.paleGold, font: { color: colors.ink, bold: true }, rowHeight: 58, verticalAlignment: "center", wrapText: true };
summary.getRange("A4:H5").format.borders = { preset: "all", style: "thin", color: colors.line };
summary.getRange("A:A").format.columnWidth = 24;
summary.getRange("B:H").format.columnWidth = 19;

summary.getRange("A8:D8").values = [["已确认量化影响", "数值", "含义", "处理优先级"]];
summary.getRange("A8:D8").format = { fill: colors.navy, font: { bold: true, color: colors.white }, rowHeight: 25 };
summary.getRange("A9:D13").values = [
  ["匿名外部客户", 15849, "HTML内匿名客户总量", "参考"],
  ["1-7月状态错配客户", 3167, "全年固定状态与1-7月动态状态不一致", "P0"],
  ["1-7月层级错配客户", 775, "全年层级与1-7月基准收入层级不一致", "P0"],
  ["1-7月新增客户", 6150, "基期无业务、当前期有业务", "参考"],
  ["新增客户无部门归属", 4415, "因归属只读取2025订单", "P1"],
];
summary.getRange("A8:D13").format.borders = { preset: "all", style: "thin", color: colors.line };
summary.getRange("B9:B13").format.numberFormat = "#,##0";
summary.getRange("A:A").format.columnWidth = 27;
summary.getRange("C:C").format.columnWidth = 44;
summary.getRange("D:D").format.columnWidth = 14;
summary.getRange("A16:H16").merge();
summary.getRange("A16").values = [["使用边界：当前看板可查看公司整体规模；修复前，不应用筛选后的图表直接判定部门绩效、客户流失责任或销售跟进优先级。"]];
summary.getRange("A16").format = { fill: colors.paleRed, font: { bold: true, color: colors.red }, rowHeight: 34, wrapText: true, verticalAlignment: "center" };

const issues = wb.worksheets.add("问题清单");
title(issues, "已确认问题清单", "问题按数据安全、指标口径和展示一致性排序", "G");
writeTable(issues, 4,
  ["优先级", "问题类型", "问题描述", "数据证据/影响", "根因", "建议处理", "验收测试"],
  [
    ["P0", "隐私", "输出目录存在包含真实客户ID和名称的检查文件或预览", "若共享整个目录会泄露客户身份", "临时明文未自动隔离和删除", "机密附件独立目录；临时文件自动清理", "扫描交付目录不含JSON/NDJSON/真实客户预览"],
    ["P0", "筛选联动", "月度销售额、利润和订单图使用全公司月度汇总", "筛选后KPI变化但图表不变", "图表直接读取DATA.monthly", "从筛选后的客户月度数据重新聚合", "逐个筛选条件验证KPI、图表、明细同值"],
    ["P0", "期间口径", "1-7月仍按全年状态筛选", "3,167个客户状态不一致", "状态在生成阶段固定", "状态按选择期间动态计算", "全年与1-7月状态样本自动比对"],
    ["P0", "客户层级", "1-7月仍使用2025全年收入层级", "775个客户层级不一致", "层级在生成阶段固定", "按所选基期收入动态分层", "边界值和期间切换测试"],
    ["P1", "客户归属", "部门、销售、国家和渠道只从2025记录取值", "新增客户大量显示未填写", "归属统计仅限BASE_MONTHS", "保存基期、当前期和最新归属", "新增客户归属完整率与样本核验"],
    ["P1", "指标真实性", "客户趋势使用订单数除以12的客户指数", "并非真实客户数", "月度载荷缺少活跃客户字段", "按月去重计算真实活跃客户", "月度客户数与订单明细去重对账"],
    ["P1", "滑动窗口", "滑动窗口忽略顶部筛选", "选部门或渠道后窗口数字不变", "预先计算全公司窗口", "按筛选后的客户活动实时计算", "筛选前后窗口结果变化且可对账"],
    ["P2", "数据质量展示", "重复订单标签未明确是外部业务口径", "可能被理解为全源数据重复", "内部账户排除后才计算", "标签注明外部业务口径", "口径说明与计算顺序一致"],
  ], "IssuesTable", [10, 15, 36, 32, 28, 34, 36]);
issues.getRange("A5:A12").conditionalFormats.add("containsText", { text: "P0", format: { fill: colors.paleRed, font: { bold: true, color: colors.red } } });
issues.getRange("A5:A12").conditionalFormats.add("containsText", { text: "P1", format: { fill: colors.paleGold, font: { bold: true, color: colors.gold } } });

const metrics = wb.worksheets.add("指标口径");
title(metrics, "统一指标口径", "所有指标必须随期间、客户集合和筛选条件一致重算", "H");
writeTable(metrics, 4,
  ["指标", "业务定义", "计算口径", "基期/当前期", "可筛选维度", "显示要求", "判断类型", "注意事项"],
  [
    ["基期客户数", "基准期间产生有效订单的去重客户", "COUNT DISTINCT 客户ID", "用户选择", "全部", "显示期间和样本数", "数据事实", "排除内部账户和空客户ID"],
    ["当前客户数", "当前期间产生有效订单的去重客户", "COUNT DISTINCT 客户ID", "用户选择", "全部", "与基期并列", "数据事实", "不完整月份单独提示"],
    ["留存客户", "基期和当前期均有业务", "基期客户集合∩当前客户集合", "动态", "全部", "数量、比例和明细", "规则判断", "随期间切换重算"],
    ["新增客户", "基期无业务、当前期有业务", "当前集合-基期集合", "动态", "全部", "数量、收入、利润、复购", "规则判断", "使用当前期归属"],
    ["流失候选", "基期有业务、当前期无业务", "基期集合-当前集合", "动态", "全部", "必须显示候选字样", "规则判断", "不能等同已流失"],
    ["销售额", "有效订单销售额合计", "SUM 销售额", "动态", "全部", "金额、变化额、变化率", "数据事实", "负值与冲销单独标记"],
    ["利润", "有效订单利润合计", "SUM 利润", "动态", "全部", "金额、变化额、变化率", "数据事实", "与销售额和成本关系对账"],
    ["利润率", "利润占销售额比例", "利润/销售额", "动态", "全部", "分母为零显示空", "数据事实", "禁止简单平均客户利润率"],
    ["客户层级", "按基期销售额划分A/B/C/D", "A≥20万；B 15-20万；C 10-15万；D<10万", "动态基期", "全部", "标注分层期间", "规则判断", "新增客户可单列当前层级"],
    ["真实活跃客户", "当月产生有效订单的去重客户", "月度COUNT DISTINCT 客户ID", "按月", "全部", "折线图", "数据事实", "禁止使用客户指数"],
    ["客户留存率", "基期客户中当前仍有业务的比例", "留存客户/基期客户", "动态", "全部", "数量与金额分开", "规则判断", "分母为零显示空"],
    ["销售额流失率", "流失候选的基期销售额占比", "候选基期销售额/全部基期销售额", "动态", "全部", "同时显示金额", "规则判断", "可为负时需解释冲销"],
    ["滑动窗口留存", "连续两个不重叠窗口的客户留存", "前窗集合与后窗集合比较", "6月/12月", "全部", "窗口起止日期", "规则判断", "每月向前滚动"],
  ], "MetricsTable", [18, 35, 36, 16, 24, 27, 15, 34]);

const dimensions = wb.worksheets.add("分析维度");
title(dimensions, "多维分析字典", "维度必须显示有效样本量、缺失率，并支持下钻至匿名客户和订单", "G");
writeTable(dimensions, 4,
  ["维度组", "字段/层级", "主要问题", "建议指标", "归属口径", "下钻路径", "数据风险"],
  [
    ["组织", "一级/二级/三级部门", "哪个组织贡献增长或流失损失？", "客户、收入、利润、留存、流失金额", "基期/当前/最新可切换", "部门→销售→客户→订单", "历史归属可能被覆盖"],
    ["销售", "业务员、员工状态、入职日期、区域", "销售组合、客户集中度和风险如何？", "客户数、人均业绩、新增复购、流失候选", "责任按基期，当前业绩按当前", "业务员→客户→订单", "人员调岗或离职"],
    ["客户", "客户归属、推广方式、团队账户", "客户来源和账户结构是否影响留存？", "复购率、利润率、生命周期、集中度", "按期间", "来源→客户→订单", "同集团多账号未合并"],
    ["业务产品", "业务类型、供应商", "哪些产品或供应商带来规模和利润？", "收入、利润、利润率、客户数", "按订单", "业务类型→供应商→客户→订单", "字段缺失或命名不统一"],
    ["渠道运输", "渠道、运输方式", "渠道结构和利润质量如何？", "订单、货量、收入、利润、留存", "按订单/期间主渠道", "渠道→客户→订单", "渠道取值需标准化"],
    ["市场线路", "起运地、起运城市、目的国家、机场、航司", "哪些线路增长、萎缩或亏损？", "收入、利润、货量、客户数、集中度", "按订单", "国家→机场→航司→客户→订单", "部分订单字段为空"],
    ["财务", "销售额、成本、利润、利润率", "规模增长是否带来利润？", "金额、变化额、变化率、负利润", "按订单", "指标→客户→订单", "冲销、零值和负值"],
    ["业务量", "订单、票数、件数、货量", "增长来自价格还是业务量？", "数量、单票收入、单位货量利润", "按订单/月", "趋势→客户→订单", "票数可能为小数"],
  ], "DimensionsTable", [15, 28, 36, 33, 28, 34, 30]);

const customer360 = wb.worksheets.add("客户360设计");
title(customer360, "客户360与订单穿透设计", "所有客户身份默认匿名；真实身份仅通过独立机密映射表还原", "F");
writeTable(customer360, 4,
  ["页面区域", "字段/指标", "展示方式", "计算/来源", "交互", "隐私要求"],
  [
    ["身份与状态", "匿名客户编号、状态、风险级别、层级", "顶部摘要", "动态期间引擎", "点击状态看判断依据", "不显示真实名称"],
    ["规模利润", "销售额、成本、利润、利润率、订单、票数、件数、货量", "基期/当前对比卡", "订单汇总", "点击卡片下钻订单", "匿名导出"],
    ["生命周期", "首单、末单、合作月数、活跃月份", "时间轴", "订单日期", "切换1/3/6/12个月", "日期可展示"],
    ["频率风险", "平均/中位间隔、距末单天数、停运倍数、下降率", "风险证据区", "客户月度快照", "查看触发规则", "标记为模型判断"],
    ["组织归属", "基期、当前、最新部门和业务员", "三列对比", "期间内主归属", "切换责任口径", "业务员匿名化"],
    ["产品市场", "业务类型、供应商、渠道、运输、国家、机场、航司", "排行和占比", "订单明细", "点击筛选订单", "低样本提示"],
    ["月度趋势", "收入、利润、订单、真实活跃状态", "组合趋势图", "客户月度汇总", "区间缩放", "无真实身份"],
    ["订单明细", "脱敏订单号、日期、组织、市场、财务和业务量", "可筛选表格", "订单事实层", "排序、分页、匿名导出", "不得带映射字段"],
  ], "Customer360Table", [18, 42, 24, 30, 28, 25]);

const roadmap = wb.worksheets.add("实施路线");
title(roadmap, "实施路线与责任清单", "建议先可信化，再穿透，再扩展风险模型与原因闭环", "G");
writeTable(roadmap, 4,
  ["阶段", "优先级", "工作包", "关键交付", "完成标准", "建议责任角色", "状态"],
  [
    ["阶段1", "P0", "源数据对账与统一指标引擎", "对账表、动态状态/层级、统一筛选", "KPI、图表、明细同口径", "数据分析/开发", "待开始"],
    ["阶段1", "P0", "隐私生成流程整改", "临时文件隔离与自动删除", "交付目录仅保留授权文件", "开发/数据安全", "待开始"],
    ["阶段2", "P1", "客户360", "客户摘要、趋势、归属、风险证据", "任一结论可解释", "产品/分析/开发", "待开始"],
    ["阶段2", "P1", "订单穿透", "KPI和图表下钻订单", "明细汇总与点击指标一致", "开发/测试", "待开始"],
    ["阶段3", "P1", "组织市场多维分析", "部门、销售、产品、渠道和线路", "各维度合计对平", "分析/业务", "待开始"],
    ["阶段4", "P2", "客户风险模型", "出货周期、LRFMP、萎缩预警", "规则可配置、样本可校准", "分析/销售管理", "待开始"],
    ["阶段5", "P2", "流失原因闭环", "询价、异常、合同、账单、跟进数据", "候选到确认原因可追踪", "业务/系统/分析", "待开始"],
  ], "RoadmapTable", [12, 10, 35, 34, 34, 22, 14]);
roadmap.getRange("G5:G100").dataValidation = { rule: { type: "list", values: ["待开始", "进行中", "已完成", "阻塞"] } };
roadmap.getRange("G5:G100").conditionalFormats.add("containsText", { text: "已完成", format: { fill: "#E7F4EE", font: { color: colors.green, bold: true } } });
roadmap.getRange("G5:G100").conditionalFormats.add("containsText", { text: "阻塞", format: { fill: colors.paleRed, font: { color: colors.red, bold: true } } });

const acceptance = wb.worksheets.add("验收清单");
title(acceptance, "验收与测试清单", "每项应保存测试证据；失败时不得将看板标记为经营决策可用", "G");
writeTable(acceptance, 4,
  ["编号", "验收领域", "验收项", "通过标准", "测试方法", "结果", "备注/证据"],
  [
    ["A01", "总额对账", "销售额、成本、利润逐级对账", "CSV=客户汇总=月度汇总=看板", "自动对账+抽样", "未测试", ""],
    ["A02", "客户订单", "客户数和订单数去重口径", "与明细去重结果一致", "自动测试", "未测试", ""],
    ["A03", "期间切换", "全年与1-7月状态重算", "状态与所选期间一致", "构造样本+全量比对", "未测试", ""],
    ["A04", "客户层级", "层级随基期变化", "阈值边界和期间均正确", "单元测试", "未测试", ""],
    ["A05", "筛选联动", "层级/状态/部门/国家/渠道", "KPI、趋势、窗口、明细同步", "浏览器交互测试", "未测试", ""],
    ["A06", "活跃客户", "月度真实活跃客户", "与订单客户去重一致", "自动对账", "未测试", ""],
    ["A07", "归属", "新增客户当前归属", "有当期归属字段时不得显示未填写", "全量质量检查", "未测试", ""],
    ["A08", "滑动窗口", "筛选后的窗口重算", "窗口明细与客户集合一致", "样本+交互测试", "未测试", ""],
    ["A09", "下钻", "KPI/图表到订单明细", "下钻明细合计等于源指标", "浏览器自动测试", "未测试", ""],
    ["A10", "隐私", "HTML和匿名导出不含真实身份", "客户ID/名称/业务员真实值扫描为零", "静态扫描", "未测试", ""],
    ["A11", "交付目录", "无明文临时映射", "不存在JSON、NDJSON和真实客户预览", "文件清单检查", "未测试", ""],
    ["A12", "移动端", "390px无横向溢出和遮挡", "核心页面可浏览", "截图和像素检查", "未测试", ""],
  ], "AcceptanceTable", [10, 17, 38, 38, 28, 14, 35]);
acceptance.getRange("F5:F100").dataValidation = { rule: { type: "list", values: ["未测试", "通过", "失败", "不适用"] } };
acceptance.getRange("F5:F100").conditionalFormats.add("containsText", { text: "通过", format: { fill: "#E7F4EE", font: { color: colors.green, bold: true } } });
acceptance.getRange("F5:F100").conditionalFormats.add("containsText", { text: "失败", format: { fill: colors.paleRed, font: { color: colors.red, bold: true } } });

const sources = wb.worksheets.add("来源与边界");
title(sources, "来源、版本与数据边界", "本表不包含真实客户明细；真实映射仅存在独立机密附件", "F");
writeTable(sources, 4,
  ["项目", "值", "期间/日期", "来源类型", "用途", "说明"],
  [
    ["原始订单数据", "v_订单信息_202608031945.csv", "2025-01至2026-08", "本地私密CSV", "订单、客户和财务分析", "不打包、不外传"],
    ["原始分析意图", "客户流失率与年度经营分析维度汇总.md", "2026-08-04前", "需求文档", "分析框架与字段建议", "作为附件保留"],
    ["当前匿名看板", "客户经营BI看板_2025全年对比2026截至0801.html", "生成于2026-08-04", "离线HTML", "查看当前成果", "含匿名客户，不含真实名称"],
    ["客户映射", "客户匿名编号映射表.xlsx", "生成于2026-08-04", "内部机密Excel", "匿名编号还原", "不得与HTML公开分发"],
    ["方案版本", "V1.0", "2026-08-04", "方案", "升级实施", "口径修复后更新版本"],
    ["数据事实", "源数据可直接计算", "动态", "证据等级", "销售额、利润、订单等", "必须可下钻"],
    ["规则判断", "按明确规则计算", "动态", "证据等级", "留存、流失候选、层级", "必须显示定义"],
    ["需人工确认", "当前数据不足", "动态", "证据等级", "真实流失原因、合同和服务问题", "由销售或业务确认"],
  ], "SourcesTable", [20, 45, 20, 22, 30, 40]);

wb.comments.setSelf({ displayName: "Internal Analytics" });
wb.comments.addThread({ cell: summary.getRange("A16") }, "当前看板的限制说明。修复统一指标引擎前，不建议用于绩效归责。");

const exported = await SpreadsheetFile.exportXlsx(wb);
await exported.save(outPath);

for (const name of ["方案总览", "问题清单", "指标口径", "分析维度", "客户360设计", "实施路线", "验收清单", "来源与边界"]) {
  const preview = await wb.render({ sheetName: name, autoCrop: "all", scale: 1, format: "png" });
  await fs.writeFile(`customer_bi/package_build/${name}.png`, new Uint8Array(await preview.arrayBuffer()));
}

const inspect = await wb.inspect({ kind: "sheet,table", maxChars: 12000, tableMaxRows: 5, tableMaxCols: 8 });
await fs.writeFile("customer_bi/package_build/workbook_inspect.ndjson", inspect.ndjson, "utf8");
const errors = await wb.inspect({ kind: "match", searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A", options: { useRegex: true, maxResults: 100 }, summary: "formula error scan" });
await fs.writeFile("customer_bi/package_build/workbook_errors.ndjson", errors.ndjson, "utf8");
console.log(outPath);
