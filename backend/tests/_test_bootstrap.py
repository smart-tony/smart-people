"""测试隔离启动：把 weeks.db / hot.db 重定向到临时目录，绝不污染生产库。

每个测试进程导入本模块时，分配一个独立临时目录并通过 env 注入：
  WEEKS_DB_PATH -> db._db_path() 读取
  HOT_DB_PATH   -> hot_store._hot_db_path() 读取
db/hot_store 按「路径」维度各自初始化 schema，临时库会被自动建表。

unittest 与 pytest 两种 runner 均生效（只要测试文件在顶部 import 本模块）。
"""
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="mn_test_db_"))
os.environ.setdefault("WEEKS_DB_PATH", str(_TMP / "weeks.db"))
os.environ.setdefault("HOT_DB_PATH", str(_TMP / "hot.db"))
# 测试绝不触发企微推送（settings 加载 .env 前先占位，setdefault 不会被 .env 覆盖）
os.environ.setdefault("SMOKE_NOTIFY_ON_EVENT", "false")
os.environ.setdefault("SMOKE_DAILY_PUSH", "false")
# 单测默认关闭定稿 LLM 整批判重，避免无网络时卡住；需要测判重的用例自行 unset
os.environ.setdefault("FEATURED_DISABLE_LLM_DEDUPE", "1")
