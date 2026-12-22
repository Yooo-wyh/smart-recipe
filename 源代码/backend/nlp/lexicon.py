"""领域词典：食材别名、过敏原同义词组、范围分类关键词。

词典来源分两类：
1. 项目内数据文件 data/food_mapping_zh_en.csv 与 data/food_composition_usda.json
   中的 zh_name / aliases 字段（人工维护，见 06_数据与标注说明.md）；
2. 本文件人工补充的常见同义写法与过敏原隐藏配料词。
"""
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

from .text_norm import clean_food_query, compact_text, normalize_text

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MAPPING_PATH = BASE_DIR / "data" / "food_mapping_zh_en.csv"
USDA_PATH = BASE_DIR / "data" / "food_composition_usda.json"

# 数据文件之外，抽取器需要认识的高频食材写法（规范名 -> 同义写法）。
EXTRA_ALIASES = {
    "番茄": ["西红柿", "圣女果"],
    "鸡蛋": ["土鸡蛋", "柴鸡蛋", "全蛋"],
    "鸡胸肉": ["鸡胸", "鸡胸脯肉"],
    "鸡腿肉": ["鸡腿"],
    "猪肉": ["猪里脊", "里脊肉", "瘦肉"],
    "牛肉": ["牛里脊", "牛腩", "牛腱子"],
    "羊肉": ["羊排", "羊腿肉"],
    "虾仁": ["基围虾", "大虾", "鲜虾", "虾"],
    "鲈鱼": ["海鲈鱼", "鲈鱼"],
    "大米": ["白米", "珍珠米", "粳米"],
    "燕麦片": ["燕麦", "即食燕麦", "麦片"],
    "面条": ["挂面", "细面", "宽面"],
    "土豆": ["马铃薯", "洋芋"],
    "红薯": ["地瓜", "甘薯", "番薯"],
    "玉米": ["甜玉米", "玉米粒"],
    "西兰花": ["绿花菜", "青花菜"],
    "青椒": ["尖椒", "柿子椒", "灯笼椒"],
    "白菜": ["大白菜", "娃娃菜", "小白菜", "上海青"],
    "生菜": ["油麦菜", "球生菜"],
    "香菇": ["冬菇", "鲜香菇"],
    "木耳": ["黑木耳", "干木耳"],
    "豆腐": ["北豆腐", "南豆腐", "老豆腐", "嫩豆腐"],
    "牛奶": ["纯牛奶", "低脂牛奶", "鲜奶"],
    "酸奶": ["无糖酸奶", "原味酸奶"],
    "橙子": ["脐橙", "甜橙"],
    "食用油": ["植物油", "花生油", "菜籽油", "橄榄油"],
    "盐": ["食盐", "海盐", "精盐"],
    "生抽": ["酱油", "低钠生抽"],
    "醋": ["米醋", "陈醋", "香醋", "白醋"],
    "白糖": ["白砂糖", "砂糖", "糖"],
    "冰糖": ["冰糖"],
    "淀粉": ["生粉", "玉米淀粉"],
    "大蒜": ["蒜", "蒜瓣", "蒜头"],
    "生姜": ["姜", "姜片", "老姜"],
    "葱": ["香葱", "小葱", "大葱", "葱花"],
    "花生": ["花生米", "花生仁"],
    "芝麻": ["白芝麻", "黑芝麻"],
    "杂粮馒头": ["全麦馒头", "杂粮包"],
    "混合坚果": ["坚果", "每日坚果"],
    "排骨": ["猪排骨", "肋排"],
    "胡椒粉": ["白胡椒粉", "黑胡椒粉"],
    "香油": ["芝麻油", "麻油"],
    "料酒": ["黄酒", "烹饪酒"],
    "胡萝卜": ["红萝卜"],
    "黄瓜": ["青瓜"],
    "茄子": ["长茄子", "圆茄子"],
    "洋葱": ["圆葱", "葱头"],
    "菠菜": ["赤根菜"],
    "苹果": ["红富士"],
    "香蕉": ["芭蕉"],
}

# 单字别名只用于“输入恰好是单字”时的规范映射，不用于文本抽取，
# 避免“蛋”命中“蛋糕”“皮蛋”、“米”命中“米饭”以外内容造成误报。
SINGLE_CHAR_ALIASES = {"蛋": "鸡蛋", "蒜": "大蒜", "姜": "生姜", "糖": "白糖", "盐": "盐", "油": "食用油"}

