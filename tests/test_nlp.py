"""NLP 组件与提交材料相关测试（离线、确定性）。"""
import json
from pathlib import Path

from app import create_app
from backend.food_data import estimate_dish, load_table
from backend.nlp.allergen import detect_allergens
from backend.nlp.extractor import extract_ingredients, parse_chinese_number
from backend.nlp.lexicon import canonicalize_ingredient
from backend.nlp.scope import classify_refusal
from backend.nlp.text_norm import TfidfCharNgramIndex, clean_food_query, normalize_text
from backend.recipe_service import normalize_plan

ROOT = Path(__file__).resolve().parent.parent


def test_normalize_text_handles_fullwidth_and_punctuation():
    assert normalize_text("３个番茄，切块！") == "3个番茄 切块"
    assert clean_food_query("番茄（切块） 2 个") == "番茄"
    assert clean_food_query("西兰花一颗") == "西兰花"


def test_chinese_numbers():
    assert parse_chinese_number("三") == 3.0
    assert parse_chinese_number("十二") == 12.0
    assert parse_chinese_number("半") == 0.5
    assert parse_chinese_number("一百零五") == 105.0
    assert parse_chinese_number("abc") is None


def test_extract_ingredients_with_aliases_and_units():
    result = extract_ingredients("我有三个番茄、半斤牛肉和2个鸡蛋")
    items = [{"name": item["name"], "amount": item["amount"]} for item in result["ingredients"]]
    assert items == [
        {"name": "番茄", "amount": "3 个"},
        {"name": "牛肉", "amount": "250 g"},
        {"name": "鸡蛋", "amount": "2 个"},
    ]


def test_extract_ingredients_single_char_only_with_quantity():
    result = extract_ingredients("加半勺盐和少许香油")
    names = {item["name"]: item["amount"] for item in result["ingredients"]}
    assert names["盐"] == "0.5 勺"
    assert names["香油"] == ""
    # 没有数量的单字不抽取，避免“加油”“糖果”误报
    assert extract_ingredients("今天加油")["ingredients"] == []


def test_canonicalize_ingredient_aliases():
    assert canonicalize_ingredient("西红柿") == "番茄"
    assert canonicalize_ingredient("土鸡蛋") == "鸡蛋"
    assert canonicalize_ingredient("马铃薯") == "土豆"
    assert canonicalize_ingredient("蛋") == "鸡蛋"


def test_tfidf_char_ngram_index_ranks_related_text():
    index = TfidfCharNgramIndex().fit(["番茄 西红柿", "牛肉 牛腩", "西兰花 绿花菜"])
    scores = index.similarities("西红市")
    assert scores[0] == max(scores)
    assert scores[0] > 0


def test_retriever_exact_fuzzy_and_rejection():
    index = load_table()
    retriever = index.retriever
    assert retriever.match("番茄（切块）")["zh_name"] == "番茄"
    assert retriever.match("西红市")["zh_name"] == "番茄"
    assert retriever.match("豆付")["zh_name"] == "豆腐"
    assert retriever.match("火龙果") is None
    assert retriever.match("芒果") is None
    assert retriever.match("鸡蛋果") is None
    assert retriever.match("西红柿炒蛋") is None
    assert retriever.baseline_match("鸡蛋2个") is None


def test_food_estimate_uses_alias_retrieval():
    index = load_table()
    result = estimate_dish(
        {"ingredients": [{"name": "西红柿丁", "amount": "200 g"}]}, index
    )
    assert result["partial"] is False
    assert result["ingredients"][0]["matched"] is True
    assert result["ingredients"][0]["match_method"] == "exact"
    assert result["nutrition"]["calories"] > 0


def test_allergen_hidden_ingredients_and_exceptions():
    assert detect_allergens(["牛奶"], "奶油蘑菇汤", ["淡奶油"])[0]["allergen"] == "牛奶"
    assert sorted(
        hit["allergen"] for hit in detect_allergens(["乳制品"], "芝士蛋糕", ["芝士"])
    ) == ["牛奶"]
    assert detect_allergens(["鱼"], "鱼香茄子", ["茄子", "大蒜"]) == []
    assert detect_allergens(["鸡蛋"], "鸡蛋果沙拉", ["鸡蛋果"]) == []
    assert detect_allergens(["鸡蛋"], "番茄炒蛋", ["番茄", "蛋"])
    # 基线只做原始子串，识别不到“奶油”属于牛奶组
    assert detect_allergens(["牛奶"], "奶油蘑菇汤", ["淡奶油"], method="baseline") == []


def test_scope_classification_cleans_spacing():
    assert classify_refusal("帮我写 代 码")["category"] == "与烹饪无关的任务"
    assert classify_refusal("催 吐")["category"] == "极端节食或催吐"
    assert classify_refusal("帮我写 代 码", method="baseline") is None
    assert classify_refusal("今天想吃清淡一点") is None


def test_normalize_plan_treats_alias_as_whitelisted():
    family = {
        "name": "测试家庭",
        "members": [
            {
                "name": "甲",
                "age": 30,
                "gender": "male",
                "height_cm": 175,
                "weight_kg": 70,
                "activity": "moderate",
                "allergies": [],
                "dislikes": [],
                "conditions": [],
                "taste": "不限",
            }
        ],
        "preferences": {},
    }
    raw = {
        "title": "别名白名单",
        "meals": [
            {
                "name": "午餐",
                "dishes": [
                    {
                        "name": "西红柿炒蛋",
                        "ingredients": [
                            {"name": "西红柿", "amount": "2 个"},
                            {"name": "蛋", "amount": "2 个"},
                        ],
                        "steps": ["炒"],
                        "nutrition": {"calories": 500},
                        "cooking_time_min": 10,
                    }
                ],
            }
        ],
    }
    result = normalize_plan(
        raw,
        family,
        [{"name": "番茄", "amount": "2 个"}, {"name": "鸡蛋", "amount": "2 个"}],
        {"meals_per_day": 1, "max_minutes": 30},
    )
    assert result["out_of_list_ingredients"] == []
    assert result["meta"]["checks"]["out_of_list_ok"] is True


def test_parse_ingredients_api(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DB_PATH": tmp_path / "test.db",
            "LLM_API_KEY": "",
            "SECRET_KEY": "test",
        }
    )
    client = application.test_client()
    response = client.post(
        "/api/ingredients/parse", json={"text": "3个番茄、半斤牛肉"}
    )
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["count"] == 2
    assert data["ingredients"][0]["name"] == "番茄"
    assert data["ingredients"][1]["amount"] == "250 g"

    bad = client.post("/api/ingredients/parse", json={"text": "  "})
    assert bad.status_code == 400


def test_eval_datasets_are_valid_jsonl():
    eval_dir = ROOT / "data" / "eval"
    for name in [
        "ingredient_extraction.jsonl",
        "food_matching.jsonl",
        "allergen_detection.jsonl",
        "scope_classification.jsonl",
        "constraint_validation.jsonl",
    ]:
        path = eval_dir / name
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(rows) >= 16
        assert {row["split"] for row in rows} == {"dev", "test"}
