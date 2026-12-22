"""营养计算：Mifflin-St Jeor 基础代谢、TDEE 与家庭目标汇总。"""

ACTIVITY_FACTORS = {
    "sedentary": ("久坐少动", 1.2),
    "light": ("轻度活动", 1.375),
    "moderate": ("中度活动", 1.55),
    "active": ("高强度活动", 1.725),
    "very_active": ("极高强度", 1.9),
}


def calculate_bmr(member):
    """Mifflin-St Jeor 公式，返回基础代谢 kcal/天。"""
    weight = float(member.get("weight_kg") or 60)
    height = float(member.get("height_cm") or 165)
    age = float(member.get("age") or 30)
    base = 10 * weight + 6.25 * height - 5 * age
    if member.get("gender") == "female":
        base -= 161
    else:
        base += 5
    return round(max(base, 800), 1)


def calculate_tdee(member):
    """每日总能量消耗。"""
    factor = ACTIVITY_FACTORS.get(member.get("activity"), ACTIVITY_FACTORS["moderate"])[1]
    age = float(member.get("age") or 30)
    tdee = calculate_bmr(member) * factor
    # 儿童与青少年处于生长发育期，能量需求上浮 5%~10%
    if age < 18:
        tdee *= 1.08
    return round(tdee, 1)


def member_target(member, conditions=None):
    """单人每日营养目标：能量、蛋白质、碳水、脂肪与钠。"""
    tdee = calculate_tdee(member)
    conditions = conditions or []
    age = float(member.get("age") or 30)
    protein_per_kg = 1.2 if "高血压" in conditions or "糖尿病" in conditions else 1.0
    protein_g = round(float(member.get("weight_kg") or 60) * protein_per_kg, 1)
    carbs_g = round(tdee * 0.50 / 4, 1)
    fat_g = round(tdee * 0.30 / 9, 1)
    sodium_mg = 1800 if "高血压" in conditions else 2400
    # 膳食纤维：成人 25 g，儿童与青少年按 15 g 粗略估算（《中国居民膳食指南》口径）。
    fiber_g = 15 if age < 18 else 25
    if "糖尿病" in conditions:
        carbs_g = round(tdee * 0.45 / 4, 1)
        fat_g = round(tdee * 0.32 / 9, 1)
    return {
        "name": member.get("name", "成员"),
        "bmr": calculate_bmr(member),
        "tdee": tdee,
        "calories": round(tdee, 0),
        "protein_g": protein_g,
        "carbs_g": carbs_g,
        "fat_g": fat_g,
        "fiber_g": fiber_g,
        "sodium_mg": sodium_mg,
    }


def family_targets(family):
    """家庭营养目标：每人目标、家庭合计与饮食提示。"""
    members = family.get("members") or []
    # 兼容旧版接口：家庭级 preferences.conditions 会并入每位成员，避免被静默丢弃。
    family_conditions = (family.get("preferences") or {}).get("conditions") or []
    family_conditions = [str(cond) for cond in family_conditions if cond]

    def conditions_of(member):
        merged = list(member.get("conditions") or [])
        for cond in family_conditions:
            if cond not in merged:
                merged.append(cond)
        return merged

    # 每个成员单独的健康状况决定其营养目标（钠、碳水等）
    per_person = [member_target(m, conditions_of(m)) for m in members]
    # 全家庭层面的饮食提示：汇总所有成员的状况
    all_conditions = []
    for member in members:
        for cond in conditions_of(member):
            if cond not in all_conditions:
                all_conditions.append(cond)
    total = {
        "calories": round(sum(m["calories"] for m in per_person), 0),
        "protein_g": round(sum(m["protein_g"] for m in per_person), 1),
        "carbs_g": round(sum(m["carbs_g"] for m in per_person), 1),
        "fat_g": round(sum(m["fat_g"] for m in per_person), 1),
        "fiber_g": round(sum(m["fiber_g"] for m in per_person), 1),
        "sodium_mg": round(sum(m["sodium_mg"] for m in per_person), 1),
    }
    notes = []
    if "高血压" in all_conditions:
        notes.append("家庭中有高血压成员，全天钠摄入建议控制在 1800 mg 以内，少用酱油、腌制品。")
    if "糖尿病" in all_conditions:
        notes.append("家庭中有糖尿病成员，建议选择低升糖指数主食，控制精制糖与甜饮料。")
    if any(float(m.get("age") or 30) < 18 for m in members):
        notes.append("有儿童成员，需保证优质蛋白与钙、铁摄入，避免过辣、过咸与含酒精调味。")
    if not per_person:
        notes.append("尚未录入家庭成员，营养目标暂不可计算。")
    return {"members": per_person, "total": total, "notes": notes}


NUTRIENT_KEYS = ["calories", "protein_g", "fat_g", "carbs_g", "fiber_g", "sodium_mg"]


def allocate_member_portions(result):
    """按成员能量目标比例分配菜品份量，并汇总每人的每日估算摄入。

    这是“分餐建议”的近似分配，不是精确到克的配餐；结果页会标明估算。
    """
    targets = result.get("targets") or {}
    members = targets.get("members") or []
    if not members:
        return result

    weights = []
    for member in members:
        try:
            weights.append(max(float(member.get("calories") or 0), 0.0))
        except (TypeError, ValueError):
            weights.append(0.0)
    total_weight = sum(weights)
    if total_weight <= 0:
        weights = [1.0 for _ in members]
        total_weight = float(len(members))
    shares = [weight / total_weight for weight in weights]

    member_daily = [
        {
            "name": member.get("name") or "成员{}".format(index + 1),
            "share": round(shares[index], 3),
            "target_calories": member.get("calories"),
            **{key: 0.0 for key in NUTRIENT_KEYS},
        }
        for index, member in enumerate(members)
    ]

    for meal in result.get("meals") or []:
        for dish in meal.get("dishes") or []:
            nutrition = dish.get("nutrition") or {}
            portions = []
            for index, member in enumerate(members):
                share = shares[index]
                portion = {
                    "name": member.get("name") or "成员{}".format(index + 1),
                    "share": round(share, 3),
                }
                for key in NUTRIENT_KEYS:
                    value = nutrition.get(key)
                    if value is None:
                        portion[key] = None
                        continue
                    portion[key] = round(float(value) * share, 1)
                    member_daily[index][key] += portion[key]
                portions.append(portion)
            dish["member_portions"] = portions

    for index, member in enumerate(members):
        target = float(member.get("calories") or 0)
        row = member_daily[index]
        for key in NUTRIENT_KEYS:
            row[key] = round(row[key], 1)
        row["calorie_ratio"] = (
            round(row["calories"] / target, 3) if target > 0 else None
        )

    result["member_daily"] = member_daily
    result["member_allocation"] = {
        "source": "模型估算",
        "total_calories": round(total_weight, 1),
        "note": "按成员能量目标比例分配菜品份量；USDA 重算值见营养表。",
    }
    return result


def normalize_nutrition(raw):
    """把模型返回的营养字段统一成数值，缺失记 0。"""
    keys = ["calories", "protein_g", "fat_g", "carbs_g", "fiber_g", "sodium_mg"]
    result = {}
    for key in keys:
        try:
            result[key] = round(float((raw or {}).get(key) or 0), 1)
        except (TypeError, ValueError):
            result[key] = 0
    return result
