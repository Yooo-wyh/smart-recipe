"""小样本定量评测。

用法：
    python scripts/evaluate.py --n 20

需要提供有效 Key（不会写入任何文件）：
    PowerShell: $env:LLM_API_KEY="你的Key"; python scripts/evaluate.py --n 20

指标：
    1. JSON 首次合法率：第一次调用即通过 JSON 解析与字段校验
    2. 过敏原关键词命中率：系统关键词复核命中过敏原的样本占比
    3. 约束满足率：餐数、单餐耗时、清单外食材、忌口四项全部通过
    4. 营养偏差：每日能量 / 钠相对家庭目标的平均绝对偏差
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

FRIDGE_SETS = [
    [{"name": "番茄", "amount": "3 个"}, {"name": "鸡蛋", "amount": "6 个"}],
    [{"name": "土豆", "amount": "2 个"}, {"name": "胡萝卜", "amount": "1 根"}],
    [{"name": "鸡胸肉", "amount": "300 g"}, {"name": "黄瓜", "amount": "2 根"}],
    [{"name": "豆腐", "amount": "1 块"}, {"name": "菠菜", "amount": "300 g"}],
    [{"name": "牛肉", "amount": "300 g"}, {"name": "青椒", "amount": "3 个"}],
]

PLANNED_SETS = [
    [{"name": "鲈鱼", "amount": "1 条"}, {"name": "西兰花", "amount": "500 g"}, {"name": "大米", "amount": "300 g"}],
    [{"name": "虾仁", "amount": "300 g"}, {"name": "面条", "amount": "500 g"}],
    [{"name": "排骨", "amount": "500 g"}, {"name": "香菇", "amount": "200 g"}],
    [{"name": "鸡蛋", "amount": "10 个"}, {"name": "牛奶", "amount": "1 L"}],
    [],
]

PANTRY_SET = [
    {"name": "大米", "amount": "适量"},
    {"name": "面粉", "amount": "适量"},
    {"name": "面条", "amount": "适量"},
    {"name": "小米", "amount": "适量"},
    {"name": "燕麦片", "amount": "适量"},
    {"name": "鸡蛋", "amount": "适量"},
    {"name": "牛奶", "amount": "适量"},
    {"name": "苹果", "amount": "适量"},
    {"name": "香蕉", "amount": "适量"},
]

MEAL_CHOICES = [3, 2, 3, 4, 3]
MINUTE_CHOICES = [45, 30, 60, 40, 50]
BUDGET_CHOICES = [120, 100, 150, 80, 200]


def build_payloads(family_id, n):
    payloads = []
    for index in range(n):
        payloads.append(
            {
                "family_id": family_id,
                "ingredients": FRIDGE_SETS[index % len(FRIDGE_SETS)],
                "planned_ingredients": PLANNED_SETS[index % len(PLANNED_SETS)],
                "pantry_ingredients": PANTRY_SET,
                "options": {
                    "meals_per_day": MEAL_CHOICES[index % len(MEAL_CHOICES)],
                    "budget_yuan": BUDGET_CHOICES[index % len(BUDGET_CHOICES)],
                    "max_minutes": MINUTE_CHOICES[index % len(MINUTE_CHOICES)],
                    "extra": "清淡少油" if index % 2 else "家常口味",
                },
            }
        )
    return payloads


def summarize(results):
    total = len(results)
    demo = sum(1 for item in results if item["demo"])
    real = [item for item in results if not item["demo"]]
    valid = [item for item in real if item.get("checks")]
    strict_rejected = sum(1 for item in real if item.get("strict_reject"))
    checks = [item["checks"] for item in valid]

    real_count = len(real)
    valid_count = len(valid)
    if valid_count:
        json_rate = sum(1 for item in valid if item["json_first_pass"]) / valid_count
        allergen_rate = sum(1 for item in valid if item["checks"]["allergen_hits"] > 0) / valid_count
        satisfied = sum(
            1
            for item in checks
            if item["meals_ok"] and item["time_ok"] and item["out_of_list_ok"] and item["dislikes_ok"]
        ) / valid_count
        constraint_retries = sum(1 for item in real if item.get("constraint_retry"))
    else:
        json_rate = allergen_rate = satisfied = 0.0
        constraint_retries = 0

    calorie_dev = [abs(item["calorie_ratio"] - 1) for item in checks if item.get("calorie_ratio")]
    sodium_dev = [abs(item["sodium_ratio"] - 1) for item in checks if item.get("sodium_ratio")]
    sodium_ratios = [item["sodium_ratio"] for item in checks if item.get("sodium_ratio") is not None]
    sodium_excess_dev = [max(0.0, ratio - 1.0) for ratio in sodium_ratios]
    usda_items = [
        item.get("usda") or {}
        for item in valid
        if (item.get("usda") or {}).get("available")
    ]
    usda_partial = sum(1 for item in usda_items if item.get("partial"))
    usda_approximate = sum(1 for item in usda_items if item.get("approximate"))
    usda_unmapped = sum(len(item.get("unmapped") or []) for item in usda_items)
    usda_dev_pairs = [
        (item["model_calories"], item["calories"])
        for item in usda_items
        if item.get("calories") and item.get("model_calories")
    ]
    usda_non_partial_dev = [
        abs(item["model_calories"] - item["calories"])
        / max(item["model_calories"], item["calories"], 1)
        for item in usda_items
        if not item.get("partial")
        and item.get("calories")
        and item.get("model_calories")
    ]
    usda_all_dev = [
        abs(model - usda) / max(model, usda, 1) for model, usda in usda_dev_pairs
    ]

    def pass_rate(key):
        return round(sum(1 for item in checks if item.get(key)) / valid_count * 100, 1) if valid_count else 0.0

    demo_items = [item for item in results if item["demo"] and item.get("checks")]
    demo_checks = [item["checks"] for item in demo_items]

    def demo_rate(key):
        return (
            round(sum(1 for item in demo_checks if item.get(key)) / len(demo_checks) * 100, 1)
            if demo_checks
            else None
        )

    demo_calorie_dev = [
        abs(item["calorie_ratio"] - 1) for item in demo_checks if item.get("calorie_ratio")
    ]
    demo_sodium_dev = [
        abs(item["sodium_ratio"] - 1) for item in demo_checks if item.get("sodium_ratio")
    ]
    demo_satisfied = (
        round(
            sum(
                1
                for item in demo_checks
                if item["meals_ok"] and item["time_ok"] and item["out_of_list_ok"] and item["dislikes_ok"]
            )
            / len(demo_checks)
            * 100,
            1,
        )
        if demo_checks
        else None
    )

    return {
        "样本总数": total,
        "真实调用": real_count,
        "降级演示": demo,
        "严格不合格": strict_rejected,
        "严格合格率": round((real_count - strict_rejected) / real_count * 100, 1) if real_count else None,
        "JSON首次合法率": round(json_rate * 100, 1),
        "约束修正重试": constraint_retries,
        "过敏原关键词命中率": round(allergen_rate * 100, 1),
        "约束满足率": round(satisfied * 100, 1),
        "餐数达标率": pass_rate("meals_ok"),
        "耗时达标率": pass_rate("time_ok"),
        "清单外合规率": pass_rate("out_of_list_ok"),
        "忌口合规率": pass_rate("dislikes_ok"),
        "平均能量偏差": round(statistics.mean(calorie_dev) * 100, 1) if calorie_dev else None,
        "平均钠偏差": round(statistics.mean(sodium_dev) * 100, 1) if sodium_dev else None,
        "钠不超目标率": round(
            sum(1 for ratio in sodium_ratios if ratio <= 1.0) / len(sodium_ratios) * 100, 1
        )
        if sodium_ratios
        else None,
        "平均钠超标偏差": round(statistics.mean(sodium_excess_dev) * 100, 1)
        if sodium_excess_dev
        else None,
        "能量样本数": len(calorie_dev),
        "演示样本数": len(demo_items),
        "演示约束满足率": demo_satisfied,
        "演示餐数达标率": demo_rate("meals_ok"),
        "演示耗时达标率": demo_rate("time_ok"),
        "演示清单外合规率": demo_rate("out_of_list_ok"),
        "演示忌口合规率": demo_rate("dislikes_ok"),
        "演示平均能量偏差": round(statistics.mean(demo_calorie_dev) * 100, 1)
        if demo_calorie_dev
        else None,
        "演示平均钠偏差": round(statistics.mean(demo_sodium_dev) * 100, 1)
        if demo_sodium_dev
        else None,
        "USDA可用样本": len(usda_items),
        "USDA部分估算样本": usda_partial,
        "USDA近似用量样本": usda_approximate,
        "USDA未匹配食材数": usda_unmapped,
        "模型vsUSDA能量偏差(全部)": round(statistics.mean(usda_all_dev) * 100, 1)
        if usda_all_dev
        else None,
        "模型vsUSDA能量偏差(非部分)": round(statistics.mean(usda_non_partial_dev) * 100, 1)
        if usda_non_partial_dev
        else None,
        "USDA非部分样本": len(usda_non_partial_dev),
        "USDA能量样本数": len(usda_all_dev),
    }


def main():
    parser = argparse.ArgumentParser(description="家庭智能食谱生成器小样本定量评测")
    parser.add_argument("--n", type=int, default=20, help="样本数量，默认 20")
    parser.add_argument("--family-id", type=int, default=None, help="使用指定家庭，默认取第一个")
    parser.add_argument(
        "--out", type=str, default="", help="可选：把汇总结果写入 JSON 文件"
    )
    parser.add_argument(
        "--demo", action="store_true", help="强制使用内置演示引擎评测（无需 Key）"
    )
    parser.add_argument(
        "--detail", type=str, default="", help="可选：把逐条样本明细（错例清单）写入 JSON 文件"
    )
    args = parser.parse_args()

    # 使用独立变量，避免被 config.py 的 load_dotenv(override=True) 覆盖
    api_key = (os.getenv("EVAL_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()
    if not args.demo and not api_key.startswith(("sk-", "pk-")):
        raise SystemExit("请通过 EVAL_API_KEY 提供有效的硅基流动 Key（以 sk- 或 pk- 开头）；或用 --demo 跑演示引擎。")

    temp_dir = tempfile.mkdtemp(prefix="recipe-eval-")
    app = create_app(
        {
            "DB_PATH": os.path.join(temp_dir, "eval.db"),
            "LLM_API_KEY": api_key,
            "LLM_BASE_URL": os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1"),
            "LLM_MODEL": os.getenv("LLM_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash"),
        }
    )
    app.config.update(TESTING=False)

    client = app.test_client()
    families = client.get("/api/families").get_json()["data"]
    family_id = args.family_id or families[0]["id"]

    results = []
    details = []
    for index, payload in enumerate(build_payloads(family_id, args.n), start=1):
        if args.demo:
            payload["force_demo"] = True
        request_started = time.time()
        response = client.post("/api/generate", json=payload)
        request_elapsed_ms = int((time.time() - request_started) * 1000)
        data = response.get_json()
        if not data or not data.get("ok"):
            error = (data or {}).get("error") or {}
            if error.get("code") == "llm_constraint_violation":
                results.append(
                    {
                        "demo": False,
                        "json_first_pass": None,
                        "constraint_retry": True,
                        "checks": None,
                        "strict_reject": True,
                    }
                )
                details.append(
                    {
                        "index": index,
                        "status": "strict_reject",
                        "demo": False,
                        "strict_reject": True,
                        "requested_meals": payload["options"]["meals_per_day"],
                        "max_minutes": payload["options"]["max_minutes"],
                        "elapsed_ms": request_elapsed_ms,
                        "error": error,
                    }
                )
                print("[{}/{}] 严格不合格：{}".format(index, args.n, error.get("message")))
            else:
                details.append(
                    {
                        "index": index,
                        "status": "request_failed",
                        "demo": False,
                        "strict_reject": False,
                        "elapsed_ms": request_elapsed_ms,
                        "error": error,
                    }
                )
                print("[{}/{}] 请求失败：{}".format(index, args.n, error or "未知错误"))
            if not args.demo:
                time.sleep(3)
            continue
        result = data["data"]["result"]
        meta = result["meta"]
        checks = meta.get("checks") or {}
        usda_summary = result.get("usda_nutrition_summary") or {}
        usda_daily = result.get("usda_daily_nutrition") or {}
        model_daily = result.get("daily_nutrition") or {}
        usda_info = {
            "available": bool(usda_summary.get("available")),
            "partial": bool(usda_summary.get("partial")),
            "approximate": bool(usda_summary.get("approximate")),
            "unmapped": usda_summary.get("unmapped") or [],
            "calories": usda_daily.get("calories"),
            "model_calories": model_daily.get("calories"),
        }
        requested_minutes = payload["options"]["max_minutes"]
        meal_times = [
            {
                "meal": meal["name"],
                "dishes": len(meal["dishes"]),
                "minutes": sum(d["cooking_time_min"] for d in meal["dishes"]),
                "over": sum(d["cooking_time_min"] for d in meal["dishes"]) > requested_minutes,
            }
            for meal in result["meals"]
        ]
        details.append(
            {
                "index": index,
                "status": "demo" if meta.get("demo") else "ok",
                "demo": bool(meta.get("demo")),
                "json_first_pass": bool(meta.get("json_first_pass")),
                "constraint_retry": bool(meta.get("constraint_retry")),
                "constraint_retry_reasons": meta.get("constraint_retry_reasons") or [],
                "model": meta.get("model"),
                "prompt_version": meta.get("prompt_version"),
                "request_elapsed_ms": request_elapsed_ms,
                "meta_elapsed_ms": meta.get("elapsed_ms"),
                "llm_calls": meta.get("llm_calls") or [],
                "checks": checks,
                "out_of_list": result.get("out_of_list_ingredients") or [],
                "requested_meals": meta.get("requested_meals"),
                "actual_meals": len(result["meals"]),
                "max_minutes": requested_minutes,
                "meals": meal_times,
                "allergen_warnings": result.get("allergen_warnings") or [],
                "usda": usda_info,
            }
        )
        results.append(
            {
                "demo": bool(meta.get("demo")),
                "json_first_pass": bool(meta.get("json_first_pass")),
                "constraint_retry": bool(meta.get("constraint_retry")),
                "checks": checks,
                "usda": usda_info,
            }
        )
        status = "演示" if meta.get("demo") else ("首次合法" if meta.get("json_first_pass") else "重试后合法")
        print(
            "[{}/{}] {} | 餐数 {} | 过敏提示 {} | 能量比 {} | 钠比 {}".format(
                index,
                args.n,
                status,
                len(result["meals"]),
                len(result["allergen_warnings"]),
                checks.get("calorie_ratio"),
                checks.get("sodium_ratio"),
            )
        )
        if not args.demo:
            time.sleep(3)

    summary = summarize(results)
    print("\n========== 评测汇总 ==========")
    for key, value in summary.items():
        print("{}: {}".format(key, value))

    if args.out:
        Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入 {}".format(args.out))

    if args.detail:
        Path(args.detail).write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已写入明细 {}".format(args.detail))


if __name__ == "__main__":
    main()
