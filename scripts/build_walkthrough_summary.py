"""从期中材料/走查记录表.csv 与走查可用性问卷.csv 生成走查汇总结果。

原始记录为 2026-12-14 的 5 人形成性任务走查（5 人 × 5 任务 = 25 条任务记录，
5 份可用性问卷）。本脚本只做读取、编码兼容与汇总，不改写原始记录。
输出：results/walkthrough_summary.json
"""
import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "期中材料"
RECORD_CSV = SOURCE_DIR / "走查记录表.csv"
QUESTIONNAIRE_CSV = SOURCE_DIR / "走查可用性问卷.csv"
OUTPUT = ROOT / "results" / "walkthrough_summary.json"

TASK_NAMES = {
    "A": "建档 + 演示生成",
    "B": "真实模式与流式等待",
    "C": "营养理解",
    "D": "过敏与忌口",
    "E": "历史复用",
}

QUESTION_NAMES = [
    "Q1容易上手",
    "Q2理解营养信息",
    "Q3等待时知道系统在做什么",
    "Q4过敏提示醒目",
    "Q5愿意再次使用",
]


def read_csv_compat(path):
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(encoding)
            return list(csv.DictReader(text.splitlines()))
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别编码: {}".format(path))


def to_int(value):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def main():
    records = read_csv_compat(RECORD_CSV)
    questionnaires = read_csv_compat(QUESTIONNAIRE_CSV)

    participants = sorted({row["参与者"].strip() for row in records})
    task_rows = {}
    for row in records:
        task = row["任务"].strip()
        entry = task_rows.setdefault(
            task,
            {
                "task": task,
                "name": TASK_NAMES.get(task, task),
                "total": 0,
                "completed": 0,
                "hints": 0,
                "times": [],
            },
        )
        entry["total"] += 1
        if row["是否完成"].strip() == "是":
            entry["completed"] += 1
        if row["是否需要提示"].strip() == "是":
            entry["hints"] += 1
        minutes = to_int(row["用时"])
        if minutes is not None:
            entry["times"].append(minutes)

    task_summary = []
    total_tasks = 0
    completed_tasks = 0
    hint_count = 0
    for task in sorted(task_rows):
        entry = task_rows[task]
        total_tasks += entry["total"]
        completed_tasks += entry["completed"]
        hint_count += entry["hints"]
        task_summary.append(
            {
                "task": entry["task"],
                "name": entry["name"],
                "total": entry["total"],
                "completed": entry["completed"],
                "completion_rate": round(entry["completed"] / entry["total"], 4),
                "hints": entry["hints"],
                "hint_rate": round(entry["hints"] / entry["total"], 4),
                "avg_minutes": round(statistics.mean(entry["times"]), 1)
                if entry["times"]
                else None,
                "min_minutes": min(entry["times"]) if entry["times"] else None,
                "max_minutes": max(entry["times"]) if entry["times"] else None,
            }
        )

    item_stats = []
    for item in QUESTION_NAMES:
        scores = [to_int(row.get(item)) for row in questionnaires]
        scores = [score for score in scores if score is not None]
        item_stats.append(
            {
                "item": item,
                "mean": round(statistics.mean(scores), 2) if scores else None,
                "min": min(scores) if scores else None,
                "max": max(scores) if scores else None,
                "n": len(scores),
            }
        )
    all_scores = [
        score
        for row in questionnaires
        for item in QUESTION_NAMES
        for score in [to_int(row.get(item))]
        if score is not None
    ]

    feedback = [
        {
            "participant": row["参与者"].strip(),
            "valuable": row.get("最有价值的功能", "").strip(),
            "confusion": row.get("最困惑的地方", "").strip(),
            "suggestion": row.get("一句话建议", "").strip(),
        }
        for row in questionnaires
    ]

    summary = {
        "note": "2026-12-14 5 人形成性任务走查汇总；由原始 CSV 聚合生成，不是正式用户研究。",
        "source_files": [
            "期中材料/走查记录表.csv",
            "期中材料/走查可用性问卷.csv",
            "期中材料/走查清单.md",
        ],
        "participants": len(participants),
        "participant_ids": participants,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "completion_rate": round(completed_tasks / total_tasks, 4) if total_tasks else 0.0,
        "hint_count": hint_count,
        "hint_rate": round(hint_count / total_tasks, 4) if total_tasks else 0.0,
        "task_summary": task_summary,
        "questionnaire": {
            "items": item_stats,
            "overall_mean": round(statistics.mean(all_scores), 2) if all_scores else None,
            "responses": len(questionnaires),
        },
        "feedback": feedback,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已写入", OUTPUT.relative_to(ROOT))
    print(
        "参与者 {} 人，任务 {}/{} 完成，需提示 {} 次，问卷均分 {}".format(
            summary["participants"],
            summary["completed_tasks"],
            summary["total_tasks"],
            summary["hint_count"],
            summary["questionnaire"]["overall_mean"],
        )
    )


if __name__ == "__main__":
    main()
