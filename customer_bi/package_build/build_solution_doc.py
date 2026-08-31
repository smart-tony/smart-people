from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "customer_bi" / "delivery" / "客户经营BI分析与升级方案包_内部机密"
DOCX = OUT / "01_客户经营BI数据可信度与升级设计方案.docx"

NAVY = "174C54"
TEAL = "28747A"
GOLD = "C28A32"
RED = "A33F35"
GREEN = "2C7A5F"
INK = "172A2E"
MUTED = "64777B"
LIGHT = "EEF3F3"
PALE_GOLD = "FAF4E8"
PALE_RED = "FAECE9"


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_font(run, size=10.5, color=INK, bold=False, italic=False, name="Arial Unicode MS"):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Arial Unicode MS")
    run._element.rPr.rFonts.set(qn("w:ascii"), name)
    run._element.rPr.rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.bold = bold
    run.italic = italic


def add_text(doc, text, size=10.5, color=INK, bold=False, italic=False, after=5, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    set_font(p.add_run(text), size=size, color=color, bold=bold, italic=italic)
    return p


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    set_font(p.add_run(text), size=10.2)
    return p


def add_number(doc, text):
    p = doc.add_paragraph(style="List Number")
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    set_font(p.add_run(text), size=10.2)
    return p


def heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt({1: 15, 2: 11, 3: 8}[level])
    p.paragraph_format.space_after = Pt({1: 7, 2: 5, 3: 3}[level])
    run = p.add_run(text)
    set_font(run, size={1: 16, 2: 13, 3: 11.5}[level], color=NAVY if level < 3 else TEAL, bold=True)
    return p


def callout(doc, label, text, kind="info"):
    fills = {"info": LIGHT, "risk": PALE_RED, "warn": PALE_GOLD}
    colors = {"info": NAVY, "risk": RED, "warn": GOLD}
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(6.45)
    cell = table.cell(0, 0)
    set_cell_shading(cell, fills[kind])
    set_cell_margins(cell, 130, 160, 130, 160)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    set_font(p.add_run(label + "  "), size=10.5, color=colors[kind], bold=True)
    set_font(p.add_run(text), size=10.3, color=INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_table(doc, headers, rows, widths=None, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = "Table Grid"
    if widths:
        for idx, width in enumerate(widths):
            table.columns[idx].width = Inches(width)
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for idx, value in enumerate(headers):
        cell = hdr.cells[idx]
        set_cell_shading(cell, NAVY)
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run(value), size=9.2, color="FFFFFF", bold=True)
    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            cell = cells[idx]
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if row_index % 2:
                set_cell_shading(cell, "F7F9F9")
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            set_font(p.add_run(str(value)), size=font_size)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)
    return table


def configure_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = "Arial Unicode MS"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Arial Unicode MS")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.15
    for style_name in ("List Bullet", "List Bullet 2", "List Number"):
        style = doc.styles[style_name]
        style.font.name = "Arial Unicode MS"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Arial Unicode MS")
        style.font.size = Pt(10.2)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    doc = Document()
    configure_styles(doc)
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.35)
    section.footer_distance = Inches(0.35)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(header.add_run("客户经营BI升级方案 | 内部机密"), size=8.5, color=MUTED)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(footer.add_run("仅限内部授权人员使用 · 不得与匿名看板一并对外分发真实客户映射"), size=8, color=MUTED)

    add_text(doc, "客户经营 BI 数据可信度与升级设计方案", size=26, color=NAVY, bold=True, after=5)
    add_text(doc, "2025全年基准与2026当前期客户经营分析 | 方案包说明", size=13, color=TEAL, bold=True, after=14)
    add_table(doc, ["项目", "内容"], [
        ["文档性质", "内部经营分析与BI升级实施方案"],
        ["数据范围", "订单信息明细；2025-01至2026-08（2026年8月仅含不完整数据）"],
        ["隐私等级", "内部机密；看板匿名化，真实客户映射单独保存"],
        ["方案日期", "2026-08-04"],
        ["交付目标", "建立可追溯、同口径、可钻取的客户经营BI体系"],
    ], widths=[1.35, 5.1], font_size=9.5)

    callout(doc, "核心结论", "当前公司级销售额、利润和客户汇总可追溯到订单明细，但筛选、期间切换、客户状态、客户层级及新增客户归属存在口径不一致。现有版本可用于查看整体规模，不应直接作为筛选后经营决策的最终依据。", "warn")

    heading(doc, "1. 方案目标与管理问题", 1)
    add_text(doc, "本方案将现有离线看板升级为一套数字可追溯、定义可解释、明细可穿透的客户经营分析工具，重点回答以下问题：")
    for item in [
        "哪些客户留存、萎缩、预警或成为流失候选，判断依据是什么？",
        "客户数量、销售额、利润和订单变化分别由哪些客户、部门、销售、市场和渠道造成？",
        "新增客户是否形成复购，重点客户是否正在降低频率或利润质量？",
        "每个管理结论能否下钻到匿名客户，再追溯到构成该数字的订单？",
        "哪些结论是数据事实，哪些是规则模型，哪些必须由销售人员确认？",
    ]:
        add_bullet(doc, item)

    heading(doc, "2. 当前数据可信度评估", 1)
    add_table(doc, ["评估层", "当前判断", "主要依据", "管理含义"], [
        ["源数据汇总", "基本可信，需财务对账", "销售额、成本、利润、订单和客户均由订单明细汇总", "可观察公司整体规模"],
        ["固定期间计算", "部分可信", "全年汇总清晰；1-7月指标可计算", "必须让状态和层级随期间重算"],
        ["筛选联动", "存在失真", "月度图和滑动窗口未使用筛选后的客户集合", "筛选后的图表不能直接决策"],
        ["客户状态", "存在失真", "状态固定按2025全年与2026当前期生成", "1-7月状态筛选会错配"],
        ["客户归属", "新增客户明显缺失", "部门、销售、国家、渠道仅从2025订单取值", "新增客户分析不完整"],
        ["流失原因", "不能判断", "缺少合同、异常、报价和销售跟进数据", "只能称流失候选，不得称已流失"],
    ], widths=[1.05, 1.15, 2.45, 1.8], font_size=8.8)

    heading(doc, "3. 已确认的问题与影响", 1)
    add_table(doc, ["优先级", "问题", "已量化影响", "处理原则"], [
        ["P0", "输出目录残留真实客户明文检查文件", "可能暴露全部客户ID和名称", "机密附件隔离；生成后自动删除临时明文"],
        ["P0", "月度图不响应全局筛选", "KPI与图表可能不同口径", "所有组件统一基于筛选后的订单或客户集合计算"],
        ["P0", "1-7月仍使用全年客户状态", "3,167个客户状态不一致", "状态按所选基准期和当前期动态计算"],
        ["P0", "1-7月仍使用全年客户层级", "775个客户层级不一致", "层级按所选期间基准销售额动态计算"],
        ["P1", "新增客户缺少当前归属", "6,150个1-7月新增客户中，4,415个无部门归属", "基期归属与当前归属分开保存"],
        ["P1", "客户指数不是客户数", "当前为订单数除以12", "改为真实月度活跃客户去重数"],
        ["P1", "滑动窗口忽略筛选", "部门、层级、国家筛选不生效", "按筛选结果实时计算窗口指标"],
    ], widths=[0.55, 2.05, 1.85, 2.0], font_size=8.5)

    callout(doc, "判断边界", "“流失候选”仅表示基准期有业务、当前期无业务。没有超过正常出货周期、销售确认、合同状态或账户迁移证据时，不得表述为“客户已流失”。", "risk")

    heading(doc, "4. 推荐的数据与指标架构", 1)
    add_number(doc, "订单事实层：保留每条有效订单的日期、客户、组织、市场、渠道、收入、成本、利润、件数、货量和票数。")
    add_number(doc, "客户月度快照层：按客户与月份汇总销售额、利润、订单、票数、最近交易和归属变化。")
    add_number(doc, "动态指标层：根据用户选择的基期、当前期和筛选条件重新计算状态、层级、留存和增长。")
    add_number(doc, "经营展示层：总览、留存、价值风险、组织销售、市场线路、滑动窗口、客户360和订单穿透。")
    add_number(doc, "隐私隔离层：HTML只包含匿名编号；真实映射Excel单独保管，不进入公开交付目录。")

    heading(doc, "5. 统一口径设计", 1)
    add_table(doc, ["指标", "建议定义", "动态规则"], [
        ["基期客户", "所选基准期间内至少有一笔有效订单的去重客户", "随期间和筛选条件变化"],
        ["留存客户", "基期有业务且当前期仍有业务", "按所选两个期间实时重算"],
        ["新增客户", "基期无业务且当前期有业务", "当前组织与市场归属优先"],
        ["流失候选", "基期有业务且当前期无业务", "显示判断依据和待确认状态"],
        ["客户层级", "A≥20万元；B为15-20万元；C为10-15万元；D低于10万元", "默认按所选基期销售额重算"],
        ["主要归属", "按期间内销售额最高的部门/业务员/国家/渠道", "同时保存基期、当前期和最新归属"],
        ["真实活跃客户", "当月存在有效订单的去重客户数", "禁止使用订单指数替代"],
        ["滑动窗口", "连续两个不重叠窗口，每月向前滚动", "按当前筛选集合重新计算"],
    ], widths=[1.15, 3.3, 2.0], font_size=8.8)

    heading(doc, "6. 看板模块设计", 1)
    modules = [
        ("经营总览", "客户、订单、销售额、成本、利润、利润率；同比变化；真实月度活跃客户；增长来源瀑布图"),
        ("客户留存与生命周期", "新增、活跃、增长、萎缩、低频风险、流失预警、流失候选、召回；状态判断依据"),
        ("客户价值与风险", "LRFMP、销售额与利润层级、集中度、重点风险客户、预计损失金额和跟进优先级"),
        ("组织与销售", "一级/二级/三级部门、业务员、团队账户、员工状态、推广方式；业绩、留存、流失和利润质量"),
        ("产品市场与线路", "业务类型、供应商、渠道、运输方式、目的国家、机场、航司、起运地；有效样本量与缺失率"),
        ("滑动窗口", "6个月和可扩展12个月窗口；客户、收入、利润留存；部门、销售、渠道可筛选"),
        ("客户360", "匿名客户画像、趋势、首末单、活跃周期、主要归属、主要产品线路、风险触发因素和数据完整度"),
        ("订单穿透", "从任意KPI或图表跳转至构成该数字的订单明细；支持筛选、排序和匿名导出"),
        ("数据质量中心", "源数据对账、重复、缺失、负值、零值、期间完整性、口径版本和异常样本"),
    ]
    add_table(doc, ["模块", "核心内容"], modules, widths=[1.55, 4.9], font_size=9.1)

    heading(doc, "7. 客户360与订单明细字段", 1)
    heading(doc, "7.1 客户360", 2)
    for item in [
        "身份与归属：匿名客户编号、基期/当前/最新部门与业务员、客户归属、团队账户。",
        "规模与利润：销售额、成本、利润、利润率、订单、票数、件数、货量及同比变化。",
        "生命周期：首次订单、最后订单、合作月数、活跃月份、最近1/3/6/12个月表现。",
        "频率与风险：平均及中位出货间隔、距末单天数、停运倍数、频率与收入下降幅度。",
        "市场与产品：主要业务类型、渠道、运输方式、国家、机场、航司和供应商。",
        "证据说明：每个状态展示计算公式、基期数据、当前期数据和待人工确认事项。",
    ]:
        add_bullet(doc, item)
    heading(doc, "7.2 订单穿透明细", 2)
    add_text(doc, "订单明细默认匿名显示客户和业务员，可按权限在独立映射文件中还原。建议字段如下：")
    add_table(doc, ["字段组", "字段"], [
        ["标识", "匿名客户编号、脱敏订单号、账单日期"],
        ["组织", "一级/二级/三级部门、匿名业务员、员工状态、区域、团队账户"],
        ["业务", "业务类型、供应商、渠道、运输方式、起运地、目的国家、机场、航司"],
        ["财务", "销售额、成本、利润、利润率"],
        ["业务量", "件数、货量、票数"],
        ["经营来源", "推广方式、客户归属、当月查价数"],
        ["质量标记", "重复订单、零/负销售额、零/负利润、字段缺失、数据不完整月份"],
    ], widths=[1.25, 5.2], font_size=9.1)

    heading(doc, "8. 数据安全与交付边界", 1)
    add_bullet(doc, "匿名BI HTML可在授权范围内分享，但不得与真实客户映射文件一起公开分发。")
    add_bullet(doc, "真实映射Excel、任何检查导出的NDJSON和包含真实名称的预览图片均视为内部机密。")
    add_bullet(doc, "原始CSV不进入本方案压缩包；刷新分析时仅在本机读取。")
    add_bullet(doc, "生成流程应使用临时目录保存明文映射，并在Excel生成和核验完成后自动删除。")
    add_bullet(doc, "导出订单或客户明细时默认保持匿名；真实身份还原需要单独权限。")

    heading(doc, "9. 实施路线", 1)
    add_table(doc, ["阶段", "工作内容", "输出", "验收重点"], [
        ["阶段1 数据可信化", "源数据对账；修复期间、状态、层级、归属和筛选联动", "统一指标引擎", "同一筛选下KPI、图表与明细完全一致"],
        ["阶段2 明细穿透", "客户360、订单级明细、图表点击钻取和匿名导出", "可追溯看板", "每个数字可落到客户和订单"],
        ["阶段3 多维经营", "组织、销售、产品、市场、线路、供应商与推广来源", "经营分析矩阵", "各维度合计与公司总额对平"],
        ["阶段4 风险模型", "出货周期、LRFMP、萎缩和预警规则", "客户风险评分", "模型判断有规则、有证据、可校准"],
        ["阶段5 原因闭环", "接入询价、异常、合同、账单和销售跟进", "真实流失原因体系", "数据判断与销售确认形成闭环"],
    ], widths=[0.8, 2.35, 1.3, 2.0], font_size=8.7)

    heading(doc, "10. 验收标准", 1)
    checks = [
        "源CSV、客户汇总、月度汇总和看板总额完成销售额、成本、利润、订单、票数逐级对账。",
        "切换全年与1-7月后，客户状态、层级、KPI、图表和明细全部使用同一期间。",
        "任何部门、业务员、国家、渠道筛选均同时影响KPI、趋势图、滑动窗口和导出明细。",
        "新增客户使用当前期归属，流失责任默认使用基期归属，并允许切换查看。",
        "客户趋势展示真实活跃客户数，不出现无数据依据的指数。",
        "每个KPI支持下钻，并且下钻明细汇总值与KPI一致。",
        "HTML不存在真实客户ID、客户名称或真实业务员身份。",
        "交付目录不存在明文映射JSON、NDJSON或真实客户预览图片。",
        "关键计算具备自动化测试，包括期间切换、筛选联动、状态重算、层级重算和隐私扫描。",
    ]
    for check in checks:
        add_bullet(doc, "□ " + check)

    heading(doc, "11. 方案包文件说明", 1)
    add_table(doc, ["文件", "用途", "隐私级别"], [
        ["01_客户经营BI数据可信度与升级设计方案.docx", "管理层方案、口径、架构和实施路线", "内部"],
        ["02_客户经营BI指标口径与实施清单.xlsx", "可筛选的指标、问题、维度、路线和验收清单", "内部"],
        ["03_当前客户经营BI看板_匿名版.html", "查看当前匿名看板成果", "授权分享"],
        ["04_客户匿名编号映射表_内部机密.xlsx", "真实客户ID、名称与匿名编号映射", "严格机密"],
        ["05_原始分析意图与维度汇总.md", "最初业务目标和分析维度", "内部"],
        ["00_阅读说明与隐私边界.txt", "打开顺序、隐私提示和文件边界", "内部"],
    ], widths=[3.0, 2.55, 0.9], font_size=8.7)

    callout(doc, "推荐决策", "先完成阶段1和阶段2，再扩展风险评分。只有在总额对账、期间口径和筛选联动全部通过后，才建议将看板用于部门绩效、客户流失责任或销售跟进优先级管理。", "info")

    doc.core_properties.title = "客户经营BI数据可信度与升级设计方案"
    doc.core_properties.subject = "客户经营分析、客户留存与流失候选、BI升级"
    doc.core_properties.author = "Internal Analytics"
    doc.core_properties.keywords = "客户经营, BI, 数据可信度, 客户留存, 流失候选"
    doc.save(DOCX)
    print(DOCX)


if __name__ == "__main__":
    build()
