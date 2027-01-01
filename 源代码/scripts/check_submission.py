"""期末项目提交前检查。

检查内容：
1. 00–09 文档与源代码/data/results/figures/期中材料目录是否齐全；
2. 01_课程设计报告.md 九章结构与图片引用是否可定位、图片数是否 ≥10；
3. 03/04 交互记录轮次 1–161 是否连续对应；
4. 所有 Markdown 本地链接/图片路径是否可打开，文档是否含模板残留词或绝对路径；
5. .env / data/*.db 是否被 Git 忽略、是否误入版本库；
6. 项目文本中是否出现明显的 API Key 模式；
7. USDA 数据表与离线评测集是否可解析、规模是否合理；
8. 源代码/ 归档副本是否与根目录源码一致；
9. results/ 下关键结果文件是否齐全且 JSON 可解析。

用法：
    python scripts/check_submission.py
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED = [
    "00_提交清单.md",
    "01_课程设计报告.md",
    "02_个人理解与技术决策说明.md",
    "03_人机交互记录.md",
    "04_原始对话导出.md",
    "05_运行说明.md",
    "06_数据与标注说明.md",
    "07_评测报告.md",
    "08_演示说明.md",
    "09_诚信声明.md",
    "README.md",
    "app.py",
    "config.py",
    "requirements.txt",
    "requirements-dev.txt",
    ".env.example",
    ".gitignore",
    "源代码/README.md",
    "源代码/_manifest.json",
    "源代码/app.py",
    "源代码/backend/nlp/extractor.py",
    "源代码/backend/nlp/retriever.py",
    "源代码/backend/nlp/allergen.py",
    "源代码/backend/nlp/scope.py",
    "源代码/backend/nlp/text_norm.py",
    "backend/nlp/extractor.py",
    "backend/nlp/retriever.py",
    "backend/nlp/allergen.py",
    "backend/nlp/scope.py",
    "backend/nlp/text_norm.py",
    "backend/recipe_service.py",
    "backend/food_data.py",
    "templates/index.html",
    "static/js/app.js",
    "static/css/style.css",
    "tests/test_api.py",
    "tests/test_llm_client.py",
    "tests/test_food_data.py",
    "tests/test_nlp.py",
    "scripts/eval_nlp.py",
    "scripts/evaluate.py",
    "scripts/generate_figures.py",
    "scripts/build_walkthrough_summary.py",
    "scripts/build_usda_food_table.py",
    "scripts/sync_source.py",
    "scripts/build_interaction_exports.py",
    "data/food_mapping_zh_en.csv",
    "data/food_composition_usda.json",
    "data/eval/README.md",
    "data/eval/ingredient_extraction.jsonl",
    "data/eval/food_matching.jsonl",
    "data/eval/allergen_detection.jsonl",
    "data/eval/scope_classification.jsonl",
    "data/eval/constraint_validation.jsonl",
    "results/nlp_eval_summary.json",
    "results/nlp_eval_predictions.csv",
    "results/nlp_eval_errors.json",
    "results/nlp_eval.log",
    "results/performance.json",
    "results/data_version.json",
    "results/demo_plan_summary.json",
    "results/demo_plan_detail.json",
    "results/walkthrough_summary.json",
    "results/llm_eval_summary.json",
    "results/llm_eval_detail.json",
    "results/llm_eval_run.log",
    "results/test_run_log.txt",
    "results/historical_llm_eval.json",
    "figures/fig_01_pipeline.png",
    "figures/fig_12_nutrient_ratio.png",
    "figures/fig_13_walkthrough.png",
    "figures/screenshots/01-home.png",
    "期中材料/需求分析.md",
    "期中材料/课程设计.md",
    "期中材料/人机交互报告.md",
    "期中材料/走查清单.md",
    "期中材料/走查记录表.csv",
    "期中材料/走查可用性问卷.csv",
]

RESULTS_JSON = [
    "results/nlp_eval_summary.json",
    "results/nlp_eval_errors.json",
    "results/performance.json",
    "results/data_version.json",
    "results/demo_plan_summary.json",
    "results/demo_plan_detail.json",
    "results/walkthrough_summary.json",
    "results/llm_eval_summary.json",
    "results/llm_eval_detail.json",
    "results/historical_llm_eval.json",
]

KEY_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"pk-[A-Za-z0-9]{20,}"),
    re.compile(r"7p7[A-Za-z0-9]{20,}"),
]
TEMPLATE_RESIDUE = ["TBD", "待补充", "填写须知", "学生填写版", "请填写"]
ABSOLUTE_PATH_RE = re.compile(r"[A-Za-z]:\\Users\\|/Users/|/home/")
SKIP_DIRS = {
    ".git", "__pycache__", ".pytest_cache", ".venv", ".cache",
    "源代码", "期中材料", "改进要求", "figures", "results",
}
SKIP_FILES = {".env", "recipe.db"}


def _rel(path):
    return str(path.relative_to(ROOT)).replace("\\", "/")


def _git(args):
    try:
        return subprocess.run(
            ["git"] + args,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None


def check_required():
    missing = [name for name in REQUIRED if not (ROOT / name).exists()]
    print("== 必需文件与目录 ==")
    if missing:
        for name in missing:
            print("  MISSING", name)
    else:
        print("  OK")
    return not missing


def _markdown_files():
    return sorted(ROOT.glob("*.md"))


def check_markdown_links():
    print("== Markdown 本地链接与图片 ==")
    missing = []
    for path in _markdown_files():
        text = path.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target = target.split("#", 1)[0].strip()
            if not target:
                continue
            if not (ROOT / target).exists():
                missing.append("{} -> {}".format(_rel(path), target))
    if missing:
        for item in missing:
            print("  BROKEN", item)
    else:
        print("  OK")
    return not missing


def check_report_structure():
    print("== 报告九章与引用图片 ==")
    ok = True
    report = ROOT / "01_课程设计报告.md"
    text = report.read_text(encoding="utf-8")
    for index, chapter in enumerate(
        ["第一章", "第二章", "第三章", "第四章", "第五章", "第六章", "第七章", "第八章", "第九章"],
        start=1,
    ):
        if "## " + chapter not in text:
            print("  MISSING chapter:", chapter)
            ok = False
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    figure_images = {item for item in images if item.startswith("figures/")}
    if len(figure_images) < 10:
        print("  TOO FEW figures in 01 report:", len(figure_images))
        ok = False
    for image in sorted(set(images)):
        if not (ROOT / image).exists():
            print("  MISSING image:", image)
            ok = False
    if ok:
        print("  OK: 9 chapters, {} images referenced in report".format(len(set(images))))
    return ok


def check_interaction_rounds():
    print("== 03/04 交互记录轮次 ==")
    ok = True
    record = (ROOT / "03_人机交互记录.md").read_text(encoding="utf-8")
    raw = (ROOT / "04_原始对话导出.md").read_text(encoding="utf-8")
    # v2.0: 原第一阶段 1–81 无原始平台导出，仅保留有原始会话日志支撑的原第二阶段 82–161
    expected = list(range(82, 162))
    raw_heads = re.findall(r"^## 轮次 (\d+)｜([^｜]+)｜", raw, re.M)
    numbers = [int(item[0]) for item in raw_heads]
    if numbers != expected:
        print("  04 raw export rounds not continuous 82..161, got", len(numbers))
        ok = False
    table_rows = re.findall(r"^\| (\d+) \| \d{2}:\d{2} \| (?:我|模型) \|", record, re.M)
    second_heads = re.findall(r"^#### 轮次 (\d+)｜", record, re.M)
    record_numbers = [int(item) for item in table_rows] + [int(item) for item in second_heads]
    if sorted(record_numbers) != expected:
        print("  03 record rounds not continuous 82..161, got", len(record_numbers))
        ok = False
    if any(not item[1].strip() for item in raw_heads):
        print("  04 raw export has empty timestamps")
        ok = False
    # 附录 B 补充交互 B1–B23 应同时出现在 03 与 04
    for label, text in (("03", record), ("04", raw)):
        bnums = sorted(set(int(x) for x in re.findall(r"^### 补充轮次 B(\d+)｜", text, re.M)))
        if bnums != list(range(1, 24)):
            print("  {} supplement B1..B23 missing/incomplete: {}".format(label, len(bnums)))
            ok = False
    if ok:
        print("  OK: 80 retained rounds (82..161) in both 03 and 04 + B1..B23, timestamps present")
    return ok


def check_doc_hygiene():
    print("== 文档模板残留与绝对路径 ==")
    findings = []
    for path in _markdown_files():
        if path.name == "README.md":
            continue
        text = path.read_text(encoding="utf-8")
        for residue in TEMPLATE_RESIDUE:
            if residue in text:
                findings.append("{} 含模板残留词: {}".format(_rel(path), residue))
        if ABSOLUTE_PATH_RE.search(text):
            findings.append("{} 含绝对路径".format(_rel(path)))
    if findings:
        for item in findings:
            print("  FOUND", item)
    else:
        print("  OK")
    return not findings


def check_ignore():
    print("== 敏感文件忽略 ==")
    ok = True
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in [".env", "data/*.db"]:
        if pattern not in gitignore:
            print("  MISSING .gitignore pattern:", pattern)
            ok = False
    result = _git(["check-ignore", "-q", ".env"])
    if result is not None and result.returncode != 0:
        print("  .env is NOT ignored by Git")
        ok = False
    tracked = _git(["ls-files", "--error-unmatch", ".env"])
    if tracked is not None and tracked.returncode == 0:
        print("  .env is tracked by Git")
        ok = False
    if ok:
        print("  OK")
    return ok


def check_key_patterns():
    print("== 明显 Key 模式 ==")
    findings = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        if path.suffix.lower() not in {
            ".py", ".js", ".md", ".json", ".csv", ".txt", ".ini", ".example", ".yml", ".yaml", "",
        }:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in KEY_PATTERNS:
            if pattern.search(text):
                findings.append(_rel(path))
                break
    if findings:
        for name in sorted(set(findings)):
            print("  FOUND key-like string:", name)
    else:
        print("  OK")
    return not findings


def check_data_files():
    print("== USDA 营养表与离线评测集 ==")
    ok = True
    path = ROOT / "data" / "food_composition_usda.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("items") or []
        if len(items) < 30:
            print("  TOO FEW USDA items:", len(items))
            ok = False
    except (OSError, ValueError) as exc:
        print("  BROKEN USDA:", exc)
        return False
    expected_min = {
        "ingredient_extraction.jsonl": 30,
        "food_matching.jsonl": 50,
        "allergen_detection.jsonl": 30,
        "scope_classification.jsonl": 30,
        "constraint_validation.jsonl": 10,
    }
    for name, minimum in expected_min.items():
        eval_path = ROOT / "data" / "eval" / name
        try:
            rows = [
                json.loads(line)
                for line in eval_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except (OSError, ValueError) as exc:
            print("  BROKEN eval:", name, exc)
            ok = False
            continue
        if len(rows) < minimum:
            print("  TOO FEW samples:", name, len(rows))
            ok = False
        splits = {row.get("split") for row in rows}
        if splits != {"dev", "test"}:
            print("  BAD split values:", name, splits)
            ok = False
    if ok:
        print("  OK: USDA {} items; 5 eval files parsed".format(len(items)))
    return ok


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_source_sync():
    print("== 源代码/ 同步一致性 ==")
    manifest_path = ROOT / "源代码" / "_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files") or {}
    except (OSError, ValueError) as exc:
        print("  BROKEN manifest:", exc)
        return False
    problems = []
    for relative, expected_hash in files.items():
        source = ROOT / relative
        copy = ROOT / "源代码" / relative
        if not source.exists() or not copy.exists():
            problems.append("missing " + relative)
            continue
        if _sha256(source) != expected_hash:
            problems.append("source changed (re-run sync_source.py): " + relative)
        if _sha256(copy) != expected_hash:
            problems.append("copy mismatch: " + relative)
    if problems:
        for item in problems[:20]:
            print("  ", item)
    else:
        print("  OK: {} files synchronized".format(len(files)))
    return not problems


def check_results_files():
    print("== results/ 结果文件 ==")
    ok = True
    for name in RESULTS_JSON:
        path = ROOT / name
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print("  BROKEN JSON:", name, exc)
            ok = False
    if ok:
        print("  OK: {} JSON result files parsed".format(len(RESULTS_JSON)))
    return ok


def main():
    checks = [
        check_required(),
        check_markdown_links(),
        check_report_structure(),
        check_interaction_rounds(),
        check_doc_hygiene(),
        check_ignore(),
        check_key_patterns(),
        check_data_files(),
        check_source_sync(),
        check_results_files(),
    ]
    if all(checks):
        print("\n提交前检查通过。")
        return 0
    print("\n提交前检查未通过，请处理上面的问题。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
