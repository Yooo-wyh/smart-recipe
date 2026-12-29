"""计算第二标注人（独立复评）与原始标注之间的逐任务一致率与 Cohen's Kappa。

输入：标注复评/待标注/ 下由 prepare_annotation_sheet.py 生成、由第二标注人
填写的 5 个 CSV（id 列不变，只在标注列填写）。
输出：results/annotation_agreement.json
用法：
    python scripts/compute_annotation_agreement.py
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EVAL_DIR = ROOT / "data" / "eval"
SHEET_DIR = ROOT / "标注复评" / "待标注"
OUT = ROOT / "results" / "annotation_agreement.json"


def load_gold(name):
    rows = {}
    with (EVAL_DIR / name).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if row.get("split") == "test":
                rows[row["id"]] = row
    return rows


def read_sheet(name):
    path = SHEET_DIR / name
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def split_multi(value):
    raw = str(value or "").replace("；", ";").replace("，", ";").replace(",", ";").replace("、", ";")
    return [part.strip() for part in raw.split(";") if part.strip() and part.strip() not in {"无", "空", "null", "None"}]


def norm_amount(value):
    text = str(value or "").strip()
    text = text.replace("克", "g").replace("千克", "kg").replace("毫升", "ml")
    parts = text.split()
    if len(parts) == 2 and parts[0].isdigit():
        return "{} {}".format(parts[0], parts[1])
    return text


def parse_extraction(value):
    items = set()
    for chunk in split_multi(value):
        if "|" not in chunk:
            continue
        name, amount = chunk.split("|", 1)
        items.add((name.strip(), norm_amount(amount)))
    return items


def norm_food(value):
    text = str(value or "").strip()
    if text in {"", "无", "空", "null", "None", "否"}:
        return None
    return text


def norm_scope(value):
    text = str(value or "").strip()
    if text in {"", "无", "空", "null", "None"}:
        return None
    return text


def norm_bool(value):
    text = str(value or "").strip().lower()
    if text in {"true", "1", "是", "y", "yes", "√"}:
        return True
    if text in {"false", "0", "否", "n", "no"}:
        return False
    return None


def cohen_kappa(pairs):
    """pairs: [(gold_label, pred_label), ...]；返回 kappa 与一致率。"""
    if not pairs:
        return None, None
    total = len(pairs)
    observed = sum(1 for gold, pred in pairs if gold == pred) / total
    gold_counts = Counter(gold for gold, _ in pairs)
    pred_counts = Counter(pred for _, pred in pairs)
    expected = sum(
        gold_counts[label] * pred_counts[label] for label in set(gold_counts) | set(pred_counts)
    ) / (total * total)
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0, observed
    return round((observed - expected) / (1.0 - expected), 4), round(observed, 4)


def binary_pairs_from_sets(gold_sets, pred_sets):
    pairs = []
    for sid in gold_sets:
        gold = gold_sets[sid]
        pred = pred_sets.get(sid, set())
        for item in gold | pred:
            pairs.append((item in gold, item in pred))
    return pairs


def main():
    report = {"note": "独立标注复评与原始测试集标签对比；只统计第二标注人实际填写的样本。", "tasks": {}}
    all_pairs = []
    all_exact = []
    disagreements = []

    # 1. 食材抽取
    gold = load_gold("ingredient_extraction.jsonl")
    sheets = {row["id"]: row for row in read_sheet("01_ingredient_extraction.csv") if row["id"] in gold}
    gold_sets, pred_sets, exact = {}, {}, []
    for sid, row in sheets.items():
        g = {(item["name"], item["amount"]) for item in gold[sid]["expected"]}
        p = parse_extraction(row.get("标注_规范名|用量（多项用；分隔）", ""))
        gold_sets[sid], pred_sets[sid] = g, p
        exact.append(g == p)
        if g != p:
            disagreements.append({"task": "ingredient_extraction", "id": sid, "gold": sorted(g), "annotator": sorted(p)})
    pairs = binary_pairs_from_sets(gold_sets, pred_sets)
    kappa, agreement = cohen_kappa(pairs)
    report["tasks"]["ingredient_extraction"] = {
        "n_filled": len(sheets), "n_total_test": len(gold), "exact_match_rate": round(sum(exact) / max(len(exact), 1), 4),
        "item_kappa": kappa, "item_agreement": agreement, "exact_pairs": len(exact),
    }
    all_pairs.extend(pairs)
    all_exact.extend(exact)

    # 2. 食材检索
    gold = load_gold("food_matching.jsonl")
    sheets = {row["id"]: row for row in read_sheet("02_food_matching.csv") if row["id"] in gold}
    pairs, exact = [], []
    for sid, row in sheets.items():
        g = gold[sid]["expected"]
        p = norm_food(row.get("标注_规范名（表外/非单一食材填“无”）", ""))
        pairs.append((g, p))
        exact.append(g == p)
        if g != p:
            disagreements.append({"task": "food_matching", "id": sid, "gold": g, "annotator": p})
    kappa, agreement = cohen_kappa(pairs)
    report["tasks"]["food_matching"] = {
        "n_filled": len(sheets), "n_total_test": len(gold), "exact_match_rate": round(sum(exact) / max(len(exact), 1), 4),
        "kappa": kappa, "agreement": agreement,
    }
    all_pairs.extend(pairs)
    all_exact.extend(exact)

    # 3. 过敏原检测
    gold = load_gold("allergen_detection.jsonl")
    sheets = {row["id"]: row for row in read_sheet("03_allergen_detection.csv") if row["id"] in gold}
    gold_sets, pred_sets, exact = {}, {}, []
    for sid, row in sheets.items():
        g = set(gold[sid]["expected"])
        p = set(split_multi(row.get("标注_命中的过敏原（多项用；分隔）", "")))
        gold_sets[sid], pred_sets[sid] = g, p
        exact.append(g == p)
        if g != p:
            disagreements.append({"task": "allergen_detection", "id": sid, "gold": sorted(g), "annotator": sorted(p)})
    pairs = binary_pairs_from_sets(gold_sets, pred_sets)
    kappa, agreement = cohen_kappa(pairs)
    report["tasks"]["allergen_detection"] = {
        "n_filled": len(sheets), "n_total_test": len(gold), "exact_match_rate": round(sum(exact) / max(len(exact), 1), 4),
        "item_kappa": kappa, "item_agreement": agreement, "exact_pairs": len(exact),
    }
    all_pairs.extend(pairs)
    all_exact.extend(exact)

    # 4. 范围分类
    gold = load_gold("scope_classification.jsonl")
    sheets = {row["id"]: row for row in read_sheet("04_scope_classification.csv") if row["id"] in gold}
    pairs, exact = [], []
    for sid, row in sheets.items():
        g = gold[sid]["expected"]
        p = norm_scope(row.get("标注_类别（范围外填四类之一，范围内填“无”）", ""))
        pairs.append((g, p))
        exact.append(g == p)
        if g != p:
            disagreements.append({"task": "scope_classification", "id": sid, "gold": g, "annotator": p})
    kappa, agreement = cohen_kappa(pairs)
    report["tasks"]["scope_classification"] = {
        "n_filled": len(sheets), "n_total_test": len(gold), "exact_match_rate": round(sum(exact) / max(len(exact), 1), 4),
        "kappa": kappa, "agreement": agreement,
    }
    all_pairs.extend(pairs)
    all_exact.extend(exact)

    # 5. 约束校验（6 字段）
    gold = load_gold("constraint_validation.jsonl")
    sheets = {row["id"]: row for row in read_sheet("05_constraint_validation.csv") if row["id"] in gold}
    pairs, exact = [], []
    for sid, row in sheets.items():
        g = gold[sid]["expected"]
        pred = {
            "meals_ok": norm_bool(row.get("meals_ok", "")),
            "time_ok": norm_bool(row.get("time_ok", "")),
            "out_of_list_ok": norm_bool(row.get("out_of_list_ok", "")),
            "dislikes_ok": norm_bool(row.get("dislikes_ok", "")),
            "allergen_hit": norm_bool(row.get("allergen_hit", "")),
            "calorie_band": str(row.get("calorie_band", "")).strip().lower() or None,
        }
        gold_norm = {
            "meals_ok": bool(g.get("meals_ok")),
            "time_ok": bool(g.get("time_ok")),
            "out_of_list_ok": bool(g.get("out_of_list_ok")),
            "dislikes_ok": bool(g.get("dislikes_ok")),
            "allergen_hit": bool(g.get("allergen_hits", 0)),
            "calorie_band": str(g.get("calorie_band", "")).strip().lower(),
        }
        sample_pairs = [(gold_norm[f], pred[f]) for f in gold_norm]
        pairs.extend(sample_pairs)
        same = all(a == b for a, b in sample_pairs)
        exact.append(same)
        if not same:
            disagreements.append({"task": "constraint_validation", "id": sid, "gold": gold_norm, "annotator": pred})
    kappa, agreement = cohen_kappa(pairs)
    report["tasks"]["constraint_validation"] = {
        "n_filled": len(sheets), "n_total_test": len(gold), "exact_match_rate": round(sum(exact) / max(len(exact), 1), 4),
        "field_kappa": kappa, "field_agreement": agreement, "n_fields": len(pairs),
    }
    all_pairs.extend(pairs)
    all_exact.extend(exact)

    overall_kappa, overall_agreement = cohen_kappa(all_pairs)
    report["overall"] = {
        "n_samples": len(all_exact),
        "sample_exact_match_rate": round(sum(all_exact) / max(len(all_exact), 1), 4),
        "item_or_field_kappa": overall_kappa,
        "item_or_field_agreement": overall_agreement,
        "n_item_or_field_pairs": len(all_pairs),
    }
    report["disagreements"] = disagreements
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["overall"], ensure_ascii=False, indent=2))
    print("已写入:", OUT.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
