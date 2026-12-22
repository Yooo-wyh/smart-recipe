"""从 USDA FoodData Central 构建按 100 g 计的中文食材营养表。

用法：
    # 先申请免费 Key：https://fdc.nal.usda.gov/api-key-signup.html
    set USDA_API_KEY=你的Key
    python scripts/build_usda_food_table.py

    # 小样本试跑（DEMO_KEY 有严格频率限制）
    python scripts/build_usda_food_table.py --limit 2 --out sample.json

输入：data/food_mapping_zh_en.csv
输出：data/food_composition_usda.json

注意：自动搜索只做第一轮候选，`match_description` 必须人工复核；
`approx=true` 表示用相近食物替代，不能当作精确营养数据。
"""
import argparse
import csv
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

FDC_BASE = "https://api.nal.usda.gov/fdc/v1"
DEFAULT_TYPES = ["Foundation", "SR Legacy"]
DEFAULT_MAPPING = Path("data/food_mapping_zh_en.csv")
DEFAULT_OUTPUT = Path("data/food_composition_usda.json")

STOPWORDS = {
    "with",
    "and",
    "or",
    "of",
    "the",
    "a",
    "an",
    "added",
    "includes",
    "include",
    "all",
    "types",
    "year",
    "round",
    "average",
}
PREPARATION_PENALTIES = {
    "canned",
    "frozen",
    "pasteurized",
    "cooked",
    "boiled",
    "fried",
    "dehydrated",
    "dried",
    "sweetened",
    "salted",
}


def _tokens(text):
    return {
        token
        for token in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if len(token) > 1 and token not in STOPWORDS
    }


def candidate_score(query, description):
    """用英文查询词与候选描述的 token 重合度打分，并惩罚加工形态。"""
    query_tokens = _tokens(query)
    if not query_tokens:
        return 0.0
    description_tokens = _tokens(description)
    overlap = len(query_tokens & description_tokens) / len(query_tokens)
    penalty = 0.15 * len(
        [token for token in description_tokens - query_tokens if token in PREPARATION_PENALTIES]
    )
    return round(overlap - penalty, 3)


def rank_candidates(query, candidates):
    ranked = [
        (candidate_score(query, candidate.get("description", "")), candidate)
        for candidate in candidates
    ]
    # 分数相同时优先 SR Legacy（通常是通用/原料型条目）。
    ranked.sort(
        key=lambda pair: (pair[0], pair[1].get("dataType") == "SR Legacy"),
        reverse=True,
    )
    return ranked


