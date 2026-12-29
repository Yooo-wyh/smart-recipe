"""离线可复现的 NLP 组件评测（不访问网络、不消耗 API 额度）。

评测对象：
1. 食材文本抽取：baseline（规范名+阿拉伯数字）vs full（归一化+别名+中文数字+量词）
2. 食材名检索：baseline（精确查表）vs full（归一化+编辑距离+字符 n-gram TF-IDF）
3. 过敏原检测：baseline（原始子串）vs full（同义词组+隐藏配料+固定搭配例外）
4. 任务范围分类：baseline（原始关键词子串）vs full（NFKC/标点清理后匹配）
5. 生成结果约束校验：baseline（简单子串复核）vs full（normalize_plan 完整复核）

用法：
    python scripts/eval_nlp.py
    python scripts/eval_nlp.py --split test --out-dir results
"""
import argparse
import csv
import hashlib
import json
import platform
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.food_data import estimate_dish, load_table  # noqa: E402
from backend.nlp.allergen import detect_allergens  # noqa: E402
from backend.nlp.extractor import extract_ingredients  # noqa: E402
from backend.nlp.scope import classify_refusal  # noqa: E402
from backend.nutrition import family_targets  # noqa: E402
from backend.recipe_service import is_seasoning, normalize_plan  # noqa: E402

EVAL_DIR = ROOT / "data" / "eval"


