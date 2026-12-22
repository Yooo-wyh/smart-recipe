"""食材文本抽取：从“3个番茄、半斤牛肉和2个鸡蛋”这类自由文本中抽取结构化食材。

full 模式流程：
1. NFKC + 标点归一化（text_norm.normalize_text）；
2. 最长优先词典匹配，识别规范名与别名（西红柿 -> 番茄）；
3. 解析匹配位置前后的数量短语，支持阿拉伯数字/中文数字、重量与计数量词；
4. 输出 {name, amount, surface}，并记录匹配方式。

baseline 模式只做“规范名 + 相邻阿拉伯数字”，用于对照评测。
"""
import re

from .lexicon import canonicalize_ingredient, extraction_pattern, extraction_surfaces
from .text_norm import normalize_text

CHINESE_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

COUNT_UNITS = ("个", "只", "根", "颗", "棵", "朵", "瓣", "片", "块", "条", "把", "勺", "汤匙", "茶匙", "碗", "杯", "盒", "袋", "瓶", "罐", "包", "束")
WEIGHT_UNITS = {
    "kg": ("kg", 1.0),
    "千克": ("kg", 1.0),
    "公斤": ("kg", 1.0),
    "斤": ("g", 500.0),
    "g": ("g", 1.0),
    "克": ("g", 1.0),
    "两": ("g", 50.0),
    "ml": ("ml", 1.0),
    "毫升": ("ml", 1.0),
    "l": ("l", 1.0),
    "升": ("l", 1.0),
}
UNIT_PATTERN = "|".join(sorted(list(WEIGHT_UNITS) + list(COUNT_UNITS), key=len, reverse=True))
NUMBER_PATTERN = r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)"
AMOUNT_RE = re.compile(
    r"(?:约|大约|大概)?\s*({})\s*({})?".format(NUMBER_PATTERN, UNIT_PATTERN),
    re.IGNORECASE,
)
BASELINE_AMOUNT_RE = re.compile(
    r"({})\s*(kg|g|ml|l|个|根|颗|朵|瓣|把|块|条|片)?".format(r"\d+(?:\.\d+)?"), re.IGNORECASE
)
BASELINE_SURFACE_RE = re.compile(
    "|".join(
        re.escape(name)
        for name in sorted(
            {
                canonicalize_ingredient(surface)
                for surface in extraction_surfaces()
            },
            key=lambda item: (-len(item), item),
        )
        if len(name) >= 2
    )
)

# 单字食材只在紧跟数量短语时识别，避免“糖果”“加油站”“蛋炒饭”里的字误报。
SINGLE_CHAR_FOODS = {
    "盐": "盐",
    "糖": "白糖",
    "姜": "生姜",
    "蒜": "大蒜",
    "葱": "葱",
    "油": "食用油",
    "蛋": "鸡蛋",
    "米": "大米",
    "虾": "虾仁",
}
_ADJACENT_BEFORE_RE = re.compile(
    r"(?:约|大约|大概)?\s*({})\s*({})\s*$".format(NUMBER_PATTERN, UNIT_PATTERN),
    re.IGNORECASE,
)
_ADJACENT_AFTER_RE = re.compile(
    r"^\s*({})\s*({})".format(NUMBER_PATTERN, UNIT_PATTERN),
    re.IGNORECASE,
)


def parse_chinese_number(token):
    """解析 0~999 的中文数字；“半”=0.5。失败返回 None。"""
    token = str(token or "").strip()
    if not token:
        return None
    if token == "半":
        return 0.5
    try:
        return float(token)
    except ValueError:
        pass
    if any(char not in CHINESE_DIGITS and char not in {"十", "百"} for char in token):
        return None
    section = 0
    number = 0
    for char in token:
        if char in CHINESE_DIGITS:
            number = CHINESE_DIGITS[char]
        elif char == "十":
            section += (number or 1) * 10
            number = 0
        elif char == "百":
            section += (number or 1) * 100
            number = 0
    return float(section + number)


def parse_amount_token(number_token, unit):
    """把数字与单位规范化为统一字符串，如 半斤 -> 250 g、三个 -> 3 个。"""
    value = parse_chinese_number(number_token)
    if value is None:
        return ""
    unit = (unit or "").strip()
    if not unit:
        return ("{:g}".format(value) if float(value).is_integer() else "{:g}".format(value))
    lowered = unit.lower()
    if lowered in WEIGHT_UNITS:
        canonical_unit, factor = WEIGHT_UNITS[lowered]
        grams = value * factor
        return "{:g} {}".format(round(grams, 1), canonical_unit)
    return "{:g} {}".format(value, unit)


