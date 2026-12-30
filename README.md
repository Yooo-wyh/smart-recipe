# 家庭智能食谱生成器

面向中国家庭的智能食谱生成 Demo：录入家庭成员的年龄、身高、体重与饮食限制，结合冰箱现有食材、计划购买食材与家中常备食材，通过硅基流动接口调用 DeepSeek-V4.1-Flash 生成一日三餐、营养分析、过敏原提示与分类购物清单。

项目同时实现了可单独评测的 NLP 处理链路：食材文本归一化与结构化抽取、中文别名规范、USDA 食物成分检索排序（编辑距离 + 字符 n-gram TF-IDF）、过敏原同义词组检测、任务范围分类，以及基于固定评测集的离线对照评测与图表。

## 功能

- 家庭档案管理：成员身体数据、过敏原、忌口、慢性病、口味偏好
- 营养目标：Mifflin-St Jeor 计算 BMR/TDEE，按成员汇总全家能量与营养素目标
- 营养重算：按配料用量 × USDA FoodData Central 每 100 g 数据重算，未匹配食材/近似用量标记 partial
- 个体份量：按成员能量目标比例分配每道菜份量，并汇总每人每日估算摄入
- 智能识别食材：`POST /api/ingredients/parse` 从“3个番茄、半斤牛肉、2个鸡蛋”这类自由文本抽取规范化食材与用量（支持别名、中文数字、量词、单字调料条件识别）
- 过敏原复核：同义词组扩展（牛奶→芝士/黄油/奶油，大豆→豆腐/豆浆/生抽）+ 固定搭配屏蔽（鱼香茄子、牛油果、鸡蛋果），输出命中词与证据
- 范围分类：入口识别疾病用药、极端节食、非烹饪任务、违法有害四类拒答请求（忽略空格/标点干扰）
- 智能生成：DeepSeek-V4.1-Flash 结构化 JSON 输出，后端校验、重试、过敏原复核
- 严格白名单：除调料外，菜品只能使用冰箱现有 + 计划购买 + 家中常备食材；两次仍出现清单外食材则拒绝返回方案
- 家中常备食材：前端默认预置大米、面粉、面条、小米、燕麦片、鸡蛋、牛奶、苹果、香蕉（可增删），默认可用且不计入计划购买清单
- 流式输出：`/api/generate/stream` 通过 SSE 推送模型 token、阶段状态与心跳，前端实时预览并支持取消生成
- 生成后复核：餐数、单餐耗时、忌口、过敏原、能量与白名单；首次违规自动回传模型修正一次
- 结果展示：三餐菜品、步骤、营养、全家摄入对比、购物清单，并回显本次预算与时限
- 历史记录：自动保存、收藏、查看、删除
- 离线演示：未配置 API Key 时自动使用内置演示引擎，保证 Demo 可运行
- 用户走查证据（项目特点）：本人主持 5 人 × 5 任务形成性走查，25/25 任务完成、3/25 需提示，快速可用性问卷总平均 4.64/5；原始记录在 `期中材料/走查记录表.csv`、`期中材料/走查可用性问卷.csv`，汇总见 `results/walkthrough_summary.json` 与 `figures/fig_13_walkthrough.png`，写入 `01_课程设计报告.md` 2.6 节与 `08_演示说明.md` 第 4 节

## 快速运行

```powershell
cd smart-recipe
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env    # 填写 LLM_API_KEY（可留空使用演示模式）
python app.py
```

打开 <http://127.0.0.1:5000>。不填 API Key 也能运行：页面右上角显示「演示模式」，点击生成会返回内置示例食谱。

> 若 `python` 命令指向 Windows 应用商店的占位程序（执行时报 9009），请先打开 Anaconda Prompt，或改用本机 Anaconda 环境中的 `python.exe` 完整路径执行。

### 配置说明（.env）

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `LLM_API_KEY` | 硅基流动 API Key | 空（演示模式） |
| `LLM_BASE_URL` | OpenAI 兼容地址 | `https://api.siliconflow.cn/v1` |
| `LLM_MODEL` | 模型名 | `deepseek-ai/DeepSeek-V4.1-Flash` |
| `LLM_TIMEOUT` | 请求超时（秒） | `600` |
| `LLM_MAX_TOKENS` | 最大输出 token | `4096` |
| `APP_PORT` | 端口 | `5000` |

## 期末提交包结构

