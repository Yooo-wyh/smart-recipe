"""从期中材料/人机交互报告.md 生成 03_人机交互记录.md 与 04_原始对话导出.md。

只做格式转换与元数据更新，不改写任何一轮对话原文，不合并/删除轮次。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "期中材料" / "人机交互报告.md"

# 历史对话中的旧链接目标 -> 当前提交包内可定位路径（仅替换 Markdown 链接目标，正文显示文本不变）。
HISTORICAL_LINK_MAP = {
    "doc/家庭智能食谱生成器需求设计.md": "期中材料/需求分析.md",
    "doc/家庭智能食谱生成器课程设计.md": "期中材料/课程设计.md",
    "doc/食物成分数据授权与接入清单.md": "期中材料/食物成分数据授权与接入清单.md",
    "doc/USDA食物成分映射方案.md": "期中材料/USDA食物成分映射方案.md",
    "doc/期末答辩走查清单.md": "期中材料/走查清单.md",
    "doc/家庭智能食谱生成器人机交互报告.md": "期中材料/人机交互报告.md",
    "doc/走查记录表.csv": "期中材料/走查记录表.csv",
    "doc/走查可用性问卷.csv": "期中材料/走查可用性问卷.csv",
    "doc/走查清单.md": "期中材料/走查清单.md",
}


def map_historical_links(text):
    for old, new in HISTORICAL_LINK_MAP.items():
        text = text.replace("]({})".format(old), "]({})".format(new))
    return text


def parse_rounds(text):
    rounds = []
    # 第一阶段：五次会话的 Markdown 表格
    current_date = None
    lines = text.splitlines()
    for line in lines:
        heading = re.match(r"^### 第.次会话｜(\d{4}-\d{2}-\d{2}) ", line)
        if heading:
            current_date = heading.group(1)
            continue
        row = re.match(r"^\| (\d+) \| (\d{2}:\d{2}) \| (我|模型) \| (.*) \|\s*$", line)
        if row and current_date:
            rounds.append(
                {
                    "number": int(row.group(1)),
                    "time": "{} {}".format(current_date, row.group(2)),
                    "role": row.group(3),
                    "content": row.group(4).strip(),
                }
            )
    # 第二阶段：逐轮标题块
    start = text.index("#### 轮次 82｜")
    end = text.index("## 三、关键轮次索引")
    second = text[start:end]
    headings = list(re.finditer(r"^#### 轮次 (\d+)｜([^｜\n]+)｜([^\n]+)\n", second, re.M))
    for index, heading in enumerate(headings):
        content_end = headings[index + 1].start() if index + 1 < len(headings) else len(second)
        content = second[heading.end() : content_end].strip()
        content = re.sub(r"\n-{3,}\s*$", "", content).strip()
        rounds.append(
            {
                "number": int(heading.group(1)),
                "time": heading.group(2).strip(),
                "role": heading.group(3).strip(),
                "content": content,
            }
        )
    rounds.sort(key=lambda item: item["number"])
    return rounds


def build_raw_export(rounds):
    lines = [
        "# 原始对话导出",
        "",
        "对应文件：`03_人机交互记录.md`",
        "导出日期：2026-12-22（期末提交版整理）",
        "轮次范围：1–{}（连续编号，共 {} 轮）".format(rounds[-1]["number"], len(rounds)),
        "",
        "说明：",
        "",
        "1. 本文件与 `03_人机交互记录.md` 逐轮对应，轮次编号、时间、角色与内容一致。",
        "2. 第一阶段（轮次 1–81）来自平台导出并按轮次整理，表格中的时分秒按所在会话日期补全为完整日期时间。",
        "3. 第二阶段（轮次 82–161）来自 Claude Code 会话日志 d2ed4d05-3414-4a41-902d-de36bee71c57，",
        "   时间由 UTC 转为本地时间（UTC+8）；API Key 已隐藏；后台任务汇报与接口错误轮次保留并标注。",
        "4. 未删除失败轮次，未合并轮次，未改写模型或学生原文（仅转义行首 Markdown 标题符以免破坏目录）。",
        "5. 为满足提交包相对路径可定位要求，历史对话中指向旧 doc/ 的 Markdown 链接目标已映射到 期中材料/ 对应文件，显示文本与正文内容未改。",
        "",
        "---",
        "",
    ]
    for item in rounds:
        lines.append(
            "## 轮次 {}｜{}｜{}".format(item["number"], item["time"], item["role"])
        )
        lines.append("")
        lines.append(map_historical_links(item["content"]))
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def build_record(text, rounds):
    record = text
    record = record.replace(
        "| 完成日期 | 2026 年 12 月 14 日 |",
        "| 完成日期 | 2026 年 12 月 14 日（对话记录）；期末提交版整理 2026 年 12 月 22 日 |",
    )
    record = record.replace(
        "| 导出文件名 | doc/人机交互报告.md（2026-12-14 合并版） |",
        "| 导出文件名 | 03_人机交互记录.md（整理版）与 04_原始对话导出.md（逐轮原始导出）；历史文件为 期中材料/人机交互报告.md |",
    )
    record = record.replace(
        "| 记录版本 | 2026-12-14 合并版（第一阶段 + 第二阶段 + 附录 A） |",
        "| 记录版本 | 2026-12-22 期末提交版（保留 2026-12-14 合并版第 1–161 轮原文与附录 A） |",
    )
    old_note = (
        "注：第二阶段对话原文中出现的旧文件名（如 `家庭智能食谱生成器人机交互报告.md`、"
        "`家庭智能食谱生成器课程设计.md`、`家庭智能食谱生成器需求设计.md`、`期末答辩走查清单.md`）"
        "为当时的文件名；当前对应文件为 `doc/人机交互报告.md`、`doc/课程设计.md`、`doc/需求分析.md`、"
        "`doc/走查清单.md`。"
    )
    new_note = (
        "注：第二阶段对话原文中出现的旧文件名（如 `家庭智能食谱生成器人机交互报告.md`、"
        "`家庭智能食谱生成器课程设计.md`、`家庭智能食谱生成器需求设计.md`、`期末答辩走查清单.md`）"
        "为当时的文件名；期末提交版已将原 `doc/` 目录整体迁至 `期中材料/`，对应文件为 "
        "`期中材料/人机交互报告.md`、`期中材料/课程设计.md`、`期中材料/需求分析.md`、"
        "`期中材料/走查清单.md`；本文件为 `03_人机交互记录.md`，逐轮原始文本另见 `04_原始对话导出.md`。"
    )
    record = record.replace(old_note, new_note)
    increment = (
        "### 期末增量说明（2026-12-20 至 2026-12-22）\n\n"
        "第 1–161 轮对话原文保持原样，未新增、未改写、未删除任何轮次。"
        "期末提交版在原对话记录之后完成以下增量工作，证据位置均可在提交包内定位：\n\n"
        "| 类别 | 期末新增内容 | 证据位置 |\n"
        "| --- | --- | --- |\n"
        "| 代码 | 新增可评测 NLP 组件：文本归一化、食材文本抽取、别名规范、"
        "编辑距离与字符 n-gram TF-IDF 检索、过敏原同义词组检测、任务范围分类 | "
        "`backend/nlp/`、`backend/food_data.py`、`backend/recipe_service.py`、`app.py` |\n"
        "| 代码 | 新增 `/api/ingredients/parse` 接口与前端“一句话智能识别”入口 | "
        "`app.py`、`templates/index.html`、`static/js/app.js` |\n"
        "| 数据 | 新增 5 个带开发/测试划分的离线评测集 | `data/eval/*.jsonl` |\n"
        "| 评测 | 新增离线组件评测脚本、真实评测结果、错例与运行日志 | `scripts/eval_nlp.py`、"
        "`results/nlp_eval_summary.json`、`results/nlp_eval_errors.json`、"
        "`results/nlp_eval_predictions.csv`、`results/nlp_eval.log` |\n"
        "| 图表 | 新增 12 张基于真实评测结果的图表 | "
        "`figures/fig_01_pipeline.png` 至 `figures/fig_12_nutrient_ratio.png` |\n"
        "| 文档 | 按期末提交规范新增 00–09 文档与提交前检查 | "
        "`00_提交清单.md` 至 `09_诚信声明.md`、`scripts/check_submission.py` |\n\n"
        "2026-12-20 至 2026-12-22 的增量修改来自另一次未导出逐轮时间戳的整理会话；"
        "为避免虚构时间戳，未将其补写为第 162 轮及以后的对话轮次，仅以本表登记增量证据。\n\n"
        "---\n\n"
    )
    marker = "## 三、关键轮次索引"
    record = record.replace(marker, increment + marker, 1)
    link_note = (
        "链接目标说明：为满足提交包相对路径可定位要求，本记录历史对话中指向旧 `doc/` 的 "
        "Markdown 链接目标已映射到 `期中材料/` 对应文件，显示文本与正文内容未改；"
        "逐轮原始导出见 `04_原始对话导出.md`。\n\n"
    )
    record = record.replace("## 一、基本信息", link_note + "## 一、基本信息", 1)
    record = map_historical_links(record)
    return record


def main():
    text = SOURCE.read_text(encoding="utf-8")
    rounds = parse_rounds(text)
    numbers = [item["number"] for item in rounds]
    expected = list(range(1, 162))
    if numbers != expected:
        raise SystemExit("轮次编号不连续: {}".format(numbers[:10]))
    if any(not item["time"] for item in rounds):
        raise SystemExit("存在缺少时间戳的轮次")
    (ROOT / "03_人机交互记录.md").write_text(
        build_record(text, rounds), encoding="utf-8"
    )
    (ROOT / "04_原始对话导出.md").write_text(
        build_raw_export(rounds), encoding="utf-8"
    )
    print("已生成 03_人机交互记录.md 与 04_原始对话导出.md，共 {} 轮。".format(len(rounds)))


if __name__ == "__main__":
    main()
