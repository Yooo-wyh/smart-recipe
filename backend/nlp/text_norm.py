"""中文文本归一化与字符 n-gram TF-IDF 向量工具。

本模块不依赖第三方分词库：面向食材名、菜名这类短文本，使用
NFKC 归一化 + 标点清空 + 字符 1~3 gram 表示，既能处理中文同义别名，
也能对“番茄块”“西红市”这类带形态后缀或错别字的查询做相似度排序。
"""
import math
import re
import unicodedata
from collections import Counter

_PUNCT_RE = re.compile(
    r"[\s\u3000，。、；：！？,.;:!?/\\|()（）\[\]【】{}<>《》\"'“”‘’·~`@#$%^&*+=_-]+"
)
_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
_PREP_TERMS_RE = re.compile(
    r"(切块|切丝|切丁|切片|切段|切末|切碎|剁碎|去皮|去骨|去核|洗净|适量|少许|若干|大概|大约|约)"
)
_QUANTITY_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:kg|千克|公斤|g|克|ml|毫升|l|升|个|只|根|颗|粒|朵|瓣|片|块|条|把|勺|汤匙|茶匙|碗|杯|盒|袋|瓶|罐|包|束)?",
    re.IGNORECASE,
)
# 中文数量必须带量词，避免把“三文鱼”的“三”当数量剥掉。
_CHINESE_QUANTITY_RE = re.compile(
    r"(?:约|大约|大概)?[一二两三四五六七八九十半]+\s*(?:kg|千克|公斤|克|ml|毫升|l|升|斤|两|个|只|根|颗|棵|粒|朵|瓣|片|块|条|把|勺|汤匙|茶匙|碗|杯|盒|袋|瓶|罐|包|束)",
    re.IGNORECASE,
)
_PREP_SUFFIXES = ("片", "丝", "丁", "块", "末", "泥", "段", "粒", "条", "碎", "蓉", "瓣", "颗", "棵")


def normalize_text(text):
    """NFKC 归一化（全角数字/字母转半角）并压缩空白与标点。"""
    value = unicodedata.normalize("NFKC", str(text or "")).strip().lower()
    value = _PAREN_RE.sub(" ", value)
    value = _PUNCT_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def compact_text(text):
    """去掉全部空白与标点，用于精确键匹配。"""
    return re.sub(r"\s+", "", normalize_text(text))


def strip_quantity(text):
    """去掉查询中的数量片段，如“番茄 2 个”里的“2 个”。"""
    value = normalize_text(text)
    value = _PREP_TERMS_RE.sub(" ", value)
    value = _CHINESE_QUANTITY_RE.sub(" ", value)
    value = _QUANTITY_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def strip_preparation_suffix(text):
    """去掉单个形态后缀：番茄块->番茄、鸡胸肉片->鸡胸肉、土豆丝->土豆。"""
    value = compact_text(text)
    if len(value) >= 3:
        for suffix in _PREP_SUFFIXES:
            if value.endswith(suffix) and len(value) - 1 >= 2:
                # “面条”本身是完整食材名，不剥离成“面”；“蒜瓣”由别名表处理。
                if value in {"面条", "油条", "薯条", "粉条", "蒜瓣", "姜片", "葱段"}:
                    break
                return value[: -len(suffix)]
    return value


def clean_food_query(text):
    """食材查询归一化：去括号/数量/烹饪词/形态后缀，输出紧凑字符串。"""
    value = strip_quantity(text)
    value = compact_text(value)
    return strip_preparation_suffix(value)


def char_ngrams(text, n_min=1, n_max=3):
    """生成字符 n-gram 计数；中文短文本不需要分词即可工作。"""
    value = compact_text(text)
    grams = Counter()
    length = len(value)
    for n in range(n_min, min(n_max, length) + 1):
        for index in range(0, length - n + 1):
            grams[value[index : index + n]] += 1
    return grams


class TfidfCharNgramIndex:
    """字符 n-gram TF-IDF 倒排索引与余弦相似度检索。"""

    def __init__(self, n_min=1, n_max=3):
        self.n_min = n_min
        self.n_max = n_max
        self.vocabulary = {}
        self.idf = {}
        self.vectors = []
        self.norms = []

    def _vector(self, grams):
        vector = {}
        for gram, count in grams.items():
            index = self.vocabulary.get(gram)
            if index is None:
                continue
            # 次线性词频，降低长文档中高频单字的权重。
            weight = (1.0 + math.log(count)) * self.idf[gram]
            if weight:
                vector[index] = weight
        return vector

    @staticmethod
    def _norm(vector):
        return math.sqrt(sum(value * value for value in vector.values())) or 1.0

    def fit(self, documents):
        """documents 为文本列表；构建词表、IDF 与文档向量。"""
        grams_list = [char_ngrams(doc, self.n_min, self.n_max) for doc in documents]
        df = Counter()
        for grams in grams_list:
            for gram in grams:
                df[gram] += 1
        total = max(len(documents), 1)
        self.vocabulary = {}
        self.idf = {}
        for gram in sorted(df):
            self.vocabulary[gram] = len(self.vocabulary)
            self.idf[gram] = math.log((total + 1.0) / (df[gram] + 1.0)) + 1.0
        self.vectors = []
        self.norms = []
        for grams in grams_list:
            vector = self._vector(grams)
            self.vectors.append(vector)
            self.norms.append(self._norm(vector))
        return self

    def similarities(self, query):
        """返回查询与每个文档的余弦相似度列表。"""
        query_vector = self._vector(char_ngrams(query, self.n_min, self.n_max))
        query_norm = self._norm(query_vector)
        # 文档向量与查询向量都只保存词表内的非零权重，遍历较小的一方即可。
        if len(self.vectors) and len(query_vector) < len(self.vectors[0]):
            scores = []
            for vector, norm in zip(self.vectors, self.norms):
                dot = sum(weight * vector.get(key, 0.0) for key, weight in query_vector.items())
                scores.append(dot / (query_norm * norm) if dot else 0.0)
            return scores
        scores = []
        for vector, norm in zip(self.vectors, self.norms):
            dot = sum(weight * query_vector.get(key, 0.0) for key, weight in vector.items())
            scores.append(dot / (query_norm * norm) if dot else 0.0)
        return scores
