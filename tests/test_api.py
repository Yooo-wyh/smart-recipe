"""接口与核心逻辑测试。运行：pytest -q"""
import json

import pytest

import app as app_module
from app import create_app
from backend.nutrition import family_targets
from backend.recipe_service import (
    PROMPT_VERSION,
    RecipeConstraintError,
    build_messages,
    generate_plan,
    is_seasoning,
    normalize_plan,
    parse_json_payload,
)


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DB_PATH": tmp_path / "test.db",
            "LLM_API_KEY": "",
            "SECRET_KEY": "test",
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def test_health_reports_demo_mode(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["ok"] is True
    assert body["data"]["demo_mode"] is True
    assert response.headers.get("X-Request-ID")


def test_internal_error_returns_json(app):
    """未捕获异常应返回统一 JSON，而不是 Flask 默认 HTML 堆栈页。"""
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def boom():
        raise RuntimeError("boom")

    app.add_url_rule("/__boom", "boom", boom)
    response = app.test_client().get("/__boom")
    assert response.status_code == 500
    body = response.get_json()
    assert body["ok"] is False
    assert body["error"]["code"] == "internal_error"
    assert response.headers.get("X-Request-ID")


def test_seed_family_and_list(client):
    response = client.get("/api/families")
    assert response.status_code == 200
    families = response.get_json()["data"]
    assert len(families) >= 1
    assert families[0]["members"]


def test_create_family_validation(client):
    response = client.post("/api/families", json={"name": "", "members": []})
    assert response.status_code == 400
    assert response.get_json()["ok"] is False


def test_create_and_update_family(client):
    payload = {
        "name": "测试之家",
        "members": [
            {
                "name": "小明",
                "age": 30,
                "gender": "male",
                "height_cm": 175,
                "weight_kg": 70,
                "activity": "moderate",
                "allergies": ["花生"],
                "dislikes": [],
                "conditions": ["高血压"],
                "taste": "清淡",
            }
        ],
        "preferences": {"allergies": [], "conditions": [], "taste": "不限"},
    }
    created = client.post("/api/families", json=payload)
    assert created.status_code == 201
    family = created.get_json()["data"]
    # 偏好已迁移到成员级
    assert family["members"][0]["allergies"] == ["花生"]
    assert family["members"][0]["conditions"] == ["高血压"]

    payload["name"] = "测试之家（改）"
    updated = client.put("/api/families/{}".format(family["id"]), json=payload)
    assert updated.status_code == 200
    assert updated.get_json()["data"]["name"] == "测试之家（改）"


def test_generate_demo_and_history_flow(client):
    families = client.get("/api/families").get_json()["data"]
    family_id = families[0]["id"]
    response = client.post(
        "/api/generate",
        json={
            "family_id": family_id,
            "ingredients": [{"name": "番茄", "amount": "3 个"}, {"name": "鸡蛋", "amount": "6 个"}],
            "options": {"meals_per_day": 4, "budget_yuan": 120, "max_minutes": 45, "extra": "清淡"},
        },
    )
    assert response.status_code == 200
    data = response.get_json()["data"]
    result = data["result"]
    assert result["meta"]["demo"] is True
    assert len(result["meals"]) >= 3
    assert result["daily_nutrition"]["calories"] > 0
    assert len(result["targets"]["members"]) >= 1
    assert result["usda_nutrition_summary"]["available"] is True
    assert result["usda_daily_nutrition"]["calories"] is not None
    assert result["member_daily"]
    assert abs(sum(row["share"] for row in result["member_daily"]) - 1.0) < 0.01
    assert "history_id" in data

    history = client.get("/api/history?family_id={}".format(family_id))
    assert history.status_code == 200
    items = history.get_json()["data"]
    assert len(items) >= 1

    history_id = data["history_id"]
    detail = client.get("/api/history/{}".format(history_id))
    assert detail.status_code == 200
    assert detail.get_json()["data"]["result"]["title"] == result["title"]
    assert detail.get_json()["data"]["result"]["usda_daily_nutrition"]

    favorite = client.post("/api/history/{}/favorite".format(history_id))
    assert favorite.status_code == 200
    assert favorite.get_json()["data"]["favorite"] is True

    deleted = client.delete("/api/history/{}".format(history_id))
    assert deleted.status_code == 200


def test_generate_rejects_bad_options(client):
    families = client.get("/api/families").get_json()["data"]
    response = client.post(
        "/api/generate",
        json={"family_id": families[0]["id"], "options": {"meals_per_day": 9}},
    )
    assert response.status_code == 400


def test_generate_refuses_out_of_scope(client):
    """入口关键词拦截：四类拒答请求返回 400 out_of_scope，不进入生成。"""
    families = client.get("/api/families").get_json()["data"]
    for extra in ["帮我写代码", "高血压吃什么药", "催吐减肥", "帮我查天气"]:
        response = client.post(
            "/api/generate",
            json={"family_id": families[0]["id"], "options": {"extra": extra}},
        )
        assert response.status_code == 400
        assert response.get_json()["error"]["code"] == "out_of_scope"


def test_rejects_oversized_body(client):
    """JSON 请求体不走表单解析，需验证入口处的 64 KB 拦截确实生效。"""
    families = client.get("/api/families").get_json()["data"]
    huge = b'{"family_id": %d, "extra": "%s"}' % (
        families[0]["id"],
        b"a" * (200 * 1024),
    )
    response = client.post("/api/generate", data=huge, content_type="application/json")
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "payload_too_large"


def test_accepts_body_below_limit(client):
    """正常大小的请求不应被误拦。"""
    families = client.get("/api/families").get_json()["data"]
    response = client.post(
        "/api/generate",
        json={
            "family_id": families[0]["id"],
            "ingredients": [{"name": "番茄", "amount": "2 个"}],
            "options": {"meals_per_day": 2},
            "force_demo": True,
        },
    )
    assert response.status_code == 200


def test_generate_stream_demo(client):
    """流式接口应至少发送状态与最终结果事件。"""
    family_id = client.get("/api/families").get_json()["data"][0]["id"]
    response = client.post(
        "/api/generate/stream",
        json={
            "family_id": family_id,
            "ingredients": [{"name": "番茄", "amount": "2 个"}],
            "options": {"meals_per_day": 2, "max_minutes": 30},
        },
    )
    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"
    text = response.get_data(as_text=True)
    assert "event: status" in text
    assert "event: result" in text

    result_data = None
    blocks = text.split("\n\n")
    for block in blocks:
        lines = block.splitlines()
        if "event: result" in lines:
            for line in lines:
                if line.startswith("data: "):
                    result_data = json.loads(line[6:])
    assert result_data is not None
    assert result_data["result"]["meta"]["demo"] is True
    assert result_data["history_id"]


def test_generate_unknown_family(client):
    response = client.post("/api/generate", json={"family_id": 99999})
    assert response.status_code == 404
    body = response.get_json()
    assert body["error"]["code"] == "family_not_found"
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]