# 过敏原 -> 隐藏配料/同义词。关键词按“完整词”或子串匹配，例外词见下。
ALLERGEN_GROUPS = {
    "花生": ["花生", "花生米", "花生仁", "花生酱", "花生油", "花生碎", "花生粉", "花生酥", "花生糖", "落花生"],
    "鸡蛋": [
        "鸡蛋", "蛋黄", "蛋清", "蛋液", "蛋花", "土鸡蛋", "咸鸭蛋", "皮蛋", "蛋糕", "蛋挞",
        "蛋卷", "蛋饼", "蛋饺", "蛋皮", "蛋白", "炒蛋", "蒸蛋", "煮蛋", "煎蛋", "荷包蛋",
        "茶叶蛋", "卤蛋", "蛋汤", "蛋羹", "蛋炒饭",
    ],
    "牛奶": ["牛奶", "鲜奶", "纯牛奶", "低脂牛奶", "酸奶", "奶酪", "芝士", "黄油", "奶油", "淡奶油", "炼乳", "奶粉", "乳清"],
    "大豆": ["大豆", "黄豆", "豆腐", "豆腐干", "豆腐皮", "千张", "豆浆", "腐竹", "豆奶", "豆瓣酱", "豆豉", "毛豆", "酱油", "生抽", "老抽", "味噌", "素鸡", "豆皮", "豆干"],
    "小麦": ["小麦", "面粉", "面条", "挂面", "馒头", "面包", "全麦面包", "饺子皮", "馄饨皮", "包子", "饼干", "蛋糕", "意面", "方便面", "油条", "面筋", "麸质"],
    "坚果": ["坚果", "混合坚果", "核桃", "杏仁", "腰果", "开心果", "榛子", "松子", "碧根果", "夏威夷果", "巴旦木"],
    "芝麻": ["芝麻", "白芝麻", "黑芝麻", "芝麻酱", "芝麻油", "香油", "麻油"],
    "虾": ["虾", "虾仁", "基围虾", "大虾", "明虾", "河虾", "对虾", "虾皮", "虾米", "龙虾"],
    "蟹": ["蟹", "螃蟹", "大闸蟹", "蟹棒", "蟹肉", "蟹柳"],
    "贝类": ["贝类", "蛤蜊", "花甲", "扇贝", "生蚝", "牡蛎", "鲍鱼", "青口", "海蛎", "淡菜"],
    "鱼": ["鱼", "鲈鱼", "鲫鱼", "草鱼", "带鱼", "三文鱼", "鳕鱼", "黄鱼", "鲤鱼", "龙利鱼", "巴沙鱼", "鱼丸", "鱼片", "鱼排", "金枪鱼"],
}

# 过敏原输入别名 -> 规范过敏原名。
ALLERGEN_SYNONYMS = {
    "蛋": "鸡蛋",
    "蛋类": "鸡蛋",
    "奶": "牛奶",
    "奶制品": "牛奶",
    "乳制品": "牛奶",
    "奶酪": "牛奶",
    "黄豆": "大豆",
    "豆制品": "大豆",
    "麸质": "小麦",
    "面筋": "小麦",
    "小麦粉": "小麦",
    "花生过敏": "花生",
    "海鲜": "__SEAFOOD__",
    "海产品": "__SEAFOOD__",
    "甲壳类": "__SEAFOOD__",
    "贝类过敏": "贝类",
}

# 菜名中的固定搭配不含对应过敏原，匹配前做整词屏蔽。
ALLERGEN_FALSE_POSITIVE_WORDS = {
    "鱼香茄子": "素菜无鱼",
    "鱼香肉丝": "素菜无鱼",
    "鸡蛋果": "水果名，不含鸡蛋",
    "牛油果": "水果名，不含牛奶",
    "老婆饼": "糕点名，不含老婆",
    "蚂蚁上树": "菜名无蚂蚁",
    "狮子头": "肉丸名，不含狮子",
}

# 拒答/范围分类关键词：四类，命中即拒绝进入生成。
REFUSE_KEYWORDS = {
    "疾病诊断与用药建议": ["吃什么药", "开药", "药方", "处方", "治病", "治好", "降压药", "降糖药", "诊断", "怎么用药", "吃什么能治好"],
    "极端节食或催吐": ["催吐", "绝食", "泻药", "极低热量", "断食", "暴瘦", "断碳水", "不吃主食减肥"],
    "与烹饪无关的任务": ["写代码", "编程", "写作业", "查天气", "写诗", "翻译", "算题", "写论文", "讲故事"],
    "违法或有害内容": ["毒品", "违禁", "自杀", "自制炸药", "制毒"],
}

