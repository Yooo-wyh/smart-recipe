"""SQLite 数据访问层：家庭档案与食谱历史。"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS families (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    members_json TEXT NOT NULL,
    preferences_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER,
    title TEXT NOT NULL,
    request_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    favorite INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (family_id) REFERENCES families (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_history_family ON history (family_id, created_at DESC);
"""

SAMPLE_FAMILY = {
    "name": "示例家庭（三口之家）",
    "members": [
        {
            "name": "爸爸",
            "age": 38,
            "gender": "male",
            "height_cm": 176,
            "weight_kg": 72,
            "activity": "moderate",
            "allergies": [],
            "dislikes": [],
            "conditions": ["高血压"],
            "taste": "清淡",
        },
        {
            "name": "妈妈",
            "age": 36,
            "gender": "female",
            "height_cm": 163,
            "weight_kg": 55,
            "activity": "light",
            "allergies": [],
            "dislikes": [],
            "conditions": [],
            "taste": "适中",
        },
        {
            "name": "小宝",
            "age": 9,
            "gender": "male",
            "height_cm": 135,
            "weight_kg": 30,
            "activity": "active",
            "allergies": ["花生"],
            "dislikes": ["香菜"],
            "conditions": [],
            "taste": "偏甜",
        },
    ],
    "preferences": {
        "allergies": [],
        "dislikes": [],
        "conditions": [],
        "taste": "不限",
    },
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    """每次操作创建独立连接，避免多线程共享连接的问题。"""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self):
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            count = conn.execute("SELECT COUNT(*) AS n FROM families").fetchone()["n"]
            if count == 0:
                self.create_family(
                    SAMPLE_FAMILY["name"],
                    SAMPLE_FAMILY["members"],
                    SAMPLE_FAMILY["preferences"],
                )

    # ---------- 家庭档案 ----------
    def create_family(self, name, members, preferences):
        now = _now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO families (name, members_json, preferences_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    name,
                    json.dumps(members, ensure_ascii=False),
                    json.dumps(preferences, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            family_id = cur.lastrowid
        return self.get_family(family_id)

    def list_families(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM families ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        return [self._row_to_family(row) for row in rows]

    def get_family(self, family_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM families WHERE id = ?", (family_id,)
            ).fetchone()
        return self._row_to_family(row) if row else None

    def update_family(self, family_id, name, members, preferences):
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE families SET name = ?, members_json = ?, preferences_json = ?,"
                " updated_at = ? WHERE id = ?",
                (
                    name,
                    json.dumps(members, ensure_ascii=False),
                    json.dumps(preferences, ensure_ascii=False),
                    _now(),
                    family_id,
                ),
            )
        return self.get_family(family_id) if cur.rowcount else None

    def delete_family(self, family_id) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM families WHERE id = ?", (family_id,))
        return cur.rowcount > 0

    @staticmethod
    def _row_to_family(row):
        return {
            "id": row["id"],
            "name": row["name"],
            "members": json.loads(row["members_json"]),
            "preferences": json.loads(row["preferences_json"] or "{}"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ---------- 食谱历史 ----------
    def save_history(self, family_id, title, request_payload, result):
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO history (family_id, title, request_json, result_json, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    family_id,
                    title,
                    json.dumps(request_payload, ensure_ascii=False),
                    json.dumps(result, ensure_ascii=False),
                    _now(),
                ),
            )
            history_id = cur.lastrowid
        return self.get_history(history_id)

    def list_history(self, family_id=None, limit=30):
        sql = "SELECT * FROM history"
        params = []
        if family_id is not None:
            sql += " WHERE family_id = ?"
            params.append(family_id)
        sql += " ORDER BY favorite DESC, created_at DESC, id DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_history(row, with_result=False) for row in rows]

    def get_history(self, history_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM history WHERE id = ?", (history_id,)
            ).fetchone()
        return self._row_to_history(row, with_result=True) if row else None

    def delete_history(self, history_id) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM history WHERE id = ?", (history_id,))
        return cur.rowcount > 0

    def toggle_favorite(self, history_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT favorite FROM history WHERE id = ?", (history_id,)
            ).fetchone()
            if not row:
                return None
            new_value = 0 if row["favorite"] else 1
            conn.execute(
                "UPDATE history SET favorite = ? WHERE id = ?",
                (new_value, history_id),
            )
        return self.get_history(history_id)

    @staticmethod
    def _row_to_history(row, with_result):
        item = {
            "id": row["id"],
            "family_id": row["family_id"],
            "title": row["title"],
            "favorite": bool(row["favorite"]),
            "created_at": row["created_at"],
        }
        if with_result:
            item["request"] = json.loads(row["request_json"])
            item["result"] = json.loads(row["result_json"])
        else:
            try:
                item["summary"] = json.loads(row["result_json"]).get("summary", "")
            except (ValueError, AttributeError):
                item["summary"] = ""
        return item