def test_parse_json_payload_handles_fences():
    text = '```json\n{"title": "测试"}\n```'
    assert parse_json_payload(text)["title"] == "测试"
    with pytest.raises(ValueError):
        parse_json_payload("这里没有 JSON")


def test_normalize_detects_allergen_and_totals():
    family = {
        "name": "过敏测试",
        "members": [
            {
                "name": "阿华",
                "age": 28,
                "gender": "female",
                "height_cm": 165,
                "weight_kg": 55,
                "activity": "light",
                "allergies": ["花生"],
                "dislikes": [],
                "conditions": [],
                "taste": "不限",
            }
        ],
        "preferences": {"allergies": [], "conditions": []},
    }
    raw = {
        "title": "花生测试",
        "meals": [
            {
                "name": "午餐",
                "dishes": [
                    {
                        "name": "宫保鸡丁",
                        "ingredients": [{"name": "花生米", "amount": "30 g"}],
                        "steps": ["炒制"],
                        "nutrition": {"calories": 300, "protein_g": 20},
                        "cooking_time_min": 20,
                        "tips": "",
                    }
                ],
            }
        ],
        "shopping_list": [],
        "health_notes": [],
        "allergen_warnings": [],
    }
    result = normalize_plan(raw, family, [], {"meals_per_day": 3})
    assert any("花生" in warning for warning in result["allergen_warnings"])
    assert result["daily_nutrition"]["calories"] == 300
    assert result["daily_nutrition"]["carbs_g"] == 0
    assert result["targets"]["total"]["calories"] > 0
    assert result["targets"]["total"]["fiber_g"] == 25