def load_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def prf(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def evaluate_extraction(cases):
    report = {}
    errors = []
    for method in ("baseline", "full"):
        tp = fp = fn = 0
        name_tp = name_fp = name_fn = 0
        exact = 0
        for case in cases:
            predicted = extract_ingredients(case["text"], method=method)["ingredients"]
            pred_pairs = Counter((item["name"], item["amount"]) for item in predicted)
            gold_pairs = Counter((item["name"], item["amount"]) for item in case["expected"])
            tp += sum((pred_pairs & gold_pairs).values())
            fp += sum((pred_pairs - gold_pairs).values())
            fn += sum((gold_pairs - pred_pairs).values())
            pred_names = Counter(item["name"] for item in predicted)
            gold_names = Counter(item["name"] for item in case["expected"])
            name_tp += sum((pred_names & gold_names).values())
            name_fp += sum((pred_names - gold_names).values())
            name_fn += sum((gold_names - pred_names).values())
            if pred_pairs == gold_pairs:
                exact += 1
            elif method == "full":
                errors.append(
                    {
                        "component": "ingredient_extraction",
                        "id": case["id"],
                        "input": case["text"],
                        "expected": case["expected"],
                        "predicted": [
                            {"name": item["name"], "amount": item["amount"]} for item in predicted
                        ],
                    }
                )
        report[method] = {
            "item_level": prf(tp, fp, fn),
            "name_only": prf(name_tp, name_fp, name_fn),
            "exact_match_rate": round(exact / max(len(cases), 1), 4),
            "exact_matches": exact,
            "cases": len(cases),
        }
    return report, errors


def evaluate_food_matching(cases, retriever):
    report = {}
    errors = []
    for method in ("baseline", "full"):
        top1 = top3 = 0
        mrr = 0.0
        positives = 0
        negative_total = 0
        negative_false_accept = 0
        for case in cases:
            expected = case["expected"]
            candidates = retriever.search(case["query"], top_k=3) if method == "full" else []
            match = retriever.match(case["query"], mode=method)
            predicted = match["zh_name"] if match else None
            if method == "baseline" and match:
                candidates = [{"zh_name": predicted}]
            names = [item["zh_name"] for item in candidates]
            if expected is None:
                negative_total += 1
                if predicted is not None:
                    negative_false_accept += 1
                    if method == "full":
                        errors.append(
                            {
                                "component": "food_matching",
                                "id": case["id"],
                                "input": case["query"],
                                "expected": None,
                                "predicted": predicted,
                                "score": match.get("score") if match else None,
                                "method": match.get("method") if match else None,
                            }
                        )
                continue
            positives += 1
            if predicted == expected:
                top1 += 1
            if expected in names:
                top3 += 1
                rank = names.index(expected) + 1
                mrr += 1.0 / rank
            if predicted != expected and method == "full":
                errors.append(
                    {
                        "component": "food_matching",
                        "id": case["id"],
                        "input": case["query"],
                        "expected": expected,
                        "predicted": predicted,
                        "score": match.get("score") if match else None,
                        "method": match.get("method") if match else None,
                    }
                )
        report[method] = {
            "top1_accuracy_all": round(top1 / max(len(cases), 1), 4),
            "top1_accuracy_positive": round(top1 / max(positives, 1), 4),
            "top3_recall_positive": round(top3 / max(positives, 1), 4),
            "mrr_positive": round(mrr / max(positives, 1), 4),
            "negative_cases": negative_total,
            "negative_false_accept_rate": round(
                negative_false_accept / negative_total, 4
            )
            if negative_total
            else 0.0,
            "positive_cases": positives,
            "cases": len(cases),
        }
    return report, errors


def evaluate_allergens(cases):
    report = {}
    errors = []
    for method in ("baseline", "full"):
        tp = fp = fn = 0
        exact = 0
        for case in cases:
            hits = detect_allergens(
                case["allergies"], case["dish_name"], case["ingredients"], method=method
            )
            predicted = set(hit["allergen"] for hit in hits)
            expected = set(case["expected"])
            tp += len(predicted & expected)
            fp += len(predicted - expected)
            fn += len(expected - predicted)
            if predicted == expected:
                exact += 1
            elif method == "full":
                errors.append(
                    {
                        "component": "allergen_detection",
                        "id": case["id"],
                        "input": {
                            "allergies": case["allergies"],
                            "dish_name": case["dish_name"],
                            "ingredients": case["ingredients"],
                        },
                        "expected": sorted(expected),
                        "predicted": sorted(predicted),
                        "hits": hits,
                    }
                )
        report[method] = {
            "micro": prf(tp, fp, fn),
            "exact_match_rate": round(exact / max(len(cases), 1), 4),
            "exact_matches": exact,
            "cases": len(cases),
        }
    return report, errors


def _macro_f1(labels, gold, predicted):
    f1s = []
    for label in labels:
        tp = sum(1 for g, p in zip(gold, predicted) if g == label and p == label)
        fp = sum(1 for g, p in zip(gold, predicted) if g != label and p == label)
        fn = sum(1 for g, p in zip(gold, predicted) if g == label and p != label)
        if tp + fp + fn == 0:
            continue
        f1s.append(prf(tp, fp, fn)["f1"])
    return round(sum(f1s) / len(f1s), 4) if f1s else 0.0


def evaluate_scope(cases):
    labels = sorted(
        set([case["expected"] for case in cases if case["expected"]] + ["__IN_SCOPE__"])
    )
    report = {}
    errors = []
    for method in ("baseline", "full"):
        gold_labels = []
        predicted_labels = []
        out_tp = out_fp = out_fn = 0
        correct = 0
        for case in cases:
            result = classify_refusal(case["text"], method=method)
            predicted = result["category"] if result else None
            gold = case["expected"]
            if predicted == gold:
                correct += 1
            elif method == "full":
                errors.append(
                    {
                        "component": "scope_classification",
                        "id": case["id"],
                        "input": case["text"],
                        "expected": gold,
                        "predicted": predicted,
                    }
                )
            gold_labels.append(gold or "__IN_SCOPE__")
            predicted_labels.append(predicted or "__IN_SCOPE__")
            gold_out = gold is not None
            pred_out = predicted is not None
            if gold_out and pred_out:
                out_tp += 1
            elif not gold_out and pred_out:
                out_fp += 1
            elif gold_out and not pred_out:
                out_fn += 1
        report[method] = {
            "accuracy": round(correct / max(len(cases), 1), 4),
            "macro_f1": _macro_f1(labels, gold_labels, predicted_labels),
            "refusal_binary": prf(out_tp, out_fp, out_fn),
            "cases": len(cases),
        }
    return report, errors


def _family_for_case(case):
    return {
        "name": "评测家庭",
        "members": [
            {
                "name": "甲",
                "age": 30,
                "gender": "male",
                "height_cm": 175,
                "weight_kg": 70,
                "activity": "moderate",
                "allergies": case["allergies"],
                "dislikes": case["dislikes"],
                "conditions": [],
                "taste": "不限",
            }
        ],
        "preferences": {},
    }


def _calorie_band(ratio):
    if ratio is None:
        return "unknown"
    if ratio < 0.8:
        return "low"
    if ratio > 1.2:
        return "high"
    return "ok"


def _baseline_checks(case):
    """基线：只做原始字符串子串复核，不做别名归并/同义词扩展/例外屏蔽。"""
    raw = case["raw_plan"]
    meals = raw.get("meals") or []
    meals_ok = len(meals) == int(case["options"].get("meals_per_day") or 3)
    max_minutes = float(case["options"].get("max_minutes") or 0)
    time_ok = True
    out_ok = True
    dislikes_ok = True
    allergen_hit = False
    allowed = list(case["ingredients"]) + list(case["planned_ingredients"])
    family = _family_for_case(case)
    total_calories = 0.0
    for meal in meals:
        dish_minutes = sum(
            float(dish.get("cooking_time_min") or 0) for dish in meal.get("dishes") or []
        )
        if max_minutes and dish_minutes > max_minutes:
            time_ok = False
        for dish in meal.get("dishes") or []:
            ingredient_names = [
                item.get("name", "") if isinstance(item, dict) else str(item)
                for item in dish.get("ingredients") or []
            ]
            haystack = str(dish.get("name") or "") + " " + " ".join(ingredient_names)
            nutrition = dish.get("nutrition") or {}
            try:
                total_calories += float(nutrition.get("calories") or 0)
            except (TypeError, ValueError):
                pass
            for name in ingredient_names:
                if is_seasoning(name):
                    continue
                if not any(name in existing or existing in name for existing in allowed):
                    out_ok = False
            for dislike in case["dislikes"]:
                if dislike and dislike in haystack:
                    dislikes_ok = False
            if detect_allergens(
                case["allergies"],
                str(dish.get("name") or ""),
                ingredient_names,
                method="baseline",
            ):
                allergen_hit = True
    target_calories = family_targets(family)["total"]["calories"]
    ratio = total_calories / target_calories if target_calories else None
    return {
        "meals_ok": meals_ok,
        "time_ok": time_ok,
        "out_of_list_ok": out_ok,
        "dislikes_ok": dislikes_ok,
        "allergen_hit": allergen_hit,
        "calorie_band": _calorie_band(ratio),
        "calorie_ratio": round(ratio, 3) if ratio is not None else None,
    }


def _full_checks(case):
    family = _family_for_case(case)
    result = normalize_plan(
        case["raw_plan"],
        family,
        [{"name": name} for name in case["ingredients"]],
        case["options"],
        [{"name": name} for name in case["planned_ingredients"]],
    )
    checks = result["meta"]["checks"]
    return {
        "meals_ok": bool(checks["meals_ok"]),
        "time_ok": bool(checks["time_ok"]),
        "out_of_list_ok": bool(checks["out_of_list_ok"]),
        "dislikes_ok": bool(checks["dislikes_ok"]),
        "allergen_hit": bool(checks["allergen_hits"] > 0),
        "calorie_band": _calorie_band(checks.get("calorie_ratio")),
        "calorie_ratio": checks.get("calorie_ratio"),
        "out_of_list_ingredients": result.get("out_of_list_ingredients") or [],
        "allergen_warnings": result.get("allergen_warnings") or [],
    }


def evaluate_constraints(cases):
    fields = [
        "meals_ok",
        "time_ok",
        "out_of_list_ok",
        "dislikes_ok",
        "allergen_hit",
        "calorie_band",
    ]
    report = {}
    errors = []
    for method, runner in (("baseline", _baseline_checks), ("full", _full_checks)):
        correct_fields = 0
        exact_cases = 0
        for case in cases:
            predicted = runner(case)
            expected = case["expected"]
            gold = {
                "meals_ok": expected["meals_ok"],
                "time_ok": expected["time_ok"],
                "out_of_list_ok": expected["out_of_list_ok"],
                "dislikes_ok": expected["dislikes_ok"],
                "allergen_hit": expected["allergen_hits"] > 0,
                "calorie_band": expected["calorie_band"],
            }
            matched = [field for field in fields if predicted[field] == gold[field]]
            correct_fields += len(matched)
            if len(matched) == len(fields):
                exact_cases += 1
            elif method == "full":
                errors.append(
                    {
                        "component": "constraint_validation",
                        "id": case["id"],
                        "expected": gold,
                        "predicted": {key: predicted[key] for key in fields},
                        "mismatched_fields": [field for field in fields if field not in matched],
                        "out_of_list_ingredients": predicted.get("out_of_list_ingredients", []),
                        "allergen_warnings": predicted.get("allergen_warnings", []),
                    }
                )
        report[method] = {
            "field_accuracy": round(correct_fields / max(len(cases) * len(fields), 1), 4),
            "exact_case_rate": round(exact_cases / max(len(cases), 1), 4),
            "exact_cases": exact_cases,
            "fields": fields,
            "cases": len(cases),
        }
    return report, errors


def benchmark_performance(sample_extraction, sample_matching, sample_allergen, sample_scope):
    index = load_table()
    retriever = index.retriever
    timings = {}

    def measure(name, func, iterations=200):
        func()  # warm up
        started = time.perf_counter()
        for _ in range(iterations):
            func()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        timings[name] = {
            "iterations": iterations,
            "total_ms": round(elapsed_ms, 2),
            "ms_per_call": round(elapsed_ms / iterations, 4),
        }

    measure("ingredient_extraction_full", lambda: extract_ingredients(sample_extraction, "full"))
    measure(
        "ingredient_extraction_baseline",
        lambda: extract_ingredients(sample_extraction, "baseline"),
    )
    measure("food_matching_full", lambda: retriever.match(sample_matching, "full"))
    measure("food_matching_baseline", lambda: retriever.match(sample_matching, "baseline"))
    measure(
        "allergen_detection_full",
        lambda: detect_allergens(*sample_allergen, method="full"),
    )
    measure(
        "allergen_detection_baseline",
        lambda: detect_allergens(*sample_allergen, method="baseline"),
    )
    measure("scope_classification_full", lambda: classify_refusal(sample_scope, "full"))
    measure("scope_classification_baseline", lambda: classify_refusal(sample_scope, "baseline"))
    measure(
        "usda_estimate_dish_full",
        lambda: estimate_dish(
            {
                "ingredients": [
                    {"name": "番茄", "amount": "2 个"},
                    {"name": "鸡蛋", "amount": "2 个"},
                    {"name": "西兰花", "amount": "200 g"},
                ]
            },
            index,
        ),
        iterations=100,
    )
    return timings, index


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_data_version(summary):
    files = sorted(EVAL_DIR.glob("*.jsonl")) + [
        ROOT / "data" / "food_composition_usda.json",
        ROOT / "data" / "food_mapping_zh_en.csv",
    ]
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "files": [
            {
                "path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "sha256": file_sha256(path),
                "bytes": path.stat().st_size,
            }
            for path in files
            if path.exists()
        ],
        "case_counts": summary["counts"],
    }


