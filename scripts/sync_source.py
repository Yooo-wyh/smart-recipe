"""把仓库根目录的源代码同步到提交规范要求的 源代码/ 目录。

源代码/ 是提交包内的归档副本，与根目录源码逐字节一致；运行入口仍是根目录 app.py。
用法：
    python scripts/sync_source.py
"""
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "源代码"

TOP_FILES = [
    "app.py",
    "config.py",
    "requirements.txt",
    "requirements-dev.txt",
    ".env.example",
    ".flake8",
    "pytest.ini",
    "conftest.py",
]
DIRECTORIES = ["backend", "templates", "static", "scripts", "tests"]
IGNORE_NAMES = {"__pycache__", ".pytest_cache"}
IGNORE_SUFFIXES = {".pyc", ".pyo"}


def iter_source_files():
    for name in TOP_FILES:
        path = ROOT / name
        if path.exists():
            yield path
    for directory in DIRECTORIES:
        base = ROOT / directory
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in IGNORE_NAMES for part in path.parts):
                continue
            if path.suffix in IGNORE_SUFFIXES:
                continue
            yield path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    manifest = {}
    for source in iter_source_files():
        relative = source.relative_to(ROOT)
        destination = TARGET / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        manifest[str(relative).replace("\\", "/")] = sha256(source)
    readme = (
        "# 源代码归档说明\n\n"
        "本目录是期末提交包要求的 `源代码/` 归档副本，由 `scripts/sync_source.py` 从仓库根目录同步生成，"
        "与根目录源码逐字节一致（见 `_manifest.json`）。\n\n"
        "- 运行入口：仓库根目录的 `app.py`（参见 `05_运行说明.md`）。\n"
        "- 核心 NLP 模块：`backend/nlp/`。\n"
        "- 数据文件：仓库根目录 `data/`（含 `data/eval/` 评测集）。\n"
        "- 评测脚本：`scripts/eval_nlp.py`、`scripts/evaluate.py`。\n"
        "- 图表生成：`scripts/generate_figures.py`。\n\n"
        "修改根目录源码后请运行 `python scripts/sync_source.py` 重新同步本目录。\n"
    )
    (TARGET / "README.md").write_text(readme, encoding="utf-8")
    (TARGET / "_manifest.json").write_text(
        json.dumps(
            {
                "note": "sha256 of canonical source files at repository root",
                "files": manifest,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("已同步 {} 个源代码文件到 {}".format(len(manifest), TARGET))


if __name__ == "__main__":
    main()
