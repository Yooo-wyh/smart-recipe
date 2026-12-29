"""食材名检索与排序：别名精确匹配 + 字符 n-gram TF-IDF 相似度兜底。

两种模式用于对照评测：
- baseline：仅对原始查询做括号剥离与形态后缀剥离，然后精确查表；
- full：NFKC 归一化、数量/烹饪词清理、别名映射，未命中时用字符
  n-gram TF-IDF 余弦相似度排序，并设置阈值拒识低置信候选。
"""
import re

from .text_norm import (
    TfidfCharNgramIndex,
    clean_food_query,
    compact_text,
    normalize_text,
    strip_quantity,
)

_PREP_SUFFIXES = ("片", "丝", "丁", "块", "末", "泥", "段", "粒", "条", "碎", "蓉", "瓣", "颗", "棵")
_BASELINE_SUFFIXES = ("片", "丝", "丁", "块", "末", "泥", "段", "粒", "条")


def edit_distance(left, right):
    """Levenshtein 编辑距离，用于短食材名的错别字容错。"""
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, char_left in enumerate(left, start=1):
        current = [i]
        for j, char_right in enumerate(right, start=1):
            cost = 0 if char_left == char_right else 1
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + cost,
                )
            )
        previous = current
    return previous[-1]


class FoodRetriever:
    def __init__(self, entries, aliases_by_name=None, n_min=1, n_max=3):
        """entries: {canonical_name: entry_dict}；aliases_by_name: {canonical: [aliases]}。"""
        self.entries = entries
        self.aliases_by_name = aliases_by_name or {}
        self.exact_map = {}
        self.raw_exact_map = {}
        self.surfaces = []
        self.documents = []
        self.order = []
        for name in entries:
            self.order.append(name)
            surfaces = [name] + list(self.aliases_by_name.get(name) or [])
            for surface in surfaces:
                raw_surface = str(surface or "").strip()
                if raw_surface:
                    self.raw_exact_map.setdefault(raw_surface, name)
                key = compact_text(surface)
                if key:
                    self.exact_map.setdefault(key, name)
                    self.surfaces.append((key, name))
            document = " ".join(compact_text(surface) for surface in surfaces if surface)
            self.documents.append(document)
        self.index = TfidfCharNgramIndex(n_min=n_min, n_max=n_max).fit(self.documents)

    @classmethod
    def from_table_items(cls, items):
        entries = {}
        aliases = {}
        for item in items or []:
            if item.get("match_status") == "unmapped":
                continue
            name = item.get("zh_name")
            if not name:
                continue
            entries[name] = item
            aliases[name] = list(item.get("aliases") or [])
        return cls(entries, aliases)

    @classmethod
    def from_index(cls, index):
        from .lexicon import food_alias_map

        entries = {}
        aliases = {}
        for key, entry in index.items():
            name = entry.get("zh_name") or key
            entries[name] = entry
            aliases.setdefault(name, []).append(key)
        surface_to_canonical, _ = food_alias_map()
        for surface, canonical in surface_to_canonical.items():
            if canonical in entries:
                aliases.setdefault(canonical, []).append(surface)
        return cls(entries, aliases)

    def baseline_match(self, query):
        """基线：不做 NFKC/别名归一化/相似度检索，仅剥离括号与后缀后精确查表。"""
        text = str(query or "").strip()
        if not text:
            return None
        key = text
        if key in self.raw_exact_map:
            return self._result(self.raw_exact_map[key], 1.0, "exact")
        key = re.sub(r"[（(].*?[）)]", "", key).strip()
        if key in self.raw_exact_map:
            return self._result(self.raw_exact_map[key], 1.0, "exact")
        for suffix in _BASELINE_SUFFIXES:
            if key.endswith(suffix) and key[: -len(suffix)] in self.raw_exact_map:
                return self._result(
                    self.raw_exact_map[key[: -len(suffix)]], 1.0, "suffix"
                )
        return None

    def _edit_candidates(self, query, top_k=5):
        """对全部别名/规范名做编辑距离打分；长词允许 2 个字符的编辑。"""
        best_scores = {}
        for surface, name in self.surfaces:
            if abs(len(surface) - len(query)) > 2:
                continue
            # 复合菜名边界：查询里完整包含某个食材/别名（如“鸡蛋果”含“鸡蛋”、
            # “西红柿炒蛋”含“西红柿”）时，不把它当成该食材的错别字变体。
            if surface != query and surface in query:
                continue
            distance = edit_distance(query, surface)
            max_length = max(len(query), len(surface), 1)
            if distance == 0:
                similarity = 1.0
            elif max_length == 2 and distance == 1 and query[0] == surface[0]:
                # 两字食材只允许首字相同的单字错写，如“豆付 -> 豆腐”；
                # 避免“芒果”被误配到“苹果”。
                similarity = 0.65
            elif distance <= 1 or (max_length >= 5 and distance <= 2):
                similarity = 1.0 - distance / float(max_length)
            else:
                continue
            if similarity > best_scores.get(name, 0.0):
                best_scores[name] = similarity
        ranked = sorted(best_scores.items(), key=lambda pair: (-pair[1], pair[0]))[:top_k]
        return [
            self._result(name, round(score, 4), "edit_fuzzy") for name, score in ranked
        ]

    def search(self, query, top_k=5):
        """返回按相似度降序的候选列表；查询为空时返回空列表。

        排序策略：精确别名 -> 编辑距离容错 -> 字符 n-gram TF-IDF 余弦相似度。
        """
        text = normalize_text(query)
        if not text:
            return []
        cleaned = clean_food_query(query)
        if cleaned in self.exact_map:
            return [self._result(self.exact_map[cleaned], 1.0, "exact")]
        quantity_cleaned = compact_text(strip_quantity(text))
        if quantity_cleaned in self.exact_map:
            return [self._result(self.exact_map[quantity_cleaned], 1.0, "normalized_exact")]
        edit_candidates = self._edit_candidates(cleaned or text, top_k=top_k)
        if edit_candidates:
            return edit_candidates
        scores = self.index.similarities(cleaned or text)
        ranked = sorted(
            zip(self.order, scores), key=lambda pair: (-pair[1], pair[0])
        )[:top_k]
        return [
            self._result(name, round(score, 4), "tfidf")
            for name, score in ranked
            if score > 0
        ]

    def match(self, query, mode="full", threshold=0.60):
        """返回最优匹配结果或 None。

        mode='baseline' 走精确查表基线；mode='full' 使用归一化 + 检索，
        相似度低于 threshold 时返回 None（宁可标记未匹配，不假装命中）。
        """
        if mode == "baseline":
            return self.baseline_match(query)
        candidates = self.search(query, top_k=5)
        if not candidates:
            return None
        best = candidates[0]
        if best["method"] in {"exact", "normalized_exact"} or best["score"] >= threshold:
            return best
        return None

    def _result(self, name, score, method):
        return {
            "zh_name": name,
            "entry": self.entries[name],
            "score": float(score),
            "method": method,
        }
