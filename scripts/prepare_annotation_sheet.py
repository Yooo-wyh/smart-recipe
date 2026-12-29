"""生成独立标注（复评）用的空白表：只放输入字段，不放期望标签。

输出目录：标注复评/待标注/
用法：
    python scripts/prepare_annotation_sheet.py
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EVAL_DIR = ROOT / "data" / "eval"
OUT = ROOT / "标注复评" / "待标注"


def load_test(name):
    rows = []
    with (EVAL_DIR / name).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                row = json.loads(line)
                if row.get("split") == "test":
                    rows.append(row)
    return rows


def write_csv(name, header, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    print("已生成", path.relative_to(ROOT).as_posix(), "共", len(rows), "行")


def join_list(values):
    return "；".join(str(v) for v in (values or []))


def main():
    extraction = load_test("ingredient_extraction.jsonl")
    write_csv(
        "01_ingredient_extraction.csv",
        ["id", "text", "标注_规范名|用量（多项用；分隔）"],
        [[r["id"], r["text"], ""] for r in extraction],
    )
    matching = load_test("food_matching.jsonl")
    write_csv(
        "02_food_matching.csv",
        ["id", "query", "标注_规范名（表外/非单一食材填“无”）"],
        [[r["id"], r["query"], ""] for r in matching],
    )
    allergen = load_test("allergen_detection.jsonl")
    write_csv(
        "03_allergen_detection.csv",
        ["id", "allergies", "dish_name", "ingredients", "标注_命中的过敏原（多项用；分隔）"],
        [
            [r["id"], join_list(r["allergies"]), r["dish_name"], join_list(r["ingredients"]), ""]
            for r in allergen
        ],
    )
    scope = load_test("scope_classification.jsonl")
    write_csv(
        "04_scope_classification.csv",
        ["id", "text", "标注_类别（范围外填四类之一，范围内填“无”）"],
        [[r["id"], r["text"], ""] for r in scope],
    )
    constraints = load_test("constraint_validation.jsonl")
    write_csv(
        "05_constraint_validation.csv",
        [
            "id",
            "allergies",
            "dislikes",
            "ingredients",
            "planned_ingredients",
            "options",
            "raw_plan",
            "meals_ok",
            "time_ok",
            "out_of_list_ok",
            "dislikes_ok",
            "allergen_hit",
            "calorie_band",
        ],
        [
            [
                r["id"],
                join_list(r.get("allergies")),
                join_list(r.get("dislikes")),
                json.dumps(r.get("ingredients"), ensure_ascii=False),
                json.dumps(r.get("planned_ingredients"), ensure_ascii=False),
                json.dumps(r.get("options"), ensure_ascii=False),
                json.dumps(r.get("raw_plan"), ensure_ascii=False),
                "",
                "",
                "",
                "",
                "",
                "",
            ]
            for r in constraints
        ],
    )

    # 分层 20% 推荐子集：每个任务按 id 排序后等距抽取，保证任务内覆盖均匀。
    picks = []
    for label, rows, ratio in (
        ("extraction", extraction, 0.2),
        ("food_matching", matching, 0.2),
        ("allergen", allergen, 0.2),
        ("scope", scope, 0.2),
        ("constraint", constraints, 0.2),
    ):
        ordered = sorted(rows, key=lambda r: r["id"])
        k = max(1, round(len(ordered) * ratio))
        if k == 1:
            chosen = [ordered[0]]
        else:
            chosen = [ordered[round(i * (len(ordered) - 1) / (k - 1))] for i in range(k)]
        seen = set()
        for row in chosen:
            if row["id"] not in seen:
                seen.add(row["id"])
                picks.append((label, row["id"]))
    subset = OUT / "推荐抽样20%_ids.txt"
    subset.write_text(
        "\n".join("{} {}".format(label, sid) for label, sid in picks) + "\n",
        encoding="utf-8",
    )
    print("已生成", subset.relative_to(ROOT).as_posix(), "共", len(picks), "条")

    # 候选清单，供标注人参考
    from backend.food_data import load_table
    from backend.nlp.lexicon import ALLERGEN_GROUPS, REFUSE_KEYWORDS

    food_names = sorted(load_table().retriever.entries.keys())
    (OUT / "候选_规范食材名.txt").write_text("\n".join(food_names) + "\n", encoding="utf-8")
    (OUT / "候选_过敏原名.txt").write_text(
        "、".join(sorted(ALLERGEN_GROUPS.keys())) + "\n", encoding="utf-8"
    )
    (OUT / "候选_拒答类别.txt").write_text(
        "、".join(REFUSE_KEYWORDS.keys()) + "\n", encoding="utf-8"
    )
    print("已生成候选清单 3 个")


if __name__ == "__main__":
    main()