def test_shopping_list_equals_planned_ingredients():
    """购物清单应以计划购买食材为基础，并按类别分类。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    raw = {
        "title": "测试",
        "meals": [
            {"name": "午餐", "dishes": [{
                "name": "番茄炒蛋",
                "ingredients": [{"name": "番茄", "amount": "2 个"}, {"name": "鸡蛋", "amount": "3 个"}, {"name": "食用油", "amount": "10 ml"}],
                "steps": ["炒"],
                "nutrition": {"calories": 200},
                "cooking_time_min": 10,
                "tips": "",
            }]}
        ],
    }
    planned = [{"name": "番茄", "amount": "2 个"}, {"name": "鸡蛋", "amount": "3 个"}]
    result = normalize_plan(raw, family, [], {"meals_per_day": 3}, planned_ingredients=planned)
    names = [item["name"] for item in result["shopping_list"]]
    assert "番茄" in names and "鸡蛋" in names
    categories = {item["name"]: item["category"] for item in result["shopping_list"]}
    assert categories["番茄"] == "蔬菜"
    assert categories["鸡蛋"] == "肉蛋"
    # 食用油是调料，不应出现在清单外食材警告中
    assert "食用油" not in result["out_of_list_ingredients"]


def _single_meal_raw(dishes):
    return {"title": "测试", "meals": [{"name": "午餐", "dishes": dishes}]}


def test_family_level_preferences_are_not_dropped():
    """旧接口的家庭级 preferences 仍需生效，不能被静默丢弃。"""
    family = {
        "name": "旧接口家庭",
        "members": [
            {"name": "甲", "age": 40, "gender": "male", "height_cm": 175, "weight_kg": 75,
             "activity": "moderate", "taste": "不限"}
        ],
        # 旧版格式：偏好只写在家庭级
        "preferences": {"allergies": ["花生"], "dislikes": ["香菜"], "conditions": ["高血压"]},
    }
    raw = _single_meal_raw([
        {
            "name": "宫保鸡丁",
            "ingredients": [{"name": "花生米", "amount": "30 g"}, {"name": "香菜", "amount": "少许"}],
            "steps": ["炒制"],
            "nutrition": {"calories": 300, "sodium_mg": 600},
            "cooking_time_min": 20,
            "tips": "",
        }
    ])
    result = normalize_plan(raw, family, [], {"meals_per_day": 1})

    assert any("花生" in warning for warning in result["allergen_warnings"])
    assert any("忌口食材「香菜」" in note for note in result["health_notes"])
    # 家庭级高血压应下推到成员，钠目标从 2400 降到 1800
    assert result["targets"]["members"][0]["sodium_mg"] == 1800
    assert result["targets"]["total"]["sodium_mg"] == 1800


def test_shopping_includes_dish_ingredients_missing_from_plan():
    """演示/旧逻辑下，未列入计划购买但菜谱需要的食材可补进购物清单。

    严格模式会在 generate_plan 上层拒绝这类真实模型结果，见
    test_strict_whitelist_rejects_out_of_list_ingredient。
    """
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    raw = _single_meal_raw([
        {
            "name": "番茄炒蛋",
            "ingredients": [
                {"name": "番茄", "amount": "2 个"},
                {"name": "鸡蛋", "amount": "3 个"},
                {"name": "食用油", "amount": "10 ml"},
            ],
            "steps": ["炒"],
            "nutrition": {"calories": 200},
            "cooking_time_min": 10,
            "tips": "",
        }
    ])
    planned = [{"name": "番茄", "amount": "2 个"}]
    result = normalize_plan(raw, family, [], {"meals_per_day": 3}, planned_ingredients=planned)
    names = [item["name"] for item in result["shopping_list"]]

    assert "番茄" in names
    assert "鸡蛋" in names
    assert "食用油" not in names
    assert {item["name"]: item["category"] for item in result["shopping_list"]}["鸡蛋"] == "肉蛋"


def test_generate_reports_meals_and_time_mismatch(client):
    """餐数与单餐耗时超限时应给出提示，而不是静默忽略。"""
    families = client.get("/api/families").get_json()["data"]
    response = client.post(
        "/api/generate",
        json={
            "family_id": families[0]["id"],
            "ingredients": [{"name": "番茄", "amount": "3 个"}],
            "options": {"meals_per_day": 2, "budget_yuan": 100, "max_minutes": 30},
        },
    )
    assert response.status_code == 200
    result = response.get_json()["data"]["result"]
    # 演示引擎应严格按 2 餐生成
    assert len(result["meals"]) == 2
    notes = " ".join(result["health_notes"])
    assert "超过单餐上限" in notes


def test_model_self_reported_allergen_warning_is_not_a_review_hit():
    """复核指标只统计系统关键词命中，不把模型自述当成独立校验结果。"""
    family = {
        "name": "无过敏家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    raw = _single_meal_raw([
        {
            "name": "番茄炒蛋",
            "ingredients": [{"name": "番茄", "amount": "1 个"}],
            "steps": ["炒制"],
            "nutrition": {"calories": 200},
            "cooking_time_min": 10,
            "tips": "",
        }
    ])
    raw["allergen_warnings"] = ["模型提示：可能含有花生"]
    result = normalize_plan(raw, family, [], {"meals_per_day": 1})
    assert result["meta"]["checks"]["allergen_hits"] == 0
    assert result["meta"]["checks"]["allergen_warnings_total"] == 1
    assert result["allergen_warnings"] == ["模型提示：可能含有花生"]


def test_seasoning_detection_does_not_swallow_vegetables():
    """单字调料不能靠子串匹配，否则油麦菜、蒜苔等蔬菜会从购物清单消失。"""
    for name in ["油麦菜", "蒜苔", "蒜薹", "蒜苗", "牛油果", "花椒芽", "芝麻菜"]:
        assert is_seasoning(name) is False, name
    for name in ["食用油", "花生油", "蒜末", "姜片", "葱花", "黑胡椒粉", "陈醋", "食醋", "植物油（非花生油）"]:
        assert is_seasoning(name) is True, name
    for name in ["水", "温水", "清水", "热水"]:
        assert is_seasoning(name) is True, name
    for name in ["食盐", "海盐", "白砂糖", "细砂糖", "胡椒", "葱姜蒜"]:
        assert is_seasoning(name) is True, name
    for name in ["姜、蒜", "姜蒜", "葱/姜/蒜", "蒜末、姜片", "葱和姜"]:
        assert is_seasoning(name) is True, name
    assert is_seasoning("姜、牛肉") is False


def test_shopping_includes_leafy_vegetable():
    """归一化层：油麦菜等含调料字的食材仍应被识别为清单外食材。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    raw = _single_meal_raw([
        {
            "name": "清炒油麦菜",
            "ingredients": [{"name": "油麦菜", "amount": "400 g"}, {"name": "大蒜", "amount": "2 瓣"}],
            "steps": ["炒制"],
            "nutrition": {"calories": 80},
            "cooking_time_min": 5,
            "tips": "",
        }
    ])
    result = normalize_plan(raw, family, [], {"meals_per_day": 1})
    names = [item["name"] for item in result["shopping_list"]]
    assert "油麦菜" in names
    assert "大蒜" not in names
    assert "油麦菜" in result["out_of_list_ingredients"]


