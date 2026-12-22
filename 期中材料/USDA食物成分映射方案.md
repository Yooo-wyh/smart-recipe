# USDA FoodData Central 中文食材映射方案

## 1. 为什么用“人工映射表”而不是直接翻译

USDA FoodData Central 是英文食物数据库，中文食材名不能直接检索。直接用机器翻译 + 搜索会出现三类错误：

1. **加工形态错误**：`番茄` 可能匹配到 `Tomatoes, canned`，`鸡蛋` 可能匹配到 `Egg, frozen, pasteurized`；
2. **部位/物种错误**：`鲈鱼` 可能匹配到海鲈，`牛肉` 可能匹配到某个特定部位；
3. **中国食物缺失**：馒头、腐竹、豆瓣酱、杂粮饭等没有直接对应条目。

因此采用“**人工维护映射表 + 自动候选打分 + 人工复核**”，而不是完全自动翻译。

## 2. 映射流程

```text
中文名/别名
  ↓ 归一化（去修饰词、别名表）
映射 CSV（zh_name, aliases, en_query, fdc_id, approx）
  ↓ 有 fdc_id？直接取；否则用 en_query 搜索
FDC 候选（Foundation / SR Legacy）
  ↓ token 重合度打分 + 加工形态惩罚
选择最高分候选
  ↓
人工复核 match_description
  ↓
每 100 g 营养值写入 food_composition_usda.json
```

### 2.1 归一化

- 去掉“新鲜、去皮、切片、适量、少许”等修饰；
- 用别名表把同义词合并：番茄/西红柿、土豆/马铃薯、鸡蛋/蛋、生抽/酱油；
- 不做“自动猜同义词”；没有把握的食材标记为未映射，回退到模型估算或人工补充。

### 2.2 候选打分

脚本对英文查询和候选描述做 token 重合度打分，并对 `canned / frozen / cooked / fried / dried` 等加工词扣分。示例：

```text
查询：tomatoes, red, ripe, raw, year round average
候选 A：Tomatoes, red, ripe, raw, year round average  → 1.0
候选 B：Tomatoes, canned, red, ripe, diced           → 低分
```

分数低于 0.6 标记为 `low_confidence`，必须人工处理。

## 3. 映射表格式

文件：[data/food_mapping_zh_en.csv](../data/food_mapping_zh_en.csv)

| 字段 | 说明 |
| --- | --- |
| `zh_name` | 中文标准名 |
| `aliases` | 别名，用 `|` 分隔 |
| `en_query` | USDA 英文检索词；尽量写完整描述 |
| `fdc_id` | 已人工确认的 FDC ID；填写后脚本不再搜索 |
| `data_type` | 可选：`Foundation` / `SR Legacy`；默认不强制 |
| `approx` | `true` 表示用相近食物替代，不是精确值 |
| `notes` | 人工备注，说明替代关系/限制 |

## 4. 营养字段与单位

脚本只取每 100 g 可食部的六项：

| 字段 | USDA nutrient number | 单位 |
| --- | --- | --- |
| `calories` | 208（或 1008，必须是 KCAL） | kcal |
| `protein_g` | 203（或 1003） | g |
| `fat_g` | 204（或 1004） | g |
| `carbs_g` | 205（或 1005） | g |
| `fiber_g` | 291（或 1079） | g |
| `sodium_mg` | 307（或 1093） | mg |

缺失值记为 `null`，**不要自动补 0**；否则会把“没有数据”误当成“含量为零”。

## 5. 中文用量到克数的换算

USDA 是每 100 g 数据，而用户常输入“2 个番茄”“1 根胡萝卜”“适量盐”。需要一张近似换算表：

| 单位 | 近似克数 | 说明 |
| --- | --- | --- |
| 1 个鸡蛋 | 50 g | 去壳约 50 g |
| 1 个番茄 | 150 g | 中等大小 |
| 1 根胡萝卜 | 100 g | 中等大小 |
| 1 根黄瓜 | 200 g | 中等大小 |
| 1 个土豆 | 150 g | 中等大小 |
| 1 瓣大蒜 | 5 g | 可食部 |
| 1 片姜 | 5 g | 可食部 |
| 1 汤匙食用油 | 15 ml ≈ 14 g | 按油密度近似 |
| 1 茶匙盐 | 5 g | 近似 |
| 1 碗米饭 | 150 g | 熟重，需换成生米时另行折算 |

所有换算都带 `approx=true`，结果页需提示“用量按常见大小估算”。`适量` 无法换算，标记为部分估算。

## 6. 生成营养表

### 6.1 申请 USDA API Key

1. 打开 <https://fdc.nal.usda.gov/api-key-signup.html>；
2. 填写邮箱，获取免费 API Key；
3. 设置为环境变量：

```powershell
$env:USDA_API_KEY="你的Key"
```

