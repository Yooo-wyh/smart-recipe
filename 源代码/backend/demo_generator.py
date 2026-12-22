"""离线演示食谱：未配置 API Key 时保证 Demo 仍可完整运行。"""
from .nutrition import family_targets


def _dish(name, ingredients, steps, nutrition, minutes, tips=""):
    return {
        "name": name,
        "ingredients": ingredients,
        "steps": steps,
        "nutrition": nutrition,
        "cooking_time_min": minutes,
        "tips": tips,
    }


def _scale(nutrition, people):
    return {key: round(value * people, 1) for key, value in nutrition.items()}


def _ingredient_names(ingredients):
    names = []
    for item in ingredients or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
        else:
            name = str(item or "").strip()
        if name:
            names.append(name)
    return names


def generate_demo_plan(family, ingredients, options, planned_ingredients=None):
    """构造一份营养均衡的三餐示例，营养数值按全家份量估算。"""
    members = family.get("members") or []
    people = max(len(members), 1)
    # 健康状况按成员汇总，并兼容旧版家庭级 preferences（与 nutrition.py 口径一致）
    conditions = []
    for member in members:
        for cond in member.get("conditions") or []:
            if cond not in conditions:
                conditions.append(cond)
    for cond in (family.get("preferences") or {}).get("conditions") or []:
        if cond and cond not in conditions:
            conditions.append(cond)
    provided = _ingredient_names(ingredients)
    planned = _ingredient_names(planned_ingredients)
    meals_per_day = int(options.get("meals_per_day") or 3)

    breakfast = {
        "name": "早餐",
        "dishes": [
            _dish(
                "燕麦牛奶粥",
                [
                    {"name": "即食燕麦", "amount": "60 g"},
                    {"name": "低脂牛奶", "amount": "500 ml"},
                    {"name": "香蕉", "amount": "2 根"},
                ],
                ["牛奶倒入锅中，小火加热至微微冒泡。", "加入燕麦片煮 3 分钟，期间不断搅拌。",
                 "香蕉切片铺在粥面上即可。"],
                _scale({"calories": 210, "protein_g": 9, "fat_g": 5, "carbs_g": 34, "fiber_g": 4, "sodium_mg": 60}, people),
                8,
                "牛奶加热不要沸腾过久，避免营养损失。",
            ),
            _dish(
                "水煮蛋",
                [{"name": "鸡蛋", "amount": "{} 个".format(people)}],
                ["鸡蛋冷水下锅。", "水开后煮 8 分钟，过凉水后剥壳。"],
                _scale({"calories": 78, "protein_g": 6.3, "fat_g": 5.3, "carbs_g": 0.6, "fiber_g": 0, "sodium_mg": 70}, people),
                10,
            ),
            _dish(
                "凉拌黄瓜",
                [{"name": "黄瓜", "amount": "2 根"}, {"name": "香醋", "amount": "10 ml"}],
                ["黄瓜洗净拍碎切段。", "加少量香醋与蒜末拌匀，不放辣椒。"],
                _scale({"calories": 35, "protein_g": 1.2, "fat_g": 0.4, "carbs_g": 7, "fiber_g": 1.6, "sodium_mg": 120}, people),
                6,
                "高血压家庭用香醋代替酱油提味。",
            ),
        ],
    }

    lunch_dishes = [
        _dish(
            "番茄炒蛋",
            [{"name": "番茄", "amount": "4 个"}, {"name": "鸡蛋", "amount": "4 个"}, {"name": "食用油", "amount": "15 ml"}],
            ["番茄切块，鸡蛋打散。", "热锅少油，倒入蛋液炒至凝固盛出。", "下番茄炒出汁，再回锅鸡蛋，少盐调味。"],
            _scale({"calories": 180, "protein_g": 9, "fat_g": 12, "carbs_g": 9, "fiber_g": 2, "sodium_mg": 220}, people),
            15,
            "番茄炒久一些可释放番茄红素。",
        ),
        _dish(
            "清蒸鲈鱼",
            [{"name": "鲈鱼", "amount": "1 条（约 600 g）"}, {"name": "姜", "amount": "3 片"}, {"name": "葱", "amount": "2 根"}],
            ["鲈鱼处理干净，鱼身划刀。", "铺姜片葱段，水开后大火蒸 8 分钟。", "出锅后淋少许热油，不放酱油。"],
            _scale({"calories": 150, "protein_g": 20, "fat_g": 5, "carbs_g": 1, "fiber_g": 0, "sodium_mg": 180}, people),
            20,
            "清蒸保留优质蛋白，适合控盐家庭。",
        ),
        _dish(
            "蒜蓉西兰花",
            [{"name": "西兰花", "amount": "500 g"}, {"name": "大蒜", "amount": "4 瓣"}],
            ["西兰花掰小朵，焯水 1 分钟。", "蒜末爆香后快速翻炒，少盐出锅。"],
            _scale({"calories": 90, "protein_g": 5, "fat_g": 4, "carbs_g": 10, "fiber_g": 4, "sodium_mg": 150}, people),
            12,
        ),
        _dish(
            "杂粮饭",
            [{"name": "大米", "amount": "300 g"}, {"name": "糙米", "amount": "100 g"}],
            ["糙米提前浸泡 30 分钟。", "与大米混合，加水后电饭煲煮熟。"],
            _scale({"calories": 230, "protein_g": 5, "fat_g": 1, "carbs_g": 48, "fiber_g": 3, "sodium_mg": 5}, people),
            35,
            "粗细搭配有助于平稳餐后血糖。",
        ),
    ]

    # 把用户冰箱里的食材和计划购买的食材优先放入一道“清库存”菜，体现个性化。
    stock = (provided + planned)[:3]
    if stock:
        lunch_dishes.insert(
            2,
            _dish(
                "冰箱优先·清炒时蔬",
                [{"name": name, "amount": "适量"} for name in stock],
                ["将{}洗净切好。".format("、".join(stock)), "热锅少油，依次下锅翻炒至断生。", "少盐调味，保留食材本味。"],
                _scale({"calories": 70, "protein_g": 2.5, "fat_g": 3.5, "carbs_g": 8, "fiber_g": 2, "sodium_mg": 100}, people),
                10,
                "优先消耗已有与计划购买的食材，减少浪费。",
            ),
        )

    lunch = {"name": "午餐", "dishes": lunch_dishes}

    dinner = {
        "name": "晚餐",
        "dishes": [
            _dish(
                "香菇鸡肉汤",
                [{"name": "鸡胸肉", "amount": "300 g"}, {"name": "香菇", "amount": "6 朵"}, {"name": "胡萝卜", "amount": "1 根"}],
                ["鸡胸肉切块焯水。", "与香菇、胡萝卜一同炖煮 25 分钟。", "起锅前少盐调味。"],
                _scale({"calories": 160, "protein_g": 18, "fat_g": 5, "carbs_g": 8, "fiber_g": 1.5, "sodium_mg": 200}, people),
                30,
            ),
            _dish(
                "清炒油麦菜",
                [{"name": "油麦菜", "amount": "400 g"}, {"name": "大蒜", "amount": "2 瓣"}],
                ["油麦菜洗净沥干。", "蒜末爆香，大火快炒 2 分钟。"],
                _scale({"calories": 60, "protein_g": 2, "fat_g": 3.5, "carbs_g": 6, "fiber_g": 2.5, "sodium_mg": 90}, people),
                8,
            ),
            _dish(
                "杂粮馒头",
                [{"name": "杂粮馒头", "amount": "{} 个".format(people)}],
                ["馒头切片，蒸锅加热 5 分钟即可。"],
                _scale({"calories": 150, "protein_g": 5, "fat_g": 1.5, "carbs_g": 30, "fiber_g": 2, "sodium_mg": 80}, people),
                6,
            ),
        ],
    }

    # 按用户设置的餐数组装，避免“设 2 餐却给 3 餐”的自相矛盾
    meals = [breakfast, lunch] if meals_per_day <= 2 else [breakfast, lunch, dinner]
    snack = {
        "name": "加餐",
        "dishes": [
            _dish(
                "酸奶水果杯",
                [{"name": "无糖酸奶", "amount": "400 g"}, {"name": "苹果", "amount": "2 个"}],
                ["苹果去核切丁。", "与无糖酸奶分层装杯，冷藏后食用。"],
                _scale({"calories": 120, "protein_g": 5, "fat_g": 4, "carbs_g": 16, "fiber_g": 2, "sodium_mg": 60}, people),
                5,
            )
        ],
    }
    if meals_per_day >= 4:
        meals.append(snack)
    if meals_per_day >= 5:
        meals.append(
            {
                "name": "晚间加餐",
                "dishes": [
                    _dish(
                        "坚果拼盘",
                        [{"name": "混合坚果", "amount": "60 g"}],
                        ["坚果分装入小碟，搭配温水食用。"],
                        _scale({"calories": 180, "protein_g": 5, "fat_g": 15, "carbs_g": 6, "fiber_g": 2, "sodium_mg": 40}, people),
                        2,
                        "坚果热量较高，每次一小把即可。",
                    )
                ],
            }
        )

    notes = ["当前未配置大模型 API Key，展示的是内置演示食谱；配置 .env 后将由 DeepSeek 实时生成。"]
    if "高血压" in conditions:
        notes.append("已按高血压饮食原则减少酱油与腌制品，全天钠目标 1800 mg。")
    if any(float(m.get("age") or 30) < 18 for m in members):
        notes.append("菜谱口味偏清淡，适合儿童共同进餐。")

    # 演示食谱按家庭能量目标等比缩放，使营养分析结果接近真实需求。
    target_calories = family_targets(family)["total"]["calories"]
    current_calories = sum(
        dish["nutrition"]["calories"] for meal in meals for dish in meal["dishes"]
    )
    if target_calories and current_calories:
        factor = min(max(target_calories * 0.95 / current_calories, 0.8), 1.8)
        if abs(factor - 1) > 0.05:
            for meal in meals:
                for dish in meal["dishes"]:
                    dish["nutrition"] = {
                        key: round(value * factor, 1)
                        for key, value in dish["nutrition"].items()
                    }

    shopping = [
        {"name": "即食燕麦", "amount": "60 g", "category": "主食"},
        {"name": "低脂牛奶", "amount": "500 ml", "category": "乳制品"},
        {"name": "鸡蛋", "amount": "8 个", "category": "蛋类"},
        {"name": "鲈鱼", "amount": "1 条", "category": "水产"},
        {"name": "西兰花", "amount": "500 g", "category": "蔬菜"},
        {"name": "杂粮馒头", "amount": "{} 个".format(people), "category": "主食"},
        {"name": "无糖酸奶", "amount": "400 g", "category": "乳制品"},
    ]
    provided_lower = [name.lower() for name in provided]
    missing = [item for item in shopping if not any(item["name"].lower() in name for name in provided_lower)]

    return {
        "title": "{} · 今日营养{}餐（演示）".format(family.get("name") or "我的家庭", meals_per_day),
        "summary": "以清淡少盐、粗细搭配为原则，照顾全家口味，并优先消耗冰箱现有食材。",
        "meals": meals,
        "shopping_list": missing,
        "health_notes": notes,
        "allergen_warnings": [],
        "meta": {"demo": True},
    }
