"""USDA 食物成分映射与营养提取测试（不访问网络）。"""
import json
from pathlib import Path

from backend.food_data import estimate_dish, estimate_plan, load_table, parse_amount
from backend.nutrition import allocate_member_portions
from scripts.build_usda_food_table import (
    candidate_score,
    extract_nutrients,
    load_mapping,
    rank_candidates,
)


def _food(*nutrients):
    return {
        "foodNutrients": [
            {
                "nutrient": {"number": number, "name": name, "unitName": unit},
                "amount": amount,
            }
            for number, name, unit, amount in nutrients
        ]
    }


def test_extract_nutrients_by_number_and_unit():
    food = _food(
        ("208", "Energy", "KCAL", 120),
        ("203", "Protein", "G", 8.5),
        ("204", "Total lipid (fat)", "G", 3.2),
        ("205", "Carbohydrate, by difference", "G", 18.1),
        ("291", "Fiber, total dietary", "G", 2.4),
        ("307", "Sodium, Na", "MG", 35),
    )
    result = extract_nutrients(food)
    assert result == {
        "calories": 120.0,
        "protein_g": 8.5,
        "fat_g": 3.2,
        "carbs_g": 18.1,
        "fiber_g": 2.4,
        "sodium_mg": 35.0,
    }


def test_extract_nutrients_does_not_use_kilojoules_as_calories():
    food = _food(
        ("208", "Energy", "KCAL", 100),
        ("268", "Energy", "KJ", 418),
        ("1008", "Energy", "KJ", 418),
    )
    assert extract_nutrients(food)["calories"] == 100.0


def test_extract_missing_nutrients_returns_none():
    assert all(value is None for value in extract_nutrients({}).values())


def test_mapping_file_contains_common_chinese_foods():
    path = Path(__file__).resolve().parent.parent / "data" / "food_mapping_zh_en.csv"
    mapping = load_mapping(path)
    assert len(mapping) >= 30
    tomato = next(item for item in mapping if item["zh_name"] == "番茄")
    assert "西红柿" in tomato["aliases"]
    assert tomato["en_query"]


def test_candidate_score_prefers_raw_over_canned():
    query = "tomatoes, red, ripe, raw, year round average"
    raw = {
        "description": "Tomatoes, red, ripe, raw, year round average",
        "dataType": "SR Legacy",
    }
    canned = {
        "description": "Tomatoes, canned, red, ripe, diced",
        "dataType": "Foundation",
    }
    assert candidate_score(query, raw["description"]) > candidate_score(
        query, canned["description"]
    )
    ranked = rank_candidates(query, [canned, raw])
    assert ranked[0][1] is raw


def _write_table(path):
    data = {
        "items": [
            {
                "zh_name": "番茄",
                "aliases": ["西红柿"],
                "match_status": "auto",
                "approx": False,
                "per_100g": {
                    "calories": 18,
                    "protein_g": 0.9,
                    "fat_g": 0.2,
                    "carbs_g": 3.9,
                    "fiber_g": 1.2,
                    "sodium_mg": 5,
                },
            },
            {
                "zh_name": "鸡蛋",
                "aliases": ["蛋"],
                "match_status": "auto",
                "approx": False,
                "per_100g": {
                    "calories": 143,
                    "protein_g": 12.6,
                    "fat_g": 9.5,
                    "carbs_g": 0.7,
                    "fiber_g": 0,
                    "sodium_mg": 142,
                },
            },
        ]
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_parse_amount_units_and_unknown():
    assert parse_amount("300 g", "大米") == (300.0, False)
    assert parse_amount("2 个", "番茄") == (300.0, True)
    assert parse_amount("适量", "盐") == (None, True)
    assert parse_amount("1 条（约 600 g）", "鲈鱼") == (600.0, True)


def test_estimate_dish_sums_matched_ingredients(tmp_path):
    index = load_table(_write_table(tmp_path / "table.json"))
    result = estimate_dish(
        {
            "ingredients": [
                {"name": "番茄", "amount": "200 g"},
                {"name": "鸡蛋", "amount": "1 个"},
            ]
        },
        index,
    )
    assert result["nutrition"]["calories"] == 107.5
    assert result["nutrition"]["protein_g"] == 8.1
    assert result["partial"] is False
    assert result["approximate"] is True


def test_estimate_dish_marks_unmapped_ingredient(tmp_path):
    index = load_table(_write_table(tmp_path / "table.json"))
    result = estimate_dish(
        {"ingredients": [{"name": "神秘食材", "amount": "100 g"}]}, index
    )
    assert result["partial"] is True
    assert result["unmapped"] == ["神秘食材"]
    assert result["nutrition"]["calories"] is None


def test_load_table_indexes_aliases(tmp_path):
    index = load_table(_write_table(tmp_path / "table.json"))
    assert "西红柿" in index
    assert index["西红柿"]["per_100g"]["calories"] == 18


def test_allocate_member_portions_by_calorie_target():
    result = {
        "targets": {
            "members": [
                {"name": "爸爸", "calories": 2000},
                {"name": "孩子", "calories": 1000},
            ]
        },
        "meals": [
            {
                "dishes": [
                    {
                        "nutrition": {
                            "calories": 300,
                            "protein_g": 30,
                            "fat_g": 10,
                            "carbs_g": 20,
                            "fiber_g": 5,
                            "sodium_mg": 100,
                        }
                    }
                ]
            }
        ],
    }
    result = allocate_member_portions(result)
    rows = {row["name"]: row for row in result["member_daily"]}
    assert rows["爸爸"]["share"] == 0.667
    assert rows["孩子"]["share"] == 0.333
    assert rows["爸爸"]["calories"] == 200.0
    assert rows["孩子"]["calories"] == 100.0
    portions = result["meals"][0]["dishes"][0]["member_portions"]
    assert sum(portion["share"] for portion in portions) == 1.0


def test_water_is_zero_without_table():
    result = estimate_dish(
        {"ingredients": [{"name": "水", "amount": "适量"}]}, {}
    )
    assert result["partial"] is False
    assert result["nutrition"]["calories"] == 0.0


def test_compound_aromatics_zero_without_table():
    for name in ["姜葱蒜", "姜蒜葱"]:
        result = estimate_dish({"ingredients": [{"name": name, "amount": "适量"}]}, {})
        assert result["unmapped"] == []
        assert result["nutrition"]["calories"] == 0.0


def test_estimate_plan_attaches_daily_nutrition(tmp_path):
    index = load_table(_write_table(tmp_path / "table.json"))
    result = {
        "meals": [
            {
                "dishes": [
                    {
                        "ingredients": [
                            {"name": "番茄", "amount": "200 g"},
                            {"name": "鸡蛋", "amount": "1 个"},
                        ]
                    }
                ]
            }
        ]
    }
    result = estimate_plan(result, index)
    assert result["usda_nutrition_summary"]["available"] is True
    assert result["usda_daily_nutrition"]["calories"] == 107.5
    assert result["meals"][0]["dishes"][0]["usda_nutrition"]["partial"] is False