```text
smart-recipe/
├── 00_提交清单.md
├── 01_课程设计报告.md
├── 02_个人理解与技术决策说明.md
├── 03_人机交互记录.md
├── 04_原始对话导出.md
├── 05_运行说明.md
├── 06_数据与标注说明.md
├── 07_评测报告.md
├── 08_演示说明.md
├── 09_诚信声明.md
├── 源代码/                    # 按提交规范同步的源代码归档副本（与根目录一致，见 _manifest.json）
├── results/                   # 离线评测指标、逐条预测、错例、性能、走查汇总、日志、测试记录
├── figures/                   # 14 张评测/走查图表 + figures/screenshots/ 14 张界面截图
├── data/
│   ├── food_mapping_zh_en.csv
│   ├── food_composition_usda.json
│   ├── eval/                  # 5 个离线评测集与标注口径
│   └── recipe.db              # 首次运行自动生成（不提交）
├── 标注复评/                  # 独立标注操作指南、候选清单与第二标注人已填写的 5 个 CSV
├── 期中材料/                  # 期中需求分析、课程设计、人机交互报告、走查记录、图片
├── app.py                     # Flask 入口与 API 路由（运行入口）
├── config.py
├── backend/
│   ├── nlp/                   # text_norm / extractor / retriever / allergen / scope / lexicon
│   ├── database.py
│   ├── nutrition.py
│   ├── llm_client.py
│   ├── recipe_service.py
│   ├── food_data.py
│   └── demo_generator.py
├── templates/index.html
├── static/css/style.css
├── static/js/app.js
├── tests/                     # 70 项 pytest（含 test_nlp.py）
├── scripts/
│   ├── eval_nlp.py            # 离线 NLP 组件评测（基线 vs 改进后）
│   ├── check_stability.py     # 两次独立复跑的指标/错例/预测一致性检查
│   ├── prepare_annotation_sheet.py      # 生成独立标注（复评）空白表
│   ├── compute_annotation_agreement.py  # 计算第二标注一致率与 Cohen's Kappa
│   ├── evaluate.py            # 20 条生成请求评测
│   ├── generate_figures.py    # 根据 results/ 生成 14 张图表（含 fig_14 真实模型复测图）
│   ├── eval_robustness.py     # 独立鲁棒性补充集 45 条评测
│   ├── build_walkthrough_summary.py  # 从走查 CSV 生成汇总 JSON
│   ├── build_usda_food_table.py
│   ├── build_interaction_exports.py
│   ├── sync_source.py         # 同步 源代码/
│   └── check_submission.py    # 提交前检查
├── .github/workflows/tests.yml
├── requirements.txt
└── README.md
```

## API 速览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查与模型状态 |
| GET/POST | `/api/families` | 家庭档案列表 / 新建 |
| GET/PUT/DELETE | `/api/families/<id>` | 档案详情 / 更新 / 删除 |
| POST | `/api/ingredients/parse` | 一句话食材文本解析（`{"text": "3个番茄、半斤牛肉"}`） |
| POST | `/api/generate` | 生成食谱（同步） |
| POST | `/api/generate/stream` | 生成食谱（SSE 流式 token/状态/结果） |
| GET | `/api/history?family_id=` | 历史列表 |
| GET/DELETE | `/api/history/<id>` | 历史详情 / 删除 |
| POST | `/api/history/<id>/favorite` | 收藏切换 |

所有响应带 `X-Request-ID` 头；错误响应的 `error` 对象中也包含同一个 `request_id`，便于按 ID 查日志。生成结果 `meta.llm_calls` 记录每次模型调用的模型名、提示词版本、温度、max_tokens、耗时与结果。

生成请求示例：

```json
{
  "family_id": 1,
  "ingredients": [{"name": "番茄", "amount": "3 个"}, {"name": "鸡蛋", "amount": "6 个"}],
  "pantry_ingredients": [{"name": "大米", "amount": "适量"}],
  "options": {"meals_per_day": 3, "budget_yuan": 100, "max_minutes": 40, "extra": "清淡少盐"},
  "force_demo": false
}
```

## 测试

```bash
pip install -r requirements-dev.txt
pytest -q
flake8 app.py config.py backend scripts tests
```

测试使用临时 SQLite 与演示模式，不消耗 API 额度；当前共 70 项。最近一次运行记录见 `results/test_run_log.txt`。

提交包自检：

```bash
python scripts/check_submission.py
```

检查 00–09 文件、`源代码/`、`data/`、`results/`、`figures/`、README 与文档引用路径、敏感文件忽略、Key 模式、USDA 数据表完整性、源代码同步一致性等。

## 定量评测

离线、无需 Key、可复现：

```bash
python scripts/eval_nlp.py
python scripts/check_stability.py
python scripts/build_walkthrough_summary.py
python scripts/evaluate.py --demo --n 20 --out results/demo_plan_summary.json --detail results/demo_plan_detail.json
python scripts/generate_figures.py
```

`scripts/eval_nlp.py` 在 `data/eval/` 的核心 221 条样本（dev 57 / test 164）上输出 5 个 NLP 组件的基线 vs 改进后指标、逐条预测与错例；另有独立鲁棒性补充集 45 条由 `scripts/eval_robustness.py` 评测（43/45 正确，`results/robustness_eval.json`），写入 `results/nlp_eval_summary.json`、`nlp_eval_predictions.csv`、`nlp_eval_errors.json`、`nlp_eval.log`、`performance.json`、`data_version.json`；`scripts/check_stability.py` 连续两次独立复跑并核对指标、错例与预测一致，写入 `results/stability_check.json`。当前测试集主要结果：食材抽取 F1 0.9801（基线 0.2238）、检索正例 Top-1 1.0000 且阴性误接受率 0.00（0/8；基线 Top-1 0.7708，首轮阴性误接受 0.25 已由通用复合词包含边界修复）、过敏原 micro F1 0.9825（基线 0.4500）、范围分类准确率 0.9333（基线 0.7667）、约束字段准确率 1.0000（基线 0.9242）；测试集剩余错例 5 条。

