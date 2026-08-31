#!/usr/bin/env python3
"""拆分匿名可分享包与机密映射包，并以 UTF-8 文件名重新打包 zip。"""
import shutil
import zipfile
from pathlib import Path

DELIVERY = Path("/Users/z/Documents/BOSS_zhang/customer_bi/delivery")
SRC = DELIVERY / "客户经营BI分析与升级方案包_内部机密"
ANON_DIR = DELIVERY / "客户经营BI分析匿名包_可分享"
SECRET_DIR = DELIVERY / "客户映射机密包_严格机密"

ANON_FILES = ["00_阅读说明与隐私边界.txt", "01_客户经营BI数据可信度与升级设计方案.docx",
              "02_客户经营BI指标口径与实施清单.xlsx", "03_当前客户经营BI看板_匿名版.html",
              "05_原始分析意图与维度汇总.md"]
SECRET_FILES = ["04_客户匿名编号映射表_内部机密.xlsx"]

ANON_MANIFEST = """00_本包说明.txt
00_阅读说明与隐私边界.txt
01_客户经营BI数据可信度与升级设计方案.docx
02_客户经营BI指标口径与实施清单.xlsx
03_当前客户经营BI看板_匿名版.html
05_原始分析意图与维度汇总.md
文件清单.txt

说明：真实客户映射表不在本包，见「客户映射机密包_严格机密」。
"""


def write_readme(path, text):
    path.write_text(text, encoding="utf-8")


def make_dir(dst, files, readme_name, readme_text, manifest=None):
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for f in files:
        s = SRC / f
        if s.exists():
            shutil.copy2(s, dst / f)
    write_readme(dst / readme_name, readme_text)
    if manifest is not None:
        write_readme(dst / "文件清单.txt", manifest)


def zip_utf8(src_dir, zip_path):
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src_dir.iterdir()):
            if p.is_file():
                z.write(p, p.name, compress_type=zipfile.ZIP_DEFLATED)


anon_readme = """客户经营BI分析匿名包（可分享）
版本：V1.1  日期：2026-08-04
保密等级：可分享（匿名）

本包只含匿名数据，不含真实客户ID、真实客户名称或真实业务员身份。
真实客户映射在另一独立机密包中，不得与本包一起对外发送。

已修复口径问题：
- 客户状态与层级按所选期间动态计算，切换口径自动重算
- 月度图随筛选实时聚合，与KPI同口径
- 客户趋势为真实月度活跃客户数，不再使用订单/12的伪指数
- 当前期截至2026-07完整月，2026-08不完整已排除
- 滑动窗口按当前筛选客户实时计算

使用边界：流失候选不等于已确认流失；筛选后图表可用于经营观察。
"""

secret_readme = """客户匿名编号映射表（严格机密）
版本：V1.1  日期：2026-08-04
保密等级：严格机密

本文件含真实客户ID与真实客户名称，仅授权人员可使用。
- 不得与匿名看板HTML一起公开发送
- 不得上传公共网盘或外部系统
- 从看板导出的客户或订单明细默认保持匿名，真实身份还原需单独权限
"""

make_dir(ANON_DIR, ANON_FILES, "00_本包说明.txt", anon_readme, manifest=ANON_MANIFEST)
make_dir(SECRET_DIR, SECRET_FILES, "00_本包说明.txt", secret_readme)

zip_utf8(ANON_DIR, DELIVERY / "客户经营BI分析匿名包_可分享.zip")
zip_utf8(SECRET_DIR, DELIVERY / "客户映射机密包_严格机密.zip")

# 删除旧的混合包与旧zip
old_zip = DELIVERY / "客户经营BI分析与升级方案包_内部机密.zip"
if old_zip.exists():
    old_zip.unlink()

print("OK")
print("匿名包:", list(ANON_DIR.iterdir()))
print("机密包:", list(SECRET_DIR.iterdir()))
print("zips:", [p.name for p in DELIVERY.glob("*.zip")])
