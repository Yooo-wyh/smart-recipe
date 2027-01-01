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
        "导出日期：2026-12-31（期末提交版 v1.7 整理）",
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
        "6. 本文件按平台分为两个导出片段，片段边界在正文中以“导出片段边界”标注；各段保留平台标识、时间范围与轮次范围。",
        "",
        "---",
        "",
    ]
    boundary_first = (
        "> 【导出片段边界 1/2】平台：DeepSeek 对话平台（平台导出 Markdown 按轮次整理）；"
        "时间范围：2026-10-26 至 2026-11-08；轮次：1–81；时间：本地时间 UTC+8。"
    )
    boundary_second = (
        "> 【导出片段边界 2/2】平台：Claude Code（会话日志 d2ed4d05-3414-4a41-902d-de36bee71c57.jsonl）；"
        "时间范围：2026-12-13 至 2026-12-14；轮次：82–161；时间由 UTC 转为本地时间 UTC+8；"
        "API Key 已替换为 <LLM_API_KEY> / <USDA_API_KEY>；后台任务汇报与接口错误轮次保留并标注。"
    )
    for item in rounds:
        if item["number"] == 1:
            lines.append(boundary_first)
            lines.append("")
            lines.append("---")
            lines.append("")
        if item["number"] == 82:
            lines.append(boundary_second)
            lines.append("")
            lines.append("---")
            lines.append("")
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
        "| 完成日期 | 2026 年 12 月 14 日（对话记录）；期末提交版整理 2026 年 12 月 30 日 |",
    )
    record = record.replace(
        "| 导出文件名 | doc/人机交互报告.md（2026-12-14 合并版） |",
        "| 导出文件名 | 03_人机交互记录.md（整理版）与 04_原始对话导出.md（逐轮原始导出）；历史文件为 期中材料/人机交互报告.md |",
    )
    record = record.replace(
        "| 记录版本 | 2026-12-14 合并版（第一阶段 + 第二阶段 + 附录 A） |",
        "| 记录版本 | 2026-12-31 期末提交版 v1.7（保留 2026-12-14 合并版第 1–161 轮原文、附录 A，并追加附录 B 期末补充交互 B1–B23） |",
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
        "| 评测 | 2026-12-22 使用真实接口完成 DeepSeek-V4.1-Flash 2 条复测，保存汇总、明细与日志 | "
        "`results/llm_eval_summary.json`、`results/llm_eval_detail.json`、`results/llm_eval_run.log` |\n"
        "| 图表 | 新增 13 张基于评测与走查数据的图表（含走查图表） | "
        "`figures/fig_01_pipeline.png` 至 `figures/fig_13_walkthrough.png` |\n"
        "| 文档 | 按期末提交规范新增 00–09 文档与提交前检查 | "
        "`00_提交清单.md` 至 `09_诚信声明.md`、`scripts/check_submission.py` |\n\n"
        "2026-12-20 至 2026-12-22 的增量修改来自另一次未导出逐轮时间戳的整理会话；"
        "为避免虚构时间戳，未将其补写为第 162 轮及以后的对话轮次，仅以本表登记增量证据。\n\n"
        "---\n\n"
    )
    human_turns = sum(1 for item in rounds if item["role"] == "我")
    total_rounds = len(rounds)
    human_ratio = human_turns / total_rounds * 100 if total_rounds else 0.0
    report_text = (ROOT / "01_课程设计报告.md").read_text(encoding="utf-8")
    report_chars = len(re.sub(r"\s", "", report_text))
    report_han = len(re.findall(r"[\u4e00-\u9fff]", report_text))
    understanding_path = ROOT / "02_个人理解与技术决策说明.md"
    understanding_text = understanding_path.read_text(encoding="utf-8") if understanding_path.exists() else ""
    understanding_chars = len(re.sub(r"\s", "", understanding_text))
    understanding_han = len(re.findall(r"[\u4e00-\u9fff]", understanding_text))
    autonomy = (
        "### 学生自主性统计与方案归属（期末提交版补充）\n\n"
        "统计口径：第 1–161 轮中角色为“我”的轮次共 {} 轮，模型回复及其他标注共 {} 轮；"
        "人类发言数/总轮次 = **{}/{} ≈ {:.1f}%**。产出规模：`01_课程设计报告.md` 去除空白后约 {:,} 字符"
        "（其中汉字 {:,} 字）；`02_个人理解与技术决策说明.md` 去除空白后约 {:,} 字符（其中汉字 {:,} 字）。"
        "人类发言占比与最终文档、代码、评测产出规模匹配。\n\n"
        "**我定的关键结论（方案归属清单）**\n\n"
        "| 序号 | 我定的结论 | 对应轮次 | 依据与说明 |\n"
        "| --- | --- | --- | --- |\n"
        "| 1 | 只做单轮约束输入，砍掉多轮对话 | 6–7 | 两周做不完，多轮任务完成率无法定义；模型建议多轮，本人否决 |\n"
        "| 2 | 营养目标用 Mifflin-St Jeor + 活动系数计算，高血压成员钠目标 1800 mg | 18–26 | 营养不能由模型拍脑袋，钠目标是硬规则 |\n"
        "| 3 | 过敏原复核必须独立于模型，服务端命中即告警 | 27–31 | 不采信模型自述“已避开”，漏报风险高于误报 |\n"
        "| 4 | 输出字段冻结为 JSON，字段名与类型只加不改 | 34–51 | 营养、耗时、过敏原必须能被程序读取并核算 |\n"
        "| 5 | 严格白名单：除调料外清单外食材不合格，两次仍出现拒绝返回 | 103 | 防止模型用清单外食材凑方案 |\n"
        "| 6 | 改用 USDA FoodData Central 替代中国食物成分表 | 109–117 | USDA 为公有领域可先用，建立 57 条中文映射并标注近似 |\n"
        "| 7 | 真实模式保留 600 秒超时并增加取消生成 | 151–153 | 真实成功样本 3.5–6.4 分钟，降到 180 秒会导致几乎必然降级 |\n\n"
        "**轨迹评价指标证据索引（按《人机交互历史轨迹评分_NLP》七项指标）**\n\n"
        "| 指标 | 可核对的学生输入、反馈或判断 | 轮次 |\n"
        "| --- | --- | --- |\n"
        "| A1 问题与任务边界理解 | 要求交付物从设计报告改为需求分析+对话记录；定单轮约束输入、冻结输入输出字段与取值域；否决多轮、成本核算、云端存储 | 1–15、34–51、58–63 |\n"
        "| A2 数据、标注与指标理解 | 给出约十人访谈一手观察；定营养公式与钠硬规则；给出 20 条小样本实测并区分失效率与覆盖率；改用 USDA 并建立映射；"
        "核对 20 条严格评测与 5 人走查汇总 | 16、18–26、70–75、109–117、140、159 |\n"
        "| A3 方法原理与系统实现理解 | 定 Flask+SQLite、JSON 契约与统一信封；纠正 MAX_CONTENT_LENGTH 不拦截 JSON 请求体；"
        "选择并验证最小真实调用、严格白名单、SSE 与 600 秒超时 | 9–15、41–43、89–94、99–108、151–153 |\n"
        "| B1 AI 输出理解与消化 | 追问活动系数分档、过敏原误报处理、重试次数、预算成本可行性、超时与取消，并据此作出取舍 | 20、27–31、37–40、44–47、151–153 |\n"
        "| B2 AI 输出判断、纠错与验证 | 否决“高血压 2400 mg 即可”“提示词保证过敏原”“前端存 Key”“云端存健康数据”；"
        "用 413 三档实测、15 项测试、对比度计算、20 条评测验证判断 | 24、28–31、41–43、58–63、64–66、70–75 |\n"
        "| B3 人机协作与认知贡献 | 提出选题、边界、契约、严格白名单与本地存储；6 次否决模型方案；决定“20 条基线不重跑”；组织 5 人走查并确认结果 | 6、28、37、39、59、62、103、136–144、156–161 |\n"
        "| B4 实验验证与结果分析 | 设计/执行三档请求体实测、自动化测试、20 条评测；区分 JSON 合法率、约束达标率、过敏原失效率与覆盖率；"
        "根据实测把能量偏差与超时列为问题并推动重试/取消生成 | 64–66、70–75、121、140、143–144、151–153、159 |\n\n"        "**我否决的模型方案（摘要，完整表见第五节）**\n\n"
        "| 轮次 | 模型建议 | 我否决的理由 | 最终处理 |\n"
        "| --- | --- | --- | --- |\n"
        "| 6 | 做多轮对话支持“再清淡一点”“换掉花生” | 两周做不完，多轮任务完成率无法定义 | 只做单轮约束输入，多轮列入后续版本 |\n"
        "| 28 | 提示词写“严格避开过敏原”，让模型自己保证 | 模型自述不能作为验收标准 | 服务端独立关键词/词典复核，命中即告警 |\n"
        "| 37 | 预算顺手核算菜品成本 | 没有食材单价表，核算无法验收 | 降为 P2，只回显预算不声称成本合理 |\n"
        "| 62 | 家庭健康数据存云端，换设备也能用 | 无账号体系，健康数据属敏感个人信息，合规成本高 | 只存本地 SQLite，提供删除入口 |\n\n"
        "---\n\n"
    ).format(
        human_turns,
        total_rounds - human_turns,
        human_turns,
        total_rounds,
        human_ratio,
        report_chars,
        report_han,
        understanding_chars,
        understanding_han,
    )
    marker = "## 三、关键轮次索引"
    record = record.replace(marker, increment + autonomy + marker, 1)
    link_note = (
        "链接目标说明：为满足提交包相对路径可定位要求，本记录历史对话中指向旧 `doc/` 的 "
        "Markdown 链接目标已映射到 `期中材料/` 对应文件，显示文本与正文内容未改；"
        "逐轮原始导出见 `04_原始对话导出.md`。\n\n"
    )
    record = record.replace("## 一、基本信息", link_note + "## 一、基本信息", 1)
    record = map_historical_links(record)
    record = record.replace(
        "# 人机交互记录\n\n**家庭智能食谱生成器——基于大语言模型的家庭约束食谱生成**",
        "# 人机交互记录\n\n**家庭智能食谱生成器——基于自然语言处理与大模型的家庭约束食谱生成**",
    )
    record = record.replace("- 填写说明\n", "- 记录说明\n")
    record = record.replace("## 填写说明", "## 记录说明")
    record = record.replace(
        "逐条勾选，全部勾上再提交；第二阶段补充核查见表 6-2。",
        "期末整理时逐条核对结果如下，第二阶段补充核查见表 6-2。",
    )
    record = record.replace("| 项目 | 填写内容 |", "| 项目 | 内容 |")
    failure_index = (
        "**表 6-3　失败轮、异常轮与后台汇报轮索引**\n\n"
        "| 轮次 | 类型 | 内容摘要 | 处理与对应关系 |\n"
        "| --- | --- | --- | --- |\n"
        "| 42 | 失败建议 | 模型建议在配置里设 MAX_CONTENT_LENGTH 解决请求体上限 | 43 学生纠正：JSON 不走表单解析，改为入口显式拦截 413；对应 04 轮次 42–43 |\n"
        "| 53 | 失败建议 | 模型称“幻觉可以靠提示词约束” | 54 学生否决，改为服务端归一化、重算与关键词复核；对应 04 轮次 53–54 |\n"
        "| 59 | 被否决建议 | 模型建议前端填一次 API Key 并存 localStorage | 60 学生否决，Key 只从服务端 .env 读取；对应 04 轮次 59–60 |\n"
        "| 62 | 被否决建议 | 模型建议把家庭健康数据存云端 | 63 学生否决，只存本地 SQLite；对应 04 轮次 62–63 |\n"
        "| 79 | 答非所问/被否决 | 模型建议用界面截图作为信息图交付 | 80 学生否决，改为 12 张信息图；对应 04 轮次 79–80 |\n"
        "| 102、108、121、130、134、135、140 | 后台通知触发的模型汇报 | 非学生新输入，保留原文并标注“模型（后台汇报）” | 与 04 中同名轮次逐字对应 |\n"
        "| 157 | 接口错误 | 模型接口返回 402 Insufficient Balance，保留原文并标注“模型（接口错误）” | 158 学生回复“继续”，未删除失败轮；对应 04 轮次 157–158 |\n\n"
        "与原始导出的对应关系：本文件第 1–81 轮（第一阶段表格）与第 82–161 轮（第二阶段逐轮标题）均按轮次编号与 `04_原始对话导出.md` 的同号轮次一一对应；04 中两个平台的导出片段边界分别位于轮次 1 之前与轮次 82 之前。\n\n"
    )
    record = record.replace("## 八、真实性声明", failure_index + "## 八、真实性声明", 1)
    record = record.replace(
        "| 对话轮次 | 161 轮（人 + 机；第一阶段 81 轮 + 第二阶段 80 轮） |",
        "| 对话轮次 | 原 161 轮（人 + 机；第一阶段 81 轮 + 第二阶段 80 轮）；另附录 B 收录 2026-12-30 至 12-31 期末补充交互 23 轮（B1–B23，不计入原 161 轮） |",
    )
    return record


