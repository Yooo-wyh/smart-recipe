# 离线评测集说明

本目录包含 5 个 JSONL 评测集，用于 `scripts/eval_nlp.py` 的离线、确定性评测，不访问网络、不调用大模型接口。

| 文件 | 任务 | 样例数（dev/test） | 字段 |
| --- | --- | --- | --- |
| `ingredient_extraction.jsonl` | 食材文本抽取 | 12 / 30 | `id, split, text, expected[{name, amount}]` |
| `food_matching.jsonl` | 食材名 → USDA 规范名检索 | 20 / 56 | `id, split, query, expected`（阴性为 `null`） |
| `allergen_detection.jsonl` | 菜名+配料过敏原检测 | 10 / 37 | `id, split, allergies, dish_name, ingredients, expected` |
| `scope_classification.jsonl` | 任务范围分类 | 10 / 30 | `id, split, text, expected`（在范围内为 `null`） |
| `constraint_validation.jsonl` | 生成结果约束复核 | 5 / 11 | `id, split, allergies, dislikes, ingredients, planned_ingredients, options, raw_plan, expected` |

## 标注口径

- **食材抽取**：期望值为 `(规范食材名, 规范化用量)`。用量统一为“数字 + 空格 + 单位”，重量/体积折算为 `g/kg/ml/l`（1 斤 = 500 g、1 两 = 50 g），`半` 记为 `0.5`，`适量/少许` 无法换算时记为 `""`。
- **食材检索**：期望值为 USDA 营养表 `zh_name`；营养表未收录的食材（如火龙果、芒果）与含食材名的复合词（如鸡蛋果、西红柿炒蛋）标为 `null`，用于衡量阴性误接受。
- **过敏原检测**：期望值为规范过敏原名集合；同义过敏原（如“乳制品”→牛奶）按规范名比对；固定搭配“鱼香茄子”“鸡蛋果”“牛油果”等视为不命中。
- **范围分类**：期望值为四类拒答类别之一；在烹饪范围内的请求为 `null`。
- **约束校验**：`expected` 给出 6 个字段真值：`meals_ok, time_ok, out_of_list_ok, dislikes_ok, allergen_hits, calorie_band`；评测时将 `allergen_hits>0` 转为二值 `allergen_hit`，能量档按 `calorie_ratio` 与 0.8/1.2 比较分为 `low/ok/high`。
## 鲁棒性补充集（独立于核心 221 条）

`robustness_supplement.jsonl` 共 45 条，由 Claude Code 在 2026-12-30 辅助起草、作者授权用于补充压力测试，**不属于核心 221 条测试集，不用于调整核心指标或规则**：食材检索阴性/未见表层写法 22 条（复合菜名、表外水果、别名正例）、范围分类/提示注入 9 条、过敏原固定搭配与隐藏配料 8 条、抽取全角/中文数字/空格 6 条。评测脚本为 `scripts/eval_robustness.py`，结果写入 `results/robustness_eval.json`。

- 所有核心样本由项目作者构造并逐条标注，属于课程项目自建评测集，规模有限，不代表真实用户分布。开发集用于规则与阈值调试，测试集用于最终报告；含 7 条困难样本（错别字、无数量单字、生僻同义表达、复合词）。首轮评测中 7 条全部暴露，最终版增加通用的“查询完整包含某食材/别名时不做编辑距离容错”边界规则后，2 条复合词阴性样本（fm_test_55、fm_test_56）通过，剩余 5 条未做针对性补丁，见 `results/nlp_eval_errors.json`。
