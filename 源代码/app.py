"""家庭智能食谱生成器 — Flask 应用入口。"""
import json
import logging
import os
import queue
import threading
import time
import uuid

from flask import Flask, Response, abort, g, jsonify, render_template, request

from config import Config
from backend.database import Database
from backend.llm_client import LLMClient, LLMError
from backend.nlp.extractor import extract_ingredients
from backend.nlp.scope import find_payload_refusal as scope_find_payload_refusal
from backend.nutrition import ACTIVITY_FACTORS
from backend.recipe_service import (
    RecipeConstraintError,
    RecipeValidationError,
    generate_plan,
)

ALLOWED_GENDERS = {"male", "female"}
ALLOWED_TASTES = {"清淡", "适中", "偏辣", "偏甜", "不限"}


def find_payload_refusal(payload):
    """扫描额外要求与食材文本；范围分类逻辑位于 backend/nlp/scope.py。"""
    return scope_find_payload_refusal(payload, method="full")


class ValidationError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class DemoFallbackError(Exception):
    """大模型失败后演示引擎也无法生成方案。"""


class GenerationCancelled(Exception):
    """客户端取消生成。"""


def _clean_text(value, limit, field, required=True):
    if value is None or not str(value).strip():
        if required:
            raise ValidationError("{}不能为空。".format(field))
        return ""
    text = str(value).strip()
    if len(text) > limit:
        raise ValidationError("{}长度不能超过 {} 个字符。".format(field, limit))
    return text


def _clean_string_list(value, field, limit=8, item_limit=20):
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise ValidationError("{}必须是字符串数组。".format(field))
    items = []
    for item in value[:limit]:
        text = str(item).strip()
        if text:
            items.append(text[:item_limit])
    return items


def validate_family_payload(payload):
    if not isinstance(payload, dict):
        raise ValidationError("请求体必须是 JSON 对象。")
    name = _clean_text(payload.get("name"), 40, "家庭名称")
    members = payload.get("members")
    if not isinstance(members, list) or not 1 <= len(members) <= 8:
        raise ValidationError("家庭成员数量必须在 1~8 人之间。")
    clean_members = []
    for index, member in enumerate(members, start=1):
        if not isinstance(member, dict):
            raise ValidationError("第 {} 位成员信息格式错误。".format(index))
        member_name = _clean_text(member.get("name"), 20, "第 {} 位成员姓名".format(index))
        gender = member.get("gender")
        if gender not in ALLOWED_GENDERS:
            raise ValidationError("第 {} 位成员性别必须为 male 或 female。".format(index))
        try:
            age = int(member.get("age"))
            height = float(member.get("height_cm"))
            weight = float(member.get("weight_kg"))
        except (TypeError, ValueError):
            raise ValidationError("第 {} 位成员的年龄、身高、体重必须是数字。".format(index))
        if not 0 <= age <= 120:
            raise ValidationError("第 {} 位成员年龄需在 0~120 之间。".format(index))
        if not 50 <= height <= 250:
            raise ValidationError("第 {} 位成员身高需在 50~250 cm 之间。".format(index))
        if not 5 <= weight <= 300:
            raise ValidationError("第 {} 位成员体重需在 5~300 kg 之间。".format(index))
        activity = member.get("activity", "moderate")
        if activity not in ACTIVITY_FACTORS:
            raise ValidationError("第 {} 位成员活动量参数无效。".format(index))
        taste = member.get("taste") or "不限"
        if taste not in ALLOWED_TASTES:
            taste = "不限"
        clean_members.append(
            {
                "name": member_name,
                "age": age,
                "gender": gender,
                "height_cm": round(height, 1),
                "weight_kg": round(weight, 1),
                "activity": activity,
                "allergies": _clean_string_list(member.get("allergies"), "第 {} 位成员过敏原".format(index)),
                "dislikes": _clean_string_list(member.get("dislikes"), "第 {} 位成员忌口食材".format(index)),
                "conditions": _clean_string_list(member.get("conditions"), "第 {} 位成员健康状况".format(index)),
                "taste": taste,
            }
        )

    preferences = payload.get("preferences") or {}
    if not isinstance(preferences, dict):
        raise ValidationError("家庭偏好必须是 JSON 对象。")
    taste = preferences.get("taste") or "不限"
    if taste not in ALLOWED_TASTES:
        taste = "不限"
    clean_preferences = {
        "allergies": _clean_string_list(preferences.get("allergies"), "过敏原"),
        "dislikes": _clean_string_list(preferences.get("dislikes"), "忌口食材"),
        "conditions": _clean_string_list(preferences.get("conditions"), "健康状况"),
        "taste": taste,
    }
    return {"name": name, "members": clean_members, "preferences": clean_preferences}


