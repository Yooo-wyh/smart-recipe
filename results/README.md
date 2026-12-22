# results 目录说明

本目录保存可复现的评测结果、逐条预测、错例与运行日志，均为机器可读文件。

| 文件 | 内容 | 生成方式 |
| --- | --- | --- |
| `nlp_eval_summary.json` | 5 个 NLP 组件在开发集/测试集上的基线 vs 改进后指标、性能计时 | `python scripts/eval_nlp.py` |
| `nlp_eval_predictions.csv` | 全部评测样本的输入、期望、预测与是否正确 | 同上 |
| `nlp_eval_errors.json` | 测试集上改进后流水线的剩余错例及字段级差异 | 同上 |
| `nlp_eval.log` | 评测汇总与错例清单文本日志 | 同上 |
| `data_version.json` | 评测集与 USDA 数据文件的 sha256、字节数、样本计数 | 同上 |
| `performance.json` | 各组件单次调用耗时（200 次均值） | 同上 |
| `demo_plan_summary.json` | 内置演示引擎 20 条样本的系统级复核汇总 | `python scripts/evaluate.py --demo --n 20 --out results/demo_plan_summary.json --detail results/demo_plan_detail.json` |
| `walkthrough_summary.json` | 5 人 × 5 任务形成性走查与快速问卷汇总（任务用时、提示次数、各题均分、反馈） | `python scripts/build_walkthrough_summary.py`（读取 `期中材料/走查记录表.csv` 与 `走查可用性问卷.csv`） |
| `demo_plan_detail.json` | 演示引擎 20 条样本逐条明细 | 同上 |
| `test_run_log.txt` | pytest、flake8 与提交前检查输出 | 2026-12-22 本地运行 |
| `historical_llm_eval.json` | 2026-12-13 DeepSeek-V4.1-Flash 20 条评测的文档记录汇总（原始逐条文件未随包，仅作历史背景） | 根据 `期中材料/课程设计.md` 6.5 与 `期中材料/需求分析.md` 5.8 转录 |

复现命令：

```powershell
python scripts/eval_nlp.py
python scripts/evaluate.py --demo --n 20 --out results/demo_plan_summary.json --detail results/demo_plan_detail.json
python scripts/generate_figures.py
```