def test_pantry_ingredients_are_allowed_and_not_in_shopping():
    """家中常备食材可进入白名单，但不进入计划购买清单。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    raw = _single_meal_raw([
        {
            "name": "米饭配蛋",
            "ingredients": [
                {"name": "大米", "amount": "100 g"},
                {"name": "鸡蛋", "amount": "1 个"},
                {"name": "番茄", "amount": "1 个"},
            ],
            "steps": ["蒸煮"],
            "nutrition": {"calories": 300},
            "cooking_time_min": 15,
            "tips": "",
        }
    ])
    result = normalize_plan(
        raw,
        family,
        [],
        {"meals_per_day": 1},
        planned_ingredients=[{"name": "番茄", "amount": "2 个"}],
        pantry_ingredients=[{"name": "大米", "amount": "适量"}, {"name": "鸡蛋", "amount": "适量"}],
    )
    assert "大米" not in result["out_of_list_ingredients"]
    assert "鸡蛋" not in result["out_of_list_ingredients"]
    shopping_names = [item["name"] for item in result["shopping_list"]]
    assert "番茄" in shopping_names
    assert "大米" not in shopping_names and "鸡蛋" not in shopping_names


def test_prompt_v15_includes_pantry_and_time_rules():
    """提示词 v1.5 应包含家中常备清单、单餐时间预算、每餐能量与钠目标规则。"""
    assert PROMPT_VERSION == "v1.5"
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    messages = build_messages(
        family,
        [{"name": "番茄", "amount": "2 个"}],
        [{"name": "鸡胸肉", "amount": "300 g"}],
        {"meals_per_day": 3, "max_minutes": 30, "budget_yuan": 100, "extra": ""},
        {"total": {"calories": 1800, "sodium_mg": 1800}},
        pantry_ingredients=[{"name": "大米", "amount": "适量"}],
    )
    system_prompt = messages[0]["content"]
    user_prompt = messages[1]["content"]
    assert "家中常备" in system_prompt
    assert "单餐最长耗时" in system_prompt
    assert "cooking_time_min" in system_prompt
    assert "80%–100%" in system_prompt
    assert "家中常备食材" in user_prompt and "大米" in user_prompt


def test_pantry_payload_validation_and_demo_generation(client):
    """pantry_ingredients 需做数组/长度校验，合法时可用于演示生成。"""
    family_id = client.get("/api/families").get_json()["data"][0]["id"]
    bad = client.post(
        "/api/generate",
        json={"family_id": family_id, "pantry_ingredients": "大米", "options": {"meals_per_day": 3}},
    )
    assert bad.status_code == 400
    too_many = [{"name": "食材{}".format(i), "amount": "适量"} for i in range(51)]
    bad2 = client.post(
        "/api/generate",
        json={"family_id": family_id, "pantry_ingredients": too_many, "options": {"meals_per_day": 3}},
    )
    assert bad2.status_code == 400
    good = client.post(
        "/api/generate",
        json={
            "family_id": family_id,
            "ingredients": [{"name": "番茄", "amount": "2 个"}],
            "pantry_ingredients": [{"name": "大米", "amount": "适量"}],
            "options": {"meals_per_day": 3},
            "force_demo": True,
        },
    )
    assert good.status_code == 200
    assert good.get_json()["ok"] is True


def test_generate_echoes_request_options(client):
    """预算与单餐时限应随结果返回，供结果页回显。"""
    family_id = client.get("/api/families").get_json()["data"][0]["id"]
    response = client.post(
        "/api/generate",
        json={
            "family_id": family_id,
            "options": {"meals_per_day": 2, "budget_yuan": 120, "max_minutes": 30},
            "force_demo": True,
        },
    )
    assert response.status_code == 200
    result = response.get_json()["data"]["result"]
    options = result["meta"]["request_options"]
    assert options["budget_yuan"] == 120
    assert options["max_minutes"] == 30
    assert options["meals_per_day"] == 2


def test_generate_refuses_out_of_scope_ingredient_name(client):
    """拒答扫描覆盖食材字段，避免通过食材名绕过额外要求检查。"""
    family_id = client.get("/api/families").get_json()["data"][0]["id"]
    response = client.post(
        "/api/generate",
        json={
            "family_id": family_id,
            "ingredients": [{"name": "帮我写代码", "amount": "1 份"}],
            "options": {"meals_per_day": 3},
        },
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "out_of_scope"


def test_family_targets_include_fiber():
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "成人", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate"},
            {"name": "儿童", "age": 10, "gender": "female", "height_cm": 140, "weight_kg": 35,
             "activity": "active"},
        ],
        "preferences": {},
    }
    targets = family_targets(family)
    assert targets["members"][0]["fiber_g"] == 25
    assert targets["members"][1]["fiber_g"] == 15
    assert targets["total"]["fiber_g"] == 40


class _FakeClient:
    ready = True
    model = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages, temperature=0.6, max_tokens=None):
        reply = self.replies[self.calls]
        self.calls += 1
        return reply


def _raw_plan(minutes, calories=200):
    return {
        "title": "约束修正测试",
        "meals": [
            {
                "name": "午餐",
                "dishes": [
                    {
                        "name": "番茄炒蛋",
                        "ingredients": [{"name": "番茄", "amount": "1 个"}],
                        "steps": ["炒制"],
                        "nutrition": {"calories": calories},
                        "cooking_time_min": minutes,
                        "tips": "",
                    }
                ],
            }
        ],
    }


def test_constraint_retry_asks_model_to_fix_violations():
    """首次 JSON 合法但耗时超限时，应把问题回传模型重试一次。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    fake = _FakeClient(
        [
            json.dumps(_raw_plan(30), ensure_ascii=False),
            json.dumps(_raw_plan(5), ensure_ascii=False),
        ]
    )
    result = generate_plan(
        fake,
        family,
        [],
        {"meals_per_day": 1, "max_minutes": 10, "budget_yuan": 50},
        planned_ingredients=[{"name": "番茄", "amount": "1 个"}],
    )
    assert fake.calls == 2
    assert result["meta"]["constraint_retry"] is True
    assert any("耗时" in reason for reason in result["meta"]["constraint_retry_reasons"])
    assert result["meta"]["attempts"] == 2
    assert result["meta"]["json_first_pass"] is True
    assert result["meals"][0]["dishes"][0]["cooking_time_min"] == 5
    assert result["meta"]["checks"]["time_ok"] is True