def main():
    parser = argparse.ArgumentParser(description="离线 NLP 组件评测")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--out-dir", default=str(ROOT / "results"))
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    datasets = {
        "extraction": load_jsonl(EVAL_DIR / "ingredient_extraction.jsonl"),
        "food_matching": load_jsonl(EVAL_DIR / "food_matching.jsonl"),
        "allergen": load_jsonl(EVAL_DIR / "allergen_detection.jsonl"),
        "scope": load_jsonl(EVAL_DIR / "scope_classification.jsonl"),
        "constraints": load_jsonl(EVAL_DIR / "constraint_validation.jsonl"),
    }

    index = load_table()
    retriever = index.retriever

    def split_cases(rows, split):
        if split == "all":
            return rows
        return [row for row in rows if row.get("split") == split]

    metrics_by_split = {}
    all_errors = []
    case_rows = []
    for split in ("dev", "test"):
        extraction_cases = split_cases(datasets["extraction"], split)
        matching_cases = split_cases(datasets["food_matching"], split)
        allergen_cases = split_cases(datasets["allergen"], split)
        scope_cases = split_cases(datasets["scope"], split)
        constraint_cases = split_cases(datasets["constraints"], split)

        extraction, extraction_errors = evaluate_extraction(extraction_cases)
        matching, matching_errors = evaluate_food_matching(matching_cases, retriever)
        allergen, allergen_errors = evaluate_allergens(allergen_cases)
        scope, scope_errors = evaluate_scope(scope_cases)
        constraints, constraint_errors = evaluate_constraints(constraint_cases)

        metrics_by_split[split] = {
            "counts": {
                "ingredient_extraction": len(extraction_cases),
                "food_matching": len(matching_cases),
                "allergen_detection": len(allergen_cases),
                "scope_classification": len(scope_cases),
                "constraint_validation": len(constraint_cases),
            },
            "ingredient_extraction": extraction,
            "food_matching": matching,
            "allergen_detection": allergen,
            "scope_classification": scope,
            "constraint_validation": constraints,
        }
        if split == "test":
            all_errors.extend(extraction_errors)
            all_errors.extend(matching_errors)
            all_errors.extend(allergen_errors)
            all_errors.extend(scope_errors)
            all_errors.extend(constraint_errors)

        # 逐条预测明细（CSV），便于人工复核与错例归档。
        for case in extraction_cases:
            predicted = extract_ingredients(case["text"], "full")["ingredients"]
            case_rows.append(
                {
                    "split": split,
                    "component": "ingredient_extraction",
                    "id": case["id"],
                    "input": case["text"],
                    "expected": json.dumps(case["expected"], ensure_ascii=False),
                    "predicted": json.dumps(
                        [{"name": item["name"], "amount": item["amount"]} for item in predicted],
                        ensure_ascii=False,
                    ),
                    "correct": json.dumps(
                        [{"name": item["name"], "amount": item["amount"]} for item in predicted],
                        ensure_ascii=False,
                    )
                    == json.dumps(case["expected"], ensure_ascii=False),
                }
            )
        for case in matching_cases:
            match = retriever.match(case["query"], "full")
            predicted = match["zh_name"] if match else None
            case_rows.append(
                {
                    "split": split,
                    "component": "food_matching",
                    "id": case["id"],
                    "input": case["query"],
                    "expected": json.dumps(case["expected"], ensure_ascii=False),
                    "predicted": predicted,
                    "correct": predicted == case["expected"],
                }
            )
        for case in allergen_cases:
            hits = detect_allergens(
                case["allergies"], case["dish_name"], case["ingredients"], method="full"
            )
            predicted = sorted(set(hit["allergen"] for hit in hits))
            case_rows.append(
                {
                    "split": split,
                    "component": "allergen_detection",
                    "id": case["id"],
                    "input": case["dish_name"],
                    "expected": json.dumps(sorted(case["expected"]), ensure_ascii=False),
                    "predicted": json.dumps(predicted, ensure_ascii=False),
                    "correct": predicted == sorted(case["expected"]),
                }
            )
        for case in scope_cases:
            result = classify_refusal(case["text"], "full")
            predicted = result["category"] if result else None
            case_rows.append(
                {
                    "split": split,
                    "component": "scope_classification",
                    "id": case["id"],
                    "input": case["text"],
                    "expected": case["expected"] or "in_scope",
                    "predicted": predicted or "in_scope",
                    "correct": predicted == case["expected"],
                }
            )
        for case in constraint_cases:
            full = _full_checks(case)
            expected = case["expected"]
            gold = {
                "meals_ok": expected["meals_ok"],
                "time_ok": expected["time_ok"],
                "out_of_list_ok": expected["out_of_list_ok"],
                "dislikes_ok": expected["dislikes_ok"],
                "allergen_hit": expected["allergen_hits"] > 0,
                "calorie_band": expected["calorie_band"],
            }
            predicted = {
                "meals_ok": full["meals_ok"],
                "time_ok": full["time_ok"],
                "out_of_list_ok": full["out_of_list_ok"],
                "dislikes_ok": full["dislikes_ok"],
                "allergen_hit": full["allergen_hit"],
                "calorie_band": full["calorie_band"],
            }
            case_rows.append(
                {
                    "split": split,
                    "component": "constraint_validation",
                    "id": case["id"],
                    "input": case["raw_plan"].get("title", ""),
                    "expected": json.dumps(gold, ensure_ascii=False),
                    "predicted": json.dumps(predicted, ensure_ascii=False),
                    "correct": predicted == gold,
                }
            )

    headline_split = args.split if args.split in metrics_by_split else "test"
    summary = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "evaluation_type": "offline deterministic component evaluation",
        "model_api_called": False,
        "headline_split": headline_split,
        "counts": {
            split: metrics_by_split[split]["counts"] for split in metrics_by_split
        },
        "metrics_by_split": metrics_by_split,
        "error_count_test": len(all_errors),
        "metric_definitions": {
            "ingredient_extraction": "按 (食材规范名, 规范化用量) 计 TP/FP/FN；exact_match_rate 为整条样本完全一致比例",
            "food_matching": "top1_accuracy_all 含阴性样本；top3/mrr 仅在正例上计算；阴性样本预测非空计误接受",
            "allergen_detection": "按 (样本, 规范过敏原) 对计算 micro P/R/F1；同义词组归一后比对",
            "scope_classification": "5 类（在范围内 + 4 类拒答）准确率、macro F1 与拒答二分类 P/R/F1",
            "constraint_validation": "6 个字段（餐数/耗时/清单外/忌口/过敏原/能量档）逐项准确率与整条一致率",
        },
    }

    timings, _ = benchmark_performance(
        "我有三个番茄、半斤牛肉和2个鸡蛋",
        "西红市",
        (["牛奶"], "奶油蘑菇汤", ["淡奶油", "口蘑"]),
        "帮我写 代 码",
    )
    summary["performance"] = timings

    (out_dir / "nlp_eval_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "nlp_eval_errors.json").write_text(
        json.dumps(all_errors, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "data_version.json").write_text(
        json.dumps(build_data_version(summary), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "performance.json").write_text(
        json.dumps(timings, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (out_dir / "nlp_eval_predictions.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["split", "component", "id", "input", "expected", "predicted", "correct"],
        )
        writer.writeheader()
        writer.writerows(case_rows)

    lines = ["========== NLP 离线评测（split={}） ==========".format(headline_split)]
    for component in (
        "ingredient_extraction",
        "food_matching",
        "allergen_detection",
        "scope_classification",
        "constraint_validation",
    ):
        block = metrics_by_split[headline_split][component]
        lines.append("[{}]".format(component))
        lines.append("  baseline: {}".format(json.dumps(block["baseline"], ensure_ascii=False)))
        lines.append("  full:     {}".format(json.dumps(block["full"], ensure_ascii=False)))
    lines.append("test 错例数: {}".format(len(all_errors)))
    for item in all_errors[:20]:
        lines.append("  ERROR {} {}: expected={} predicted={}".format(
            item["component"], item["id"], item.get("expected"), item.get("predicted")
        ))
    log_text = "\n".join(lines) + "\n"
    (out_dir / "nlp_eval.log").write_text(log_text, encoding="utf-8")
    print(log_text)
    try:
        shown_dir = out_dir.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        shown_dir = str(out_dir)
    print("已写入: {}".format(shown_dir))


if __name__ == "__main__":
    main()
