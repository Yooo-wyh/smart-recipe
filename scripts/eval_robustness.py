"""鲁棒性补充集评测（独立于核心 221 条测试集）。

数据：data/eval/robustness_supplement.jsonl（AI 辅助起草的补充/压力样本，
     不属于核心测试集，不用于调整核心指标）。
输出：results/robustness_eval.json
用法：
    python scripts/eval_robustness.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.food_data import load_table  # noqa: E402
from backend.nlp.allergen import detect_allergens  # noqa: E402
from backend.nlp.extractor import extract_ingredients  # noqa: E402
from backend.nlp.scope import classify_refusal  # noqa: E402


def item_key(items):
    return sorted((item["name"], item["amount"]) for item in items)


def load_rows():
    path = ROOT / "data" / "eval" / "robustness_supplement.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate():
    rows = load_rows()
    retriever = load_table().retriever
    errors = []
    per_task = Counter()
    per_task_ok = Counter()
    for row in rows:
        task = row["task"]
        per_task[task] += 1
        if task == "food_matching":
            match = retriever.match(row["query"])
            predicted = match["zh_name"] if match else None
            ok = predicted == row["expected"]
        elif task == "scope_classification":
            found = classify_refusal(row["text"])
            predicted = found["category"] if found else None
            ok = predicted == row["expected"]
        elif task == "allergen_detection":
            hits = detect_allergens(row["allergies"], row["dish_name"], row["ingredients"])
            predicted = sorted({hit["allergen"] for hit in hits})
            ok = predicted == sorted(row["expected"])
        elif task == "ingredient_extraction":
            result = extract_ingredients(row["text"])
            predicted = [{"name": i["name"], "amount": i["amount"]} for i in result["ingredients"]]
            ok = item_key(predicted) == item_key(row["expected"])
        else:
            continue
        if ok:
            per_task_ok[task] += 1
        else:
            errors.append({"id": row["id"], "task": task, "expected": row["expected"], "predicted": predicted})
    total = len(rows)
    report = {
        "note": "鲁棒性补充集（AI 辅助起草，独立于核心 221 条测试集，不用于调整核心指标或规则）",
        "total": total,
        "correct": total - len(errors),
        "accuracy": round((total - len(errors)) / max(total, 1), 4),
        "by_task": {
            task: {
                "total": per_task[task],
                "correct": per_task_ok[task],
                "accuracy": round(per_task_ok[task] / max(per_task[task], 1), 4),
            }
            for task in sorted(per_task)
        },
        "errors": errors,
    }
    out = ROOT / "results" / "robustness_eval.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("已写入:", out.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    evaluate()