def validate_generate_payload(payload):
    if not isinstance(payload, dict):
        raise ValidationError("请求体必须是 JSON 对象。")
    try:
        family_id = int(payload.get("family_id"))
    except (TypeError, ValueError):
        raise ValidationError("请选择有效的家庭档案。")

    raw_ingredients = payload.get("ingredients") or []
    if not isinstance(raw_ingredients, list) or len(raw_ingredients) > 30:
        raise ValidationError("食材列表必须为数组，且不超过 30 项。")
    ingredients = []
    for item in raw_ingredients:
        if isinstance(item, str):
            name = _clean_text(item, 40, "食材名称", required=False)
            amount = ""
        elif isinstance(item, dict):
            name = _clean_text(item.get("name"), 40, "食材名称", required=False)
            amount = _clean_text(item.get("amount"), 30, "食材用量", required=False)
        else:
            continue
        if name:
            ingredients.append({"name": name, "amount": amount})

    raw_planned = payload.get("planned_ingredients") or []
    if not isinstance(raw_planned, list) or len(raw_planned) > 50:
        raise ValidationError("计划购买食材必须为数组，且不超过 50 项。")
    planned_ingredients = []
    for item in raw_planned:
        if isinstance(item, str):
            name = _clean_text(item, 40, "计划购买食材名称", required=False)
            amount = ""
        elif isinstance(item, dict):
            name = _clean_text(item.get("name"), 40, "计划购买食材名称", required=False)
            amount = _clean_text(item.get("amount"), 30, "食材用量", required=False)
        else:
            continue
        if name:
            planned_ingredients.append({"name": name, "amount": amount})

    raw_pantry = payload.get("pantry_ingredients") or []
    if not isinstance(raw_pantry, list) or len(raw_pantry) > 50:
        raise ValidationError("家中常备食材必须为数组，且不超过 50 项。")
    pantry_ingredients = []
    for item in raw_pantry:
        if isinstance(item, str):
            name = _clean_text(item, 40, "家中常备食材名称", required=False)
            amount = ""
        elif isinstance(item, dict):
            name = _clean_text(item.get("name"), 40, "家中常备食材名称", required=False)
            amount = _clean_text(item.get("amount"), 30, "家中常备食材用量", required=False)
        else:
            continue
        if name:
            pantry_ingredients.append({"name": name, "amount": amount})

    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise ValidationError("生成选项必须是 JSON 对象。")
    try:
        meals = int(options.get("meals_per_day", 3))
        budget = float(options.get("budget_yuan", 100))
        minutes = int(options.get("max_minutes", 40))
    except (TypeError, ValueError):
        raise ValidationError("餐数、预算、时长必须是数字。")
    if not 2 <= meals <= 5:
        raise ValidationError("每日餐数需在 2~5 之间。")
    if not 0 <= budget <= 10000:
        raise ValidationError("预算需在 0~10000 元之间。")
    if not 5 <= minutes <= 300:
        raise ValidationError("单餐耗时需在 5~300 分钟之间。")
    extra = _clean_text(options.get("extra"), 200, "额外要求", required=False)

    return {
        "family_id": family_id,
        "ingredients": ingredients,
        "planned_ingredients": planned_ingredients,
        "pantry_ingredients": pantry_ingredients,
        "options": {
            "meals_per_day": meals,
            "budget_yuan": int(budget),
            "max_minutes": minutes,
            "extra": extra,
        },
        "force_demo": bool(payload.get("force_demo")),
    }


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    app.logger.setLevel(logging.INFO)

    db = Database(app.config["DB_PATH"])
    db.init()
    client = LLMClient(
        api_key=app.config["LLM_API_KEY"],
        base_url=app.config["LLM_BASE_URL"],
        model=app.config["LLM_MODEL"],
        timeout=app.config["LLM_TIMEOUT"],
        max_tokens=app.config["LLM_MAX_TOKENS"],
    )
    app.extensions["db"] = db
    app.extensions["llm"] = client

    def ok(data, status=200):
        return jsonify({"ok": True, "data": data}), status

    def fail(message, status=400, code="bad_request"):
        error = {"code": code, "message": message}
        request_id = getattr(g, "request_id", "")
        if request_id:
            error["request_id"] = request_id
        return jsonify({"ok": False, "error": error}), status

    @app.before_request
    def attach_request_context():
        g.request_id = uuid.uuid4().hex[:12]
        g.started_at = time.perf_counter()

    @app.before_request
    def enforce_payload_limit():
        """在入口显式限制请求体，不依赖不同 Flask/Werkzeug 版本对 JSON 请求体的处理差异。"""
        limit = app.config.get("MAX_CONTENT_LENGTH") or 0
        if limit and request.content_length and request.content_length > limit:
            abort(413)

    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        request_id = getattr(g, "request_id", "")
        if request_id:
            response.headers["X-Request-ID"] = request_id
        if request.path.startswith("/api/"):
            elapsed_ms = int(
                (time.perf_counter() - getattr(g, "started_at", time.perf_counter())) * 1000
            )
            app.logger.info(
                "%s %s -> %s %dms request_id=%s",
                request.method,
                request.path,
                response.status_code,
                elapsed_ms,
                request_id,
            )
        return response

    @app.errorhandler(404)
    def not_found(_):
        return fail("请求的资源不存在。", 404, "not_found")

    @app.errorhandler(413)
    def too_large(_):
        return fail("请求体过大。", 413, "payload_too_large")

    @app.errorhandler(500)
    def internal_error(exc):
        app.logger.exception(
            "Unhandled server error request_id=%s: %s", getattr(g, "request_id", ""), exc
        )
        return fail("服务器内部错误，请稍后重试。", 500, "internal_error")

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.post("/api/ingredients/parse")
    def parse_ingredients():
        """从自由文本中抽取食材与用量，供前端“智能识别”使用。"""
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return fail("请求体必须是 JSON 对象。")
        text = payload.get("text")
        if text is None or not str(text).strip():
            return fail("请输入要识别的食材文本。")
        if len(str(text)) > 500:
            return fail("食材文本长度不能超过 500 个字符。")
        extracted = extract_ingredients(str(text), method="full")
        return ok(
            {
                "ingredients": extracted["ingredients"],
                "count": len(extracted["ingredients"]),
                "method": extracted["method"],
            }
        )

    @app.get("/api/health")
    def health():
        return ok(
            {
                "status": "ok",
                "demo_mode": not client.ready,
                "model": client.model,
            }
        )

    @app.get("/api/families")
    def list_families():
        return ok(db.list_families())

    @app.post("/api/families")
    def create_family():
        try:
            clean = validate_family_payload(request.get_json(silent=True))
        except ValidationError as exc:
            return fail(exc.message)
        family = db.create_family(clean["name"], clean["members"], clean["preferences"])
        return ok(family, 201)

    @app.get("/api/families/<int:family_id>")
    def get_family(family_id):
        family = db.get_family(family_id)
        if not family:
            return fail("家庭档案不存在。", 404, "family_not_found")
        return ok(family)

    @app.put("/api/families/<int:family_id>")
    def update_family(family_id):
        if not db.get_family(family_id):
            return fail("家庭档案不存在。", 404, "family_not_found")
        try:
            clean = validate_family_payload(request.get_json(silent=True))
        except ValidationError as exc:
            return fail(exc.message)
        family = db.update_family(
            family_id, clean["name"], clean["members"], clean["preferences"]
        )
        return ok(family)

    @app.delete("/api/families/<int:family_id>")
    def delete_family(family_id):
        if not db.delete_family(family_id):
            return fail("家庭档案不存在。", 404, "family_not_found")
        return ok({"deleted": True})

    def run_generation(
        payload, family, request_id="", on_token=None, on_status=None, cancel_check=None
    ):
        """同步路由与流式路由共用的生成、降级与入库逻辑。"""
        try:
            result = generate_plan(
                client,
                family,
                payload["ingredients"],
                payload["options"],
                planned_ingredients=payload["planned_ingredients"],
                pantry_ingredients=payload["pantry_ingredients"],
                force_demo=payload["force_demo"],
                on_token=on_token,
                on_status=on_status,
            )
        except LLMError as exc:
            app.logger.warning(
                "LLM call failed, falling back to demo request_id=%s: %s",
                request_id,
                exc.message,
            )
            if payload["force_demo"]:
                raise
            try:
                if on_status is not None:
                    on_status("大模型调用失败，切换内置演示引擎…")
                result = generate_plan(
                    client,
                    family,
                    payload["ingredients"],
                    payload["options"],
                    planned_ingredients=payload["planned_ingredients"],
                    pantry_ingredients=payload["pantry_ingredients"],
                    force_demo=True,
                    on_status=on_status,
                )
            except RecipeValidationError as demo_exc:
                app.logger.exception(
                    "Demo fallback failed request_id=%s: %s", request_id, demo_exc
                )
                raise DemoFallbackError() from demo_exc
            result["health_notes"].insert(
                0,
                "大模型调用失败（{}），已自动切换为内置演示食谱。请检查 .env 中的 LLM_API_KEY 是否有效。".format(exc.message),
            )
        if cancel_check is not None and cancel_check():
            raise GenerationCancelled()
        saved = db.save_history(
            family["id"],
            result["title"],
            {
                "family_id": family["id"],
                "ingredients": payload["ingredients"],
                "planned_ingredients": payload["planned_ingredients"],
                "pantry_ingredients": payload["pantry_ingredients"],
                "options": payload["options"],
            },
            result,
        )
        return result, saved

    @app.post("/api/generate")
    def generate():
        try:
            payload = validate_generate_payload(request.get_json(silent=True))
        except ValidationError as exc:
            return fail(exc.message)
        refusal = find_payload_refusal(payload)
        if refusal:
            category = refusal["category"]
            keyword = refusal["keyword"]
            return fail(
                "本系统只做家庭食谱生成，检测到「{}」属于「{}」，已拒绝该请求。".format(keyword, category),
                400,
                "out_of_scope",
            )
        family = db.get_family(payload["family_id"])
        if not family:
            return fail("家庭档案不存在。", 404, "family_not_found")
        request_id = getattr(g, "request_id", "")
        try:
            result, saved = run_generation(payload, family, request_id)
        except LLMError as exc:
            return fail(exc.message, exc.status, exc.code)
        except RecipeConstraintError as exc:
            app.logger.warning(
                "LLM violated strict whitelist request_id=%s: %s",
                request_id,
                exc,
            )
            return fail(str(exc), 502, "llm_constraint_violation")
        except RecipeValidationError as exc:
            app.logger.warning(
                "LLM returned invalid output request_id=%s: %s",
                request_id,
                exc,
            )
            return fail(str(exc), 502, "llm_invalid_output")
        except DemoFallbackError:
            return fail(
                "大模型调用失败，且演示引擎无法生成方案，请稍后重试。",
                500,
                "demo_fallback_failed",
            )
        return ok({"result": result, "history_id": saved["id"]})

    def sse_event(event, data):
        return "event: {}\ndata: {}\n\n".format(
            event, json.dumps(data, ensure_ascii=False)
        )

    @app.post("/api/generate/stream")
    def generate_stream():
        try:
            payload = validate_generate_payload(request.get_json(silent=True))
        except ValidationError as exc:
            return fail(exc.message)
        refusal = find_payload_refusal(payload)
        if refusal:
            category = refusal["category"]
            keyword = refusal["keyword"]
            return fail(
                "本系统只做家庭食谱生成，检测到「{}」属于「{}」，已拒绝该请求。".format(keyword, category),
                400,
                "out_of_scope",
            )
        family = db.get_family(payload["family_id"])
        if not family:
            return fail("家庭档案不存在。", 404, "family_not_found")
        request_id = getattr(g, "request_id", "")
        cancel_event = threading.Event()

        def event_stream():
            events = queue.Queue()

            def on_token(text):
                if cancel_event.is_set():
                    raise GenerationCancelled()
                events.put(("token", {"text": text}))

            def on_status(message):
                if cancel_event.is_set():
                    raise GenerationCancelled()
                events.put(
                    ("status", {"message": message, "reset": "修正" in message})
                )

            def worker():
                try:
                    result, saved = run_generation(
                        payload,
                        family,
                        request_id,
                        on_token=on_token,
                        on_status=on_status,
                        cancel_check=cancel_event.is_set,
                    )
                    if cancel_event.is_set():
                        return
                    events.put(
                        ("result", {"result": result, "history_id": saved["id"]})
                    )
                except GenerationCancelled:
                    pass
                except LLMError as exc:
                    events.put(("error", {"code": exc.code, "message": exc.message}))
                except RecipeConstraintError as exc:
                    events.put(
                        (
                            "error",
                            {"code": "llm_constraint_violation", "message": str(exc)},
                        )
                    )
                except RecipeValidationError as exc:
                    events.put(
                        ("error", {"code": "llm_invalid_output", "message": str(exc)})
                    )
                except DemoFallbackError:
                    events.put(
                        (
                            "error",
                            {
                                "code": "demo_fallback_failed",
                                "message": "大模型调用失败，且演示引擎无法生成方案，请稍后重试。",
                            },
                        )
                    )
                except Exception as exc:
                    app.logger.exception(
                        "Streaming generation failed request_id=%s: %s",
                        request_id,
                        exc,
                    )
                    events.put(
                        (
                            "error",
                            {"code": "internal_error", "message": "服务器内部错误，请稍后重试。"},
                        )
                    )
                finally:
                    events.put(("done", {}))

            threading.Thread(target=worker, daemon=True).start()
            started = time.perf_counter()
            try:
                while True:
                    try:
                        kind, data = events.get(timeout=10)
                    except queue.Empty:
                        yield sse_event(
                            "heartbeat",
                            {
                                "elapsed_ms": int((time.perf_counter() - started) * 1000),
                                "message": "模型仍在生成，请稍候…",
                            },
                        )
                        continue
                    if kind == "done":
                        break
                    yield sse_event(kind, data)
            finally:
                # 客户端断开/取消后，通知 worker 不再等待或保存历史。
                cancel_event.set()

        return Response(
            event_stream(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/history")
    def history():
        family_id = request.args.get("family_id")
        if family_id:
            try:
                family_id = int(family_id)
            except ValueError:
                return fail("family_id 必须是整数。")
        else:
            family_id = None
        return ok(db.list_history(family_id))

    @app.get("/api/history/<int:history_id>")
    def get_history(history_id):
        item = db.get_history(history_id)
        if not item:
            return fail("历史记录不存在。", 404, "history_not_found")
        return ok(item)

    @app.delete("/api/history/<int:history_id>")
    def delete_history(history_id):
        if not db.delete_history(history_id):
            return fail("历史记录不存在。", 404, "history_not_found")
        return ok({"deleted": True})

    @app.post("/api/history/<int:history_id>/favorite")
    def favorite(history_id):
        item = db.toggle_favorite(history_id)
        if not item:
            return fail("历史记录不存在。", 404, "history_not_found")
        return ok(item)

    return app


def main():
    """本地启动入口；导入 app 模块时不再创建数据库或初始化示例档案。"""
    app = create_app()
    app.run(
        host=os.getenv("APP_HOST", "127.0.0.1"),
        port=int(os.getenv("APP_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG") == "1",
    )


if __name__ == "__main__":
    main()