`DEMO_KEY` 可用于试跑，但频率限制很严，不适合一次拉取 40~50 种食材。

### 6.2 试跑与全量构建

```powershell
# 先试 2 条，检查候选选择是否符合预期
python scripts/build_usda_food_table.py --limit 2 --out data/food_composition_usda_sample.json

# 全量构建
python scripts/build_usda_food_table.py
```

输出：[data/food_composition_usda.json](../data/food_composition_usda.json)

每条记录包含：

- `zh_name`、`aliases`、`en_query`
- `fdc_id`、`match_description`、`data_type`
- `match_status`：`auto` / `manual` / `low_confidence` / `unmapped`
- `match_score`
- `per_100g` 六项营养值
- `candidates` 候选列表，便于人工复核
- `approx`、`notes`

## 7. 接入后端

建议新增 `backend/food_data.py`：

```text
load_food_table()                 读取 JSON，建立 zh_name/aliases → 条目索引
normalize_name(raw)               去修饰词、别名归一
estimate_dish_nutrition(dish)     按配料克数 × 每 100 g 营养累加
```

规则：

- 任一配料未匹配 → 该菜品营养标记 `partial=true`，并列出未匹配食材；
- `适量` 或无克数 → 标记 `approximate=true`，不假装精确；
- 菜品营养与模型估算并列展示，注明“USDA 重算值”和“模型估算值”；
- 过敏原判断仍走独立关键词/词典，不依赖营养表。

## 8. 测试与验收

- 映射表：至少 30 条常见食材，别名可命中；
- 候选打分：`raw` 必须优先于 `canned/frozen`；
- 营养提取：kcal 不能被 kJ 覆盖，缺失值为 `null`；
- 单位换算：个/根/瓣/勺的近似克数有测试；
- 未匹配食材：结果标记 `partial`，不返回看似完整的营养数字；
- 全量数据：人工复核 `low_confidence` 和 `approx` 条目。

## 9. 局限与声明

- USDA 没有中国馒头、腐竹、豆瓣酱、杂粮饭等条目，只能用相近食物替代并标注 `approx`；
- 同一食材的品种、部位、烹饪方式差异很大，USDA 值不能当作中国家庭实际摄入的精确值；
- 本表用于课程项目的营养估算，不替代医生或营养师建议；
- USDA FoodData Central 是美国政府作品，通常属于公有领域；引用时仍建议标注来源与获取日期。

## 10. 本次构建结果

当前 [data/food_composition_usda.json](../data/food_composition_usda.json) 共 57 条：

- 44 条自动高置信匹配；
- 13 条人工指定 FDC ID；
- 0 条低置信、0 条未匹配；
- 23 条标记 `approx=true`（如馒头、苹果、木耳、食用油、生抽、排骨、料酒等）。

已人工修正的典型项：

| 中文 | 修正后 |
| --- | --- |
| 鸡胸肉 | Chicken breast, skinless, boneless, meat only, raw |
| 燕麦片 | Oats, whole grain, rolled, old fashioned |
| 苹果 | Apples, fuji, with skin, raw |
| 馒头 | Bread, white, commercially prepared |
| 杂粮馒头 | Bread, whole-wheat, commercially prepared |
| 黄瓜 | Cucumber, with peel, raw |
| 木耳 | Fungi, Cloud ears, dried（水发时按干重系数折算） |
| 混合坚果 | Nuts, mixed nuts, dry roasted, without salt |
| 排骨 | Pork, fresh, spareribs, separable lean and fat, raw |
| 菜籽油 | Oil, canola |
| 香油 | Oil, sesame, salad or cooking |
| 料酒 | Alcoholic beverage, rice (sake)（近似） |

已知限制：虾仁缺少膳食纤维数据，含虾仁的菜品会标记 `partial`；木耳为干重数据；中国特有食物仍以近似条目替代。

单条真实联调中，模型估算 2556 kcal、USDA 重算 2680.7 kcal（偏差约 4.9%），蛋白质 95.8 vs 103.1 g，钠 978 vs 1001.6 mg；USDA 结果 `partial=false`、未匹配 0 项。单条样本只用于验证链路，不代表整体误差。

5 条/20 条严格 + USDA 评测中先后出现未匹配食材（排骨、葱花、低钠生抽、白胡椒粉、菜籽油、香油、料酒），已补映射并把表扩到 57 条；该轮评测里的 USDA 部分估算样本因此偏低，补映射后需重新评测。

## 11. 相关文件

- [data/food_mapping_zh_en.csv](../data/food_mapping_zh_en.csv)
- [data/food_composition_usda.json](../data/food_composition_usda.json)
- [scripts/build_usda_food_table.py](../scripts/build_usda_food_table.py)
- [backend/food_data.py](../backend/food_data.py)
- [tests/test_food_data.py](../tests/test_food_data.py)
