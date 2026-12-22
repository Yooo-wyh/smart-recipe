# 源代码归档说明

本目录是期末提交包要求的 `源代码/` 归档副本，由 `scripts/sync_source.py` 从仓库根目录同步生成，与根目录源码逐字节一致（见 `_manifest.json`）。

- 运行入口：仓库根目录的 `app.py`（参见 `05_运行说明.md`）。
- 核心 NLP 模块：`backend/nlp/`。
- 数据文件：仓库根目录 `data/`（含 `data/eval/` 评测集）。
- 评测脚本：`scripts/eval_nlp.py`、`scripts/evaluate.py`。
- 图表生成：`scripts/generate_figures.py`。

修改根目录源码后请运行 `python scripts/sync_source.py` 重新同步本目录。