真实模型评测（可选，需要 Key）：

```powershell
$env:EVAL_API_KEY="你的硅基流动Key"; python scripts/evaluate.py --n 20 --out results/llm_eval_summary.json --detail results/llm_eval_detail.json
```

2026-12-30 已用有效 Key 完成提示词 v1.5 + 家中常备白名单的 20 条复测：15 条真实调用全部返回有效方案（5 条 600 秒超时降级）；严格合格率 100%、JSON 首次合法率 100%、餐数/耗时/清单外/忌口达标率均 100%、平均能量偏差 7.2%、平均钠偏差 16.5%、钠不超目标率 100%、模型 vs USDA 能量偏差 5.3%，逐条明细（含调用元数据）与日志见 `results/llm_eval_detail.json`、`results/llm_eval_run.log`。提示词 v1.4 的两次 20 条对照（严格合格率 100%、能量偏差 7.6%/8.0%、钠绝对偏差 70.3%/64.1%）归档在 `results/archive_v14/` 与 `llm_eval_v14_run2_*`；提示词 v1.3 对照（严格合格率 60.0%、耗时达标率 55.6%、能量偏差 27.3%）归档在 `results/archive_v13/`；v1.5 5 条先导试跑见 `results/llm_eval_v15_n5_summary.json`；同配置第二次 20 条重复验证见 `results/llm_eval_v15_run2_summary.json`（12 条有效、1 条严格白名单拒绝、7 条超时，能量偏差 6.3%、钠偏差 16.4%、USDA 未匹配 0，`llm_calls.usage` 记录 token 用量）。

## 日志与重试

- 每个 API 响应带 `X-Request-ID`，服务端访问日志与 LLM 失败日志使用同一个 ID，便于排查。
- LLM 客户端对 429/5xx 按 `Retry-After` 或指数退避重试最多 2 次；超时与网络错误不重试，交给上层降级。
- 生成后约束不满足时，会把违规项回传模型修正一次（含总能量低于目标 80%），结果通过 `meta.constraint_retry` 与 `meta.constraint_retry_reasons` 标注；两次仍出现清单外食材时返回 502 `llm_constraint_violation`，不保存历史。
- 每次 LLM 调用的模型、提示词版本、参数与耗时记录在 `result.meta.llm_calls`。

## 数据备份与恢复

- 数据库为单文件 `data/recipe.db`。停止服务后复制该文件即可备份。
- 恢复：停止服务，用备份文件替换 `data/recipe.db`，再重新启动。
- `.env` 与 `data/*.db` 均已被 `.gitignore` 忽略，不要提交到仓库。

## 文档

- [提交清单](00_提交清单.md)
- [课程设计报告](01_课程设计报告.md)
- [个人理解与技术决策说明](02_个人理解与技术决策说明.md)
- [人机交互记录](03_人机交互记录.md) / [原始对话导出](04_原始对话导出.md)
- [运行说明](05_运行说明.md)
- [数据与标注说明](06_数据与标注说明.md)
- [评测报告](07_评测报告.md)
- [演示说明](08_演示说明.md)
- [诚信声明](09_诚信声明.md)
- 课程设计阅读版（按课程设计模板排版）：[课程设计_家庭智能食谱生成器.docx](课程设计_家庭智能食谱生成器.docx)
- 课程设计详细版（扩写走查测评与独立标注内容，按课程设计模板排版）：[课程设计_家庭智能食谱生成器_详细版.docx](课程设计_家庭智能食谱生成器_详细版.docx)
- 期末补充交互（附录 B 源文件）：[补充交互_2026-12-30至31.md](补充交互_2026-12-30至31.md)
- 答辩自测（非规范必交）：[10_答辩自测.md](10_答辩自测.md)
- 期中材料：[需求分析](期中材料/需求分析.md)、[课程设计](期中材料/课程设计.md)、[人机交互报告](期中材料/人机交互报告.md)、[项目界面截图](期中材料/项目界面截图.md)、[USDA 食物成分映射方案](期中材料/USDA食物成分映射方案.md)、[食物成分数据授权与接入清单](期中材料/食物成分数据授权与接入清单.md)、[走查清单](期中材料/走查清单.md)

## 安全与隐私

- API Key 仅从 `.env` 读取，不写入代码与前端
- 用户输入长度受限、JSON 校验、请求体 64 KB 上限
- 过敏原二次词典复核，输出命中关键词与证据；结果仅作参考，不替代医生或营养师建议
- 真实生成默认严格白名单，清单外食材两次仍出现则拒绝返回（演示模式除外）
- 默认仅监听 `127.0.0.1`；如需部署到局域网或公网，请自行增加认证、限流与反向代理
