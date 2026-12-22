# 数据目录说明

| 文件/目录 | 说明 | 是否提交 |
| --- | --- | --- |
| `food_mapping_zh_en.csv` | 人工维护的中文食材 → USDA 英文检索词/FDC ID 映射 | 是 |
| `food_composition_usda.json` | 由 `scripts/build_usda_food_table.py` 从 USDA FoodData Central 生成的每 100 g 营养表，共 57 条 | 是（USDA 公有领域数据） |
| `eval/` | 5 个离线评测集（食材抽取、检索、过敏原、范围分类、约束校验）与标注口径说明 | 是 |
| `recipe.db` | 家庭档案与食谱历史 SQLite 数据库 | 否（`.gitignore` 已忽略） |

## USDA 数据来源

- 来源：U.S. Department of Agriculture, Agricultural Research Service, FoodData Central
- 网址：https://fdc.nal.usda.gov/
- 许可：美国联邦政府作品，通常属于公有领域
- 获取方式：`scripts/build_usda_food_table.py` + `USDA_API_KEY`
- 单位：每 100 g 可食部
- 注意：USDA 没有部分中国特有食物，`approx=true` 表示用相近食物替代；`partial=true` 表示存在未匹配食材或无法换算的用量。

## 重建

```powershell
$env:USDA_API_KEY="你的Key"
python scripts/build_usda_food_table.py
```

重建后请人工复核 `match_status`、`match_description` 与 `per_100g`。