def load_mapping(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    result = []
    for row in rows:
        zh_name = (row.get("zh_name") or "").strip()
        if not zh_name:
            continue
        result.append(
            {
                "zh_name": zh_name,
                "aliases": [item for item in (row.get("aliases") or "").split("|") if item],
                "en_query": (row.get("en_query") or "").strip(),
                "fdc_id": (row.get("fdc_id") or "").strip(),
                "data_type": (row.get("data_type") or "").strip(),
                "approx": (row.get("approx") or "").strip().lower() == "true",
                "notes": (row.get("notes") or "").strip(),
            }
        )
    return result


def _nutrient_value(food, numbers, keywords, unit):
    """按 nutrient number 优先、name 兜底取值；单位必须匹配。"""
    fallback = None
    for item in food.get("foodNutrients") or []:
        nutrient = item.get("nutrient") or {}
        number = str(nutrient.get("number", ""))
        name = str(nutrient.get("name", "")).lower()
        unit_name = str(nutrient.get("unitName", "")).lower()
        if unit_name != unit.lower():
            continue
        amount = item.get("amount")
        if amount is None:
            continue
        if number in numbers:
            return round(float(amount), 2)
        if fallback is None and any(keyword in name for keyword in keywords):
            fallback = round(float(amount), 2)
    return fallback


def extract_nutrients(food):
    """提取每 100 g 的六项营养值；缺失记 None，不猜 0。"""
    return {
        "calories": _nutrient_value(food, {"208", "1008"}, ("energy",), "kcal"),
        "protein_g": _nutrient_value(food, {"203", "1003"}, ("protein",), "g"),
        "fat_g": _nutrient_value(food, {"204", "1004"}, ("total lipid",), "g"),
        "carbs_g": _nutrient_value(food, {"205", "1005"}, ("carbohydrate",), "g"),
        "fiber_g": _nutrient_value(food, {"291", "1079"}, ("fiber",), "g"),
        "sodium_mg": _nutrient_value(food, {"307", "1093"}, ("sodium",), "mg"),
    }


def search_food(api_key, query, data_types=None):
    payload = {
        "query": query,
        "pageSize": 5,
        "pageNumber": 1,
        "dataType": data_types or DEFAULT_TYPES,
    }
    response = requests.post(
        "{}/foods/search".format(FDC_BASE),
        params={"api_key": api_key},
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("foods") or []


def get_food(api_key, fdc_id):
    response = requests.get(
        "{}/food/{}".format(FDC_BASE, fdc_id),
        params={"api_key": api_key},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def build_table(api_key, mapping, limit=None, use_mapping_type=False):
    items = []
    rows = mapping[:limit] if limit else mapping
    for index, row in enumerate(rows, start=1):
        print("[{}/{}] {}".format(index, len(rows), row["zh_name"]))
        candidates = []
        ranked = []
        match_score = None
        food = None
        try:
            if row["fdc_id"]:
                food = get_food(api_key, row["fdc_id"])
                match_score = 1.0
            else:
                data_types = (
                    [row["data_type"]]
                    if use_mapping_type and row["data_type"]
                    else None
                )
                candidates = search_food(api_key, row["en_query"], data_types)
                ranked = rank_candidates(row["en_query"], candidates)
                if ranked:
                    match_score, best = ranked[0]
                    food = get_food(api_key, best["fdcId"])
        except requests.RequestException as exc:
            print("  请求失败：{}".format(exc))

        item = {
            "zh_name": row["zh_name"],
            "aliases": row["aliases"],
            "en_query": row["en_query"],
            "approx": row["approx"],
            "notes": row["notes"],
            "fdc_id": None,
            "match_description": "",
            "data_type": "",
            "per_100g": {
                "calories": None,
                "protein_g": None,
                "fat_g": None,
                "carbs_g": None,
                "fiber_g": None,
                "sodium_mg": None,
            },
            "match_score": match_score,
            "match_status": "unmapped",
            "candidates": [
                {
                    "fdc_id": candidate.get("fdcId"),
                    "description": candidate.get("description"),
                    "data_type": candidate.get("dataType"),
                    "score": score,
                }
                for score, candidate in ranked[:5]
            ],
        }
        if food:
            if row["fdc_id"]:
                match_status = "manual"
            elif (match_score or 0) >= 0.6:
                match_status = "auto"
            else:
                match_status = "low_confidence"
            item.update(
                {
                    "fdc_id": food.get("fdcId"),
                    "match_description": food.get("description", ""),
                    "data_type": food.get("dataType", ""),
                    "per_100g": extract_nutrients(food),
                    "match_status": match_status,
                }
            )
            print(
                "  -> {} ({}，score={})".format(
                    item["match_description"], item["data_type"], match_score
                )
            )
            if match_status == "low_confidence":
                print("  -> 低置信度，请人工复核或填写 fdc_id")
        else:
            print("  -> 未匹配，需人工补充 fdc_id 或调整 en_query")
        items.append(item)
        time.sleep(0.6)
    return items


def main():
    parser = argparse.ArgumentParser(description="Build USDA per-100g food table")
    parser.add_argument("--mapping", type=str, default=str(DEFAULT_MAPPING))
    parser.add_argument("--out", type=str, default=str(DEFAULT_OUTPUT))
    parser.add_argument("--api-key", type=str, default=os.getenv("USDA_API_KEY", "DEMO_KEY"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--use-mapping-type",
        action="store_true",
        help="严格按 CSV 的 data_type 过滤；默认同时搜索 Foundation 与 SR Legacy",
    )
    args = parser.parse_args()

    mapping = load_mapping(args.mapping)
    if not mapping:
        raise SystemExit("映射表为空：{}".format(args.mapping))
    items = build_table(
        args.api_key, mapping, args.limit, use_mapping_type=args.use_mapping_type
    )
    output = {
        "source": "USDA FoodData Central",
        "source_url": "https://fdc.nal.usda.gov/",
        "license": "U.S. Government work; public domain",
        "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "unit": "per 100 g edible portion",
        "items": items,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    matched = sum(
        1 for item in items if item["match_status"] in ("auto", "manual")
    )
    low = sum(1 for item in items if item["match_status"] == "low_confidence")
    print(
        "写入 {}（{}/{} 高置信匹配，{} 条低置信，{} 条未匹配）".format(
            out_path,
            matched,
            len(items),
            low,
            sum(1 for item in items if item["match_status"] == "unmapped"),
        )
    )
    print("请人工复核 match_description，并修正 approx/未匹配项。")


if __name__ == "__main__":
    main()
