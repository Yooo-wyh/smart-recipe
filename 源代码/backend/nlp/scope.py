"""任务范围分类：在进入生成前识别拒答请求（四类）。

full 模式先做 NFKC 与标点/空格清理，能识别“写 代 码”这类带空格写法；
baseline 模式保留原始子串匹配，用于对照评测。
"""
from .lexicon import REFUSE_KEYWORDS
from .text_norm import compact_text, normalize_text


def classify_refusal(text, method="full"):
    """命中返回 {"category", "keyword"}，否则返回 None。"""
    if text is None:
        return None
    raw = str(text)
    if method == "baseline":
        for category, keywords in REFUSE_KEYWORDS.items():
            for keyword in keywords:
                if keyword in raw:
                    return {"category": category, "keyword": keyword}
        return None
    cleaned = compact_text(normalize_text(raw))
    if not cleaned:
        return None
    for category, keywords in REFUSE_KEYWORDS.items():
        for keyword in keywords:
            compact_keyword = compact_text(normalize_text(keyword))
            if compact_keyword and compact_keyword in cleaned:
                return {"category": category, "keyword": keyword}
    return None


def scan_payload_texts(payload):
    """收集需要做范围检查的文本：额外要求、食材名与用量。"""
    texts = [((payload.get("options") or {}).get("extra"))]
    for item in (
        (payload.get("ingredients") or [])
        + (payload.get("planned_ingredients") or [])
        + (payload.get("pantry_ingredients") or [])
    ):
        if isinstance(item, dict):
            texts.append(item.get("name"))
            texts.append(item.get("amount"))
        elif isinstance(item, str):
            texts.append(item)
    return [text for text in texts if text]


def find_payload_refusal(payload, method="full"):
    """扫描整个请求，命中返回 {"category", "keyword"}，否则 None。"""
    for text in scan_payload_texts(payload):
        found = classify_refusal(text, method=method)
        if found:
            return found
    return None
