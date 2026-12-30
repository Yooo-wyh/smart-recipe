# results 目录说明

本目录保存可复现的评测结果、逐条预测、错例与运行日志，均为机器可读文件。

| 文件 | 内容 | 生成方式 |
| --- | --- | --- |
| `nlp_eval_summary.json` | 5 个 NLP 组件在开发集/测试集上的基线 vs 改进后指标、性能计时（2026-12-30 复跑，指标与 2026-12-22 一致） | `python scripts/eval_nlp.py` |
| `nlp_eval_predictions.csv` | 全部评测样本的输入、期望、预测与是否正确 | 同上 |
| `nlp_eval_errors.json` | 测试集上改进后流水线的剩余错例及字段级差异 | 同上 |
| `nlp_eval.log` | 评测汇总与错例清单文本日志 | 同上 |
| `data_version.json` | 评测集与 USDA 数据文件的 sha256、字节数、样本计数 | 同上 |
| `performance.json` | 各组件单次调用耗时（200 次均值，2026-12-30 复跑值） | 同上 |
| `stability_check.json` | 连续两次独立复跑的指标/错例/预测一致性检查与两次耗时对比 | `python scripts/check_stability.py` |
| `annotation_agreement.json` | 第二标注人 164 条测试样本独立复评：逐样本一致率 93.29%、样本级 Kappa 0.9423、分任务一致率/Kappa 与分歧清单 | `python scripts/compute_annotation_agreement.py` |
| `annotation_adjudication.json` | 11 条分歧的逐条仲裁记录（保留原标签及理由） | 人工复核 |
| `demo_plan_summary.json` | 内置演示引擎 20 条样本的系统级复核汇总 | `python scripts/evaluate.py --demo --n 20 --out results/demo_plan_summary.json --detail results/demo_plan_detail.json` |
| `walkthrough_summary.json` | 5 人 × 5 任务形成性走查与快速问卷汇总（任务用时、提示次数、各题均分、反馈） | `python scripts/build_walkthrough_summary.py`（读取 `期中材料/走查记录表.csv` 与 `走查可用性问卷.csv`） |
| `demo_plan_detail.json` | 演示引擎 20 条样本逐条明细 | 同上 |
| `test_run_log.txt` | pytest、flake8、compileall、离线评测、稳定性检查与提交前检查输出 | 2026-12-30 本地运行 |
| `llm_eval_summary.json` | 2026-12-30 当前主结果：提示词 v1.5 + 家中常备白名单 20 条真实复测汇总（15 真实调用全部有效、5 超时降级；严格合格率 100%、JSON 首次合法率 100%、约束修正重试 2、约束满足率/耗时达标率 100%、平均能量偏差 7.2%、平均钠偏差 16.5%、钠不超目标率 100%、平均钠超标偏差 0.0%、模型 vs USDA 5.3%） | `python scripts/evaluate.py --n 20 --out results/llm_eval_summary.json --detail results/llm_eval_detail.json` |
| `llm_eval_detail.json` | 2026-12-30 v1.5 真实复测 20 条逐条明细（状态、复核字段、餐次耗时、过敏原警告、USDA 对比、model、prompt_version、constraint_retry_reasons、llm_calls（含 usage token 用量）、request_elapsed_ms 等元数据） | 同上 |
| `llm_eval_run.log` | v1.5 真实复测运行日志（20 次请求耗时中位数 171.1 秒、平均 283.7 秒、最长 601.1 秒；含 request_id 与 5 次超时降级原因） | 同上（重定向标准输出，UTF-8） |
| `llm_eval_v14_n5_summary.json` / `_detail.json` / `_run.log` | 2026-12-30 提示词 v1.4 + 家中常备白名单 5 条试跑（已被 20 条主结果取代，保留作过程证据）：4 条真实调用全部严格合格、约束满足/耗时达标率 100%、平均能量偏差 6.9%、钠偏差 69.7%，1 条超时降级 | `python scripts/evaluate.py --n 5 --out results/llm_eval_v14_n5_summary.json --detail results/llm_eval_v14_n5_detail.json` |
| `archive_v13/` | 提示词 v1.3 的 20 条对照原始汇总/明细/日志（15 条真实调用、5 条降级、严格合格率 60.0%、耗时达标率 55.6%、能量偏差 27.3%） | 2026-12-30 复测时备份 |
| `llm_eval_v14_run2_summary.json` / `_detail.json` / `_run.log` | 2026-12-30 同配置第二次 20 条重复验证：15 条真实调用全部有效、5 条 600 秒超时降级；严格合格率/约束满足率/耗时达标率 100%、能量偏差 8.0%、钠偏差 64.1%、模型 vs USDA 5.3% | `python scripts/evaluate.py --n 20 --out results/llm_eval_v14_run2_summary.json --detail results/llm_eval_v14_run2_detail.json` |
| `llm_eval_v15_run2_summary.json` / `_detail.json` / `_run.log` | 2026-12-30/31 v1.5 第二次 20 条重复验证：12 条有效、1 条严格白名单拒绝、7 条超时；能量偏差 6.3%、钠偏差 16.4%、钠不超目标率 100%、USDA 未匹配 0；`llm_calls` 含 usage token 用量（13 次共 242,753） | `python scripts/evaluate.py --n 20 --out results/llm_eval_v15_run2_summary.json --detail results/llm_eval_v15_run2_detail.json` |
| `llm_eval_v15_n5_summary.json` / `_detail.json` / `_run.log` | 2026-12-30 提示词 v1.5 先导 5 条试跑（已被 20 条主结果取代，保留作过程证据）：3 条真实调用全部合格、钠比 0.803–0.848（平均钠偏差 17.6%、不超目标率 100%）、能量偏差 8.8%，2 条超时降级 | `python scripts/evaluate.py --n 5 --out results/llm_eval_v15_n5_summary.json --detail results/llm_eval_v15_n5_detail.json` |
| `archive_v14/` | 提示词 v1.4 的 20 条对照原始汇总/明细/日志（19 条真实调用全部合格、1 条超时降级、能量偏差 7.6%、钠绝对偏差 70.3%） | 2026-12-30 备份 |
| `robustness_eval.json` | 独立鲁棒性补充集 45 条评测结果（43/45 正确；2 条错例） | `python scripts/eval_robustness.py` |
| `historical_llm_eval.json` | 2026-12-13 DeepSeek-V4.1-Flash 20 条评测的文档记录汇总（原始逐条文件未随包，仅作历史背景） | 根据 `期中材料/课程设计.md` 6.5 与 `期中材料/需求分析.md` 5.8 转录 |

复现命令：

```powershell
python scripts/eval_nlp.py
python scripts/check_stability.py
python scripts/build_walkthrough_summary.py
python scripts/evaluate.py --demo --n 20 --out results/demo_plan_summary.json --detail results/demo_plan_detail.json
python scripts/generate_figures.py
# 需要 Key 时可选：python scripts/evaluate.py --n 20 --out results/llm_eval_summary.json --detail results/llm_eval_detail.json
```
