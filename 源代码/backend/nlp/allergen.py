"""过敏原检测：同义词组扩展 + 文本归一化 + 固定搭配例外。

baseline 模式只把用户填写的过敏原字符串直接在菜名与配料名里做子串匹配；
full 模式会：
1. 把过敏原规范到同义词组（如“乳制品” -> 牛奶组，“蛋” -> 鸡蛋组）；
2. 展开隐藏配料词（花生 -> 花生油/花生酱；牛奶 -> 芝士/黄油/奶油）；
3. 对文本做 NFKC 归一化，并屏蔽“鱼香茄子”“牛油果”等固定搭配，
   降低误报。
"""
from .lexicon import ALLERGEN_FALSE_POSITIVE_WORDS, canonical_allergen
from .text_norm import compact_text, normalize_text


def _masked_text(text):
    value = normalize_text(text)
    for phrase in ALLERGEN_FALSE_POSITIVE_WORDS:
        value = value.replace(normalize_text(phrase), " ")
    return compact_text(value)


def detect_allergens(allergies, dish_name, ingredient_names, method="full"):
    """返回命中列表，每项包含 allergen / keyword / field / evidence。"""
    hits = []
    seen = set()
    dish = str(dish_name or "")
    ingredient_list = [str(item or "") for item in (ingredient_names or []) if str(item or "").strip()]
    if method == "baseline":
        haystack = dish + " " + " ".join(ingredient_list)
        for raw_allergy in allergies or []:
            allergen = str(raw_allergy or "").strip()
            if allergen and allergen in haystack:
                key = (allergen, allergen, "baseline")
                if key not in seen:
                    seen.add(key)
                    hits.append(
                        {
                            "allergen": allergen,
                            "keyword": allergen,
                            "field": "all",
                            "evidence": next(
                                (item for item in [dish] + ingredient_list if allergen in item),
                                allergen,
                            ),
                        }
                    )
        return hits

    dish_text = _masked_text(dish)
    ingredients_text = [(_masked_text(item), item) for item in ingredient_list]
    for raw_allergy in allergies or []:
        canonical, keywords = canonical_allergen(raw_allergy)
        if not canonical:
            continue
        for keyword in sorted(set(keywords), key=len, reverse=True):
            compact_keyword = compact_text(keyword)
            if not compact_keyword:
                continue
            evidence = None
            field = None
            if compact_keyword in dish_text:
                evidence, field = dish, "dish_name"
            else:
                for masked, original in ingredients_text:
                    if compact_keyword in masked:
                        evidence, field = original, "ingredient"
                        break
            if evidence is None:
                continue
            key = (canonical, compact_keyword)
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                {
                    "allergen": canonical,
                    "keyword": keyword,
                    "field": field,
                    "evidence": evidence,
                }
            )
            # 同一道菜对同一过敏原只返回最强的一条命中，避免同义关键词刷屏。
            break
    return hits