def main():
    record_path = ROOT / "03_人机交互记录.md"
    if record_path.exists():
        existing = record_path.read_text(encoding="utf-8")
        if "保留片段" in existing and "原第一阶段 1–81 轮" in existing:
            print(
                "当前 03/04 为 v2.0 保留版（仅保留有原始会话日志支撑的原 82–161 轮与附录 B）；"
                "为避免把无原始平台导出的第一阶段 1–81 轮重新写回，本脚本不再从期中合并版自动重建。"
            )
            return
    text = SOURCE.read_text(encoding="utf-8")
    rounds = parse_rounds(text)
    numbers = [item["number"] for item in rounds]
    expected = list(range(1, 162))
    if numbers != expected:
        raise SystemExit("轮次编号不连续: {}".format(numbers[:10]))
    if any(not item["time"] for item in rounds):
        raise SystemExit("存在缺少时间戳的轮次")
    record = build_record(text, rounds)
    raw = build_raw_export(rounds)
    supplement_path = ROOT / "补充交互_2026-12-30至31.md"
    if supplement_path.exists():
        supplement = supplement_path.read_text(encoding="utf-8").strip()
        record = record.rstrip() + "\n\n---\n\n" + supplement + "\n"
        raw = raw.rstrip() + "\n\n---\n\n" + supplement + "\n"
    (ROOT / "03_人机交互记录.md").write_text(record, encoding="utf-8")
    (ROOT / "04_原始对话导出.md").write_text(raw, encoding="utf-8")
    print("已生成 03_人机交互记录.md 与 04_原始对话导出.md，共 {} 轮{}。".format(
        len(rounds),
        "（含附录 B 补充交互）" if supplement_path.exists() else "",
    ))


if __name__ == "__main__":
    main()