def _find_amount(segment, prefer="last"):
    """在片段中寻找数量短语；中文数字必须带量词，避免把“一起”当成数量。"""
    matches = []
    for match in AMOUNT_RE.finditer(segment):
        number_token = match.group(1)
        unit = match.group(2)
        is_chinese = not re.match(r"^\d", number_token)
        if is_chinese and not unit:
            continue
        if not unit and is_chinese:
            continue
        matches.append(match)
    if not matches:
        return None
    match = matches[-1] if prefer == "last" else matches[0]
    return {
        "start": match.start(),
        "end": match.end(),
        "amount": parse_amount_token(match.group(1), match.group(2)),
    }


def _overlaps(span, consumed):
    return any(span[0] < item[1] and item[0] < span[1] for item in consumed)


def extract_ingredients(text, method="full"):
    """从自由文本中抽取食材与用量。

    返回 {"ingredients": [{"name", "amount", "surface"}], "method": method}。
    同一食材多次出现时保留首次出现，并合并后面的非空用量。
    """
    if method == "baseline":
        return _extract_baseline(text)
    normalized = normalize_text(text)
    if not normalized:
        return {"ingredients": [], "method": "full"}

    multi_matches = list(extraction_pattern().finditer(normalized))
    occurrences = []
    multi_spans = []
    for match in multi_matches:
        surface = match.group(0)
        canonical = canonicalize_ingredient(surface)
        if not canonical:
            continue
        multi_spans.append((match.start(), match.end()))
        occurrences.append(
            {"start": match.start(), "end": match.end(), "surface": surface, "name": canonical}
        )

    # 单字食材候选：只在相邻位置出现“数字+量词”时加入，和词典匹配一起排序后再分配用量。
    for character, canonical in SINGLE_CHAR_FOODS.items():
        for position, found in enumerate(normalized):
            if found != character:
                continue
            if any(start <= position < end for start, end in multi_spans):
                continue
            before_window = normalized[max(0, position - 10) : position]
            after_window = normalized[position + 1 : position + 11]
            if _ADJACENT_BEFORE_RE.search(before_window) or _ADJACENT_AFTER_RE.search(after_window):
                occurrences.append(
                    {"start": position, "end": position + 1, "surface": character, "name": canonical}
                )

    occurrences.sort(key=lambda item: item["start"])
    consumed = []
    items = []
    for index, occurrence in enumerate(occurrences):
        prev_end = occurrences[index - 1]["end"] if index > 0 else 0
        next_start = occurrences[index + 1]["start"] if index + 1 < len(occurrences) else len(normalized)
        before = normalized[prev_end : occurrence["start"]]
        after = normalized[occurrence["end"] : next_start]
        before_offset = prev_end
        after_offset = occurrence["end"]

        amount = ""
        before_amount = _find_amount(before, prefer="last")
        if before_amount and not _overlaps(
            (before_offset + before_amount["start"], before_offset + before_amount["end"]), consumed
        ):
            amount = before_amount["amount"]
            consumed.append((before_offset + before_amount["start"], before_offset + before_amount["end"]))
        else:
            after_amount = _find_amount(after, prefer="first")
            if after_amount and not _overlaps(
                (after_offset + after_amount["start"], after_offset + after_amount["end"]), consumed
            ):
                amount = after_amount["amount"]
                consumed.append((after_offset + after_amount["start"], after_offset + after_amount["end"]))

        existing = next((item for item in items if item["name"] == occurrence["name"]), None)
        if existing:
            if amount and not existing["amount"]:
                existing["amount"] = amount
        else:
            items.append(
                {
                    "name": occurrence["name"],
                    "amount": amount,
                    "surface": occurrence["surface"],
                }
            )
    return {"ingredients": items, "method": "full"}


def _extract_baseline(text):
    """对照基线：只认规范名（不含别名）与紧邻的阿拉伯数字用量。"""
    raw = str(text or "")
    matches = list(BASELINE_SURFACE_RE.finditer(raw))
    items = []
    for index, match in enumerate(matches):
        name = match.group(0)
        prev_end = matches[index - 1].end() if index > 0 else 0
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        before = BASELINE_AMOUNT_RE.findall(raw[prev_end : match.start()])
        after = BASELINE_AMOUNT_RE.findall(raw[match.end() : next_start])
        amount = ""
        if before:
            number, unit = before[-1]
            amount = parse_amount_token(number, unit)
        elif after:
            number, unit = after[0]
            amount = parse_amount_token(number, unit)
        items.append({"name": name, "amount": amount, "surface": name})
    return {"ingredients": items, "method": "baseline"}
