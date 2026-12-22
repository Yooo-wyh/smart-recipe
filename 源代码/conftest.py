"""pytest 全局配置。

确保项目根目录在 sys.path 中，这样 tests/ 目录下的测试
无论从哪个工作目录启动（命令行或 IDE），都能正确
`from app import create_app`、`from backend ... import ...`。
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