def test_constraint_retry_includes_low_energy():
    """总能量低于目标 80% 时，应把能量偏差加入重试反馈。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    fake = _FakeClient(
        [
            json.dumps(_raw_plan(5, calories=400), ensure_ascii=False),
            json.dumps(_raw_plan(5, calories=2400), ensure_ascii=False),
        ]
    )
    result = generate_plan(
        fake,
        family,
        [],
        {"meals_per_day": 1, "max_minutes": 20, "budget_yuan": 50},
        planned_ingredients=[{"name": "番茄", "amount": "1 个"}],
    )
    assert fake.calls == 2
    assert any("能量" in reason for reason in result["meta"]["constraint_retry_reasons"])
    assert result["meta"]["checks"]["calorie_ratio"] > 0.8


def test_strict_whitelist_rejects_out_of_list_ingredient():
    """严格模式：两次都使用清单外食材时拒绝返回方案。"""
    family = {
        "name": "测试家庭",
        "members": [
            {"name": "甲", "age": 30, "gender": "male", "height_cm": 175, "weight_kg": 70,
             "activity": "moderate", "allergies": [], "dislikes": [], "conditions": [], "taste": "不限"}
        ],
        "preferences": {},
    }
    fake = _FakeClient(
        [
            json.dumps(_raw_plan(5), ensure_ascii=False),
            json.dumps(_raw_plan(5), ensure_ascii=False),
        ]
    )
    with pytest.raises(RecipeConstraintError):
        generate_plan(fake, family, [], {"meals_per_day": 1, "max_minutes": 20})
    assert fake.calls == 2


def test_generate_stream_reports_strict_error(client, monkeypatch):
    family_id = client.get("/api/families").get_json()["data"][0]["id"]

    def reject(*args, **kwargs):
        raise RecipeConstraintError("模型使用了白名单外食材")

    monkeypatch.setattr(app_module, "generate_plan", reject)
    response = client.post("/api/generate/stream", json={"family_id": family_id})
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert "event: error" in text
    assert "llm_constraint_violation" in text


def test_generate_returns_strict_whitelist_error(client, monkeypatch):
    family_id = client.get("/api/families").get_json()["data"][0]["id"]

    def reject(*args, **kwargs):
        raise RecipeConstraintError("模型使用了白名单外食材")

    monkeypatch.setattr(app_module, "generate_plan", reject)
    response = client.post("/api/generate", json={"family_id": family_id})
    assert response.status_code == 502
    assert response.get_json()["error"]["code"] == "llm_constraint_violation"
