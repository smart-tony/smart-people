from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt

fonts = ["PingFang SC", "Hiragino Sans GB", "Songti SC", "STSong", "SimSong", "Heiti SC", "Arial Unicode MS"]
doc = Document()
for font in fonts:
    p = doc.add_paragraph()
    r = p.add_run(f"{font}: 客户经营数据可信度与升级方案 2025 2026 BI")
    r.font.name = font
    r.font.size = Pt(16)
    r._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), font)
    r._element.rPr.rFonts.set(qn("w:hAnsi"), font)
    r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
doc.save("customer_bi/package_build/font_test.docx")