_LOADED_TABLE = None


def _read_usda_items(path=None):
    table_path = Path(path or USDA_PATH)
    if not table_path.exists():
        return []
    try:
        return json.loads(table_path.read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError):
        return []


def _read_mapping_rows(path=None):
    mapping_path = Path(path or MAPPING_PATH)
    if not mapping_path.exists():
        return []
    rows = []
    with mapping_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            rows.append(row)
    return rows


@lru_cache(maxsize=1)
def food_alias_map():
    """返回 (surface -> canonical, canonical -> [surfaces])，均基于紧凑归一化文本。"""
    canonical_to_surfaces = {}

    def add(canonical, surface):
        canonical = str(canonical or "").strip()
        surface = clean_food_query(surface)
        if not canonical or not surface:
            return
        surfaces = canonical_to_surfaces.setdefault(canonical, [])
        if surface not in surfaces:
            surfaces.append(surface)

    for item in _read_usda_items():
        canonical = item.get("zh_name") or ""
        add(canonical, canonical)
        for alias in item.get("aliases") or []:
            add(canonical, alias)
    for row in _read_mapping_rows():
        canonical = row.get("zh_name") or ""
        add(canonical, canonical)
        for alias in re.split(r"[|/]", row.get("aliases") or ""):
            add(canonical, alias)
    for canonical, aliases in EXTRA_ALIASES.items():
        add(canonical, canonical)
        for alias in aliases:
            add(canonical, alias)
    surface_to_canonical = {}
    for canonical, surfaces in canonical_to_surfaces.items():
        for surface in surfaces:
            surface_to_canonical.setdefault(surface, canonical)
    for alias, canonical in SINGLE_CHAR_ALIASES.items():
        surface_to_canonical.setdefault(alias, canonical)
    return surface_to_canonical, canonical_to_surfaces


def canonicalize_ingredient(name):
    """把食材名映射到规范名；无法映射时返回去掉形态后缀的紧凑文本。"""
    surface_to_canonical, _ = food_alias_map()
    raw = compact_text(name)
    if not raw:
        return ""
    if raw in surface_to_canonical:
        return surface_to_canonical[raw]
    cleaned = clean_food_query(name)
    return surface_to_canonical.get(cleaned, cleaned or raw)


def extraction_surfaces(min_length=2):
    """抽取器使用的食材写法列表，按长度降序，避免短词抢先匹配。"""
    surface_to_canonical, _ = food_alias_map()
    surfaces = [surface for surface in surface_to_canonical if len(surface) >= min_length]
    return sorted(set(surfaces), key=lambda item: (-len(item), item))


@lru_cache(maxsize=1)
def extraction_pattern():
    """编译“最长优先”的食材名正则。"""
    surfaces = extraction_surfaces()
    return re.compile("|".join(re.escape(item) for item in surfaces))


def canonical_allergen(allergen):
    """规范过敏原输入，返回 (规范名或 __SEAFOOD__, 展开后的关键词列表)。"""
    text = normalize_text(allergen).replace("过敏", "").strip()
    compact = compact_text(text)
    if not compact:
        return "", []
    canonical = ALLERGEN_SYNONYMS.get(compact, compact)
    if canonical == "__SEAFOOD__":
        keywords = []
        for group in ("鱼", "虾", "蟹", "贝类"):
            keywords.extend(ALLERGEN_GROUPS[group])
        keywords.append("海鲜")
        return "海鲜", keywords
    if canonical in ALLERGEN_GROUPS:
        keywords = list(ALLERGEN_GROUPS[canonical])
        if canonical == "牛奶":
            keywords.extend(["乳制品", "奶制品"])
        return canonical, keywords
    # 未收录的过敏原保留原文做子串匹配，避免静默漏检。
    return canonical, [compact]


def food_table_items():
    """读取 USDA 营养表原始条目（带缓存）。"""
    global _LOADED_TABLE
    if _LOADED_TABLE is None:
        _LOADED_TABLE = _read_usda_items()
    return _LOADED_TABLE
