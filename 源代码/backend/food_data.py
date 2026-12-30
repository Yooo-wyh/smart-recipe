"""USDA 食物成分表加载与按配料重算营养。

数据表由 scripts/build_usda_food_table.py 生成；本模块不访问网络。
未匹配食材、无法换算的用量、缺失营养值都会标记 partial，不能假装精确。
"""
import json
import re
from pathlib import Path

from .nlp.retriever import FoodRetriever

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TABLE = BASE_DIR / "data" / "food_composition_usda.json"
NUTRIENT_KEYS = ["calories", "protein_g", "fat_g", "carbs_g", "fiber_g", "sodium_mg"]


class FoodIndex(dict):
    """兼容原有 dict 接口的营养表索引，附带字符 n-gram 检索器。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.retriever = None
        self.match_threshold = 0.60


UNIT_GRAMS = {
    "g": 1.0,
    "克": 1.0,
    "kg": 1000.0,
    "千克": 1000.0,
    "ml": 1.0,
    "毫升": 1.0,
    "l": 1000.0,
    "升": 1000.0,
}

DEFAULT_PORTION_GRAMS = {
    "个": 100.0,
    "根": 100.0,
    "瓣": 5.0,
    "片": 5.0,
    "条": 150.0,
    "块": 50.0,
    "朵": 15.0,
    "把": 100.0,
    "勺": 15.0,
    "汤匙": 15.0,
    "茶匙": 5.0,
    "碗": 150.0,
    "杯": 200.0,
}

# 常见食材的“个/根/瓣”等近似重量；未列出的使用 DEFAULT_PORTION_GRAMS。
FOOD_PORTIONS = {
    "鸡蛋": {"个": 50.0},
    "番茄": {"个": 150.0},
    "胡萝卜": {"根": 100.0},
    "黄瓜": {"根": 200.0},
    "土豆": {"个": 150.0},
    "大蒜": {"瓣": 5.0},
    "生姜": {"片": 5.0},
    "葱": {"根": 10.0},
    "苹果": {"个": 180.0},
    "香蕉": {"根": 120.0},
    "橙子": {"个": 150.0},
    "香菇": {"朵": 15.0},
    "豆腐": {"块": 300.0},
    "鲈鱼": {"条": 600.0},
}

# 干制食材若菜谱给的是水发重量，按干重系数折算；没有写“干”时按水发处理。
DRY_WEIGHT_FACTORS = {"木耳": 0.1}

# 水与复合香辛料（如“姜葱蒜”）没有独立营养表条目，按近似零营养处理，
# 避免因“适量水/姜葱蒜”把整道菜标记为未匹配食材（仍会标记 approximate/partial）。
ZERO_NUTRIENT_FOODS = {
    "水", "温水", "清水", "热水", "凉水", "开水", "冰水",
    "姜葱蒜", "姜蒜葱",
}

CHINESE_NUMBERS = {
    "一": 1.0,
    "二": 2.0,
    "两": 2.0,
    "三": 3.0,
    "四": 4.0,
    "五": 5.0,
    "六": 6.0,
    "七": 7.0,
    "八": 8.0,
    "九": 9.0,
    "十": 10.0,
    "半": 0.5,
}

NUMBER_TOKEN = r"(?:\d+(?:\.\d+)?|[一二两三四五六七八九十半]+)"
AMOUNT_RE = re.compile(
    r"({})\s*(kg|千克|g|克|ml|毫升|l|升|个|根|瓣|片|条|块|朵|把|勺|汤匙|茶匙|碗|杯)?".format(
        NUMBER_TOKEN
    ),
    re.IGNORECASE,
)
GRAMS_RE = re.compile(
    r"({})\s*(kg|千克|g|克|ml|毫升|l|升)".format(NUMBER_TOKEN), re.IGNORECASE
)
PREPARATION_SUFFIXES = ("片", "丝", "丁", "块", "末", "泥", "段", "粒", "条")


def _number(token):
    token = str(token or "").strip()
    if token in CHINESE_NUMBERS:
        return CHINESE_NUMBERS[token]
    try:
        return float(token)
    except (TypeError, ValueError):
        return None


def _normalize_name(name, index):
    text = str(name or "").strip()
    text = re.sub(r"[（(].*?[）)]", "", text).strip()
    if text in index:
        return text
    for suffix in PREPARATION_SUFFIXES:
        if text.endswith(suffix) and text[: -len(suffix)] in index:
            return text[: -len(suffix)]
    return text


def load_table(path=None):
    """加载 USDA 营养表，返回 名称/别名 → 条目 的索引。"""
    table_path = Path(path or DEFAULT_TABLE)
    if not table_path.exists():
        return {}
    data = json.loads(table_path.read_text(encoding="utf-8"))
    index = FoodIndex()
    for item in data.get("items") or []:
        if item.get("match_status") == "unmapped":
            continue
        per_100g = item.get("per_100g") or {}
        if all(per_100g.get(key) is None for key in NUTRIENT_KEYS):
            continue
        entry = {
            "zh_name": item.get("zh_name") or "",
            "fdc_id": item.get("fdc_id"),
            "description": item.get("match_description") or "",
            "match_status": item.get("match_status") or "",
            "approx": bool(item.get("approx")),
            "per_100g": {
                key: (None if per_100g.get(key) is None else float(per_100g[key]))
                for key in NUTRIENT_KEYS
            },
        }
        for name in [entry["zh_name"]] + list(item.get("aliases") or []):
            name = str(name or "").strip()
            if name:
                index.setdefault(name, entry)
    if index:
        index.retriever = FoodRetriever.from_index(index)
    return index


def parse_amount(amount, food_name=""):
    """把中文用量解析成克数；返回 (grams, approximate)。

    - 明确写 g/kg/ml/L 时优先使用；
    - 个/根/瓣等按 FOOD_PORTIONS 或默认近似重量换算；
    - “适量/少许/空”无法换算，返回 (None, True)。
    """
    text = str(amount or "").strip()
    if not text or "适量" in text or "少许" in text or "若干" in text:
        return None, True

    grams_match = GRAMS_RE.search(text)
    if grams_match:
        value = _number(grams_match.group(1))
        unit = grams_match.group(2).lower()
        if value is None or unit not in UNIT_GRAMS:
            return None, True
        approximate = unit in {"ml", "毫升", "l", "升"} or "约" in text
        return round(value * UNIT_GRAMS[unit], 1), approximate

    match = AMOUNT_RE.search(text)
    if not match:
        return None, True
    value = _number(match.group(1))
    unit = (match.group(2) or "").lower()
    if value is None or not unit:
        return None, True
    portion = FOOD_PORTIONS.get(food_name, {}).get(unit)
    if portion is None:
        portion = DEFAULT_PORTION_GRAMS.get(unit)
    if portion is None:
        return None, True
    return round(value * portion, 1), True


def estimate_ingredient(name, amount, index, mode="full"):
    normalized = _normalize_name(name, index)
    retriever = getattr(index, "retriever", None)
    match = None
    if retriever is not None and mode != "baseline":
        match = retriever.match(name, mode="full", threshold=getattr(index, "match_threshold", 0.30))
        if match:
            normalized = match["entry"]["zh_name"]
    if normalized in ZERO_NUTRIENT_FOODS or str(name or "").strip() in ZERO_NUTRIENT_FOODS:
        return {
            "name": name,
            "matched": True,
            "low_confidence": False,
            "grams": 0.0,
            "approximate": True,
            "nutrition": {key: 0.0 for key in NUTRIENT_KEYS},
            "reason": "",
            "match_method": "zero_nutrient",
            "match_score": 1.0,
        }
    entry = index.get(normalized)
    if not entry:
        return {
            "name": name,
            "matched": False,
            "low_confidence": False,
            "grams": None,
            "approximate": True,
            "nutrition": {key: None for key in NUTRIENT_KEYS},
            "reason": "unmapped",
            "match_method": None,
            "match_score": 0.0,
        }

    grams, approximate = parse_amount(amount, entry["zh_name"])
    if grams is None:
        return {
            "name": name,
            "matched": True,
            "low_confidence": entry["match_status"] == "low_confidence",
            "grams": None,
            "approximate": True,
            "nutrition": {key: None for key in NUTRIENT_KEYS},
            "reason": "amount_unknown",
            "match_method": match["method"] if match else "exact",
            "match_score": match["score"] if match else 1.0,
        }

    dry_factor = DRY_WEIGHT_FACTORS.get(entry["zh_name"])
    if dry_factor and "干" not in str(amount or ""):
        grams = round(grams * dry_factor, 1)
        approximate = True

    per_100g = entry["per_100g"]
    nutrition = {
        key: (
            None
            if per_100g.get(key) is None
            else round(per_100g[key] * grams / 100.0, 1)
        )
        for key in NUTRIENT_KEYS
    }
    low_confidence = entry["match_status"] == "low_confidence"
    return {
        "name": name,
        "matched": True,
        "low_confidence": low_confidence,
        "grams": grams,
        "approximate": approximate or entry["approx"] or low_confidence,
        "nutrition": nutrition,
        "reason": "",
        "match_method": match["method"] if match else "exact",
        "match_score": match["score"] if match else 1.0,
    }


def estimate_plan(result, index=None, mode="full"):
    """给生成结果附加 USDA 按配料重算营养；表不存在时标记 available=False。"""
    if index is None:
        try:
            index = load_table()
        except (OSError, ValueError):
            index = {}
    if not index:
        result["usda_nutrition_summary"] = {"available": False}
        return result

    daily = {key: 0.0 for key in NUTRIENT_KEYS}
    has_value = {key: False for key in NUTRIENT_KEYS}
    partial = False
    approximate = False
    unmapped = []

    for meal in result.get("meals") or []:
        for dish in meal.get("dishes") or []:
            estimate = estimate_dish(dish, index, mode=mode)
            dish["usda_nutrition"] = estimate
            partial = partial or estimate["partial"]
            approximate = approximate or estimate["approximate"]
            unmapped.extend(estimate["unmapped"])
            for key in NUTRIENT_KEYS:
                value = estimate["nutrition"].get(key)
                if value is not None:
                    daily[key] += value
                    has_value[key] = True

    nutrition = {
        key: (round(daily[key], 1) if has_value[key] else None)
        for key in NUTRIENT_KEYS
    }
    result["usda_daily_nutrition"] = nutrition
    result["usda_nutrition_summary"] = {
        "available": True,
        "source": "USDA FoodData Central",
        "partial": partial or any(value is None for value in nutrition.values()),
        "approximate": approximate,
        "unmapped": sorted(set(name for name in unmapped if name)),
    }
    return result


def estimate_dish(dish, index, mode="full"):
    """按配料累加一道菜的营养；任一环节不确定则 partial=True。"""
    totals = {key: 0.0 for key in NUTRIENT_KEYS}
    has_value = {key: False for key in NUTRIENT_KEYS}
    ingredients = []
    unmapped = []
    partial = False
    approximate = False

    for item in dish.get("ingredients") or []:
        if isinstance(item, str):
            name, amount = item, ""
        else:
            name = item.get("name") or ""
            amount = item.get("amount") or ""
        estimate = estimate_ingredient(name, amount, index, mode=mode)
        ingredients.append(estimate)
        if not estimate["matched"]:
            unmapped.append(name)
            partial = True
        if estimate.get("low_confidence"):
            partial = True
        if estimate["approximate"]:
            approximate = True
        if estimate["grams"] is None:
            partial = True
        for key in NUTRIENT_KEYS:
            value = estimate["nutrition"].get(key)
            if value is not None:
                totals[key] += value
                has_value[key] = True

    nutrition = {
        key: (round(totals[key], 1) if has_value[key] else None)
        for key in NUTRIENT_KEYS
    }
    return {
        "nutrition": nutrition,
        "partial": partial or any(value is None for value in nutrition.values()),
        "approximate": approximate,
        "unmapped": unmapped,
        "ingredients": ingredients,
    }
