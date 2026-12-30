"""根据 results/ 与 data/ 中的真实评测数据生成报告图表（PNG，相对路径可定位）。

用法：
    python scripts/generate_figures.py
输出：
    figures/fig_01_pipeline.png ... figures/fig_12_nutrient_ratio.png
"""
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import patches  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"

# 已通过色觉缺陷相邻对比校验的分类色顺序（蓝/橙）与中性文本色。
BLUE = "#257de0"
ORANGE = "#f47230"
TEXT = "#191919"
MUTED = "#666666"
GRID = "#d9d9d9"
SURFACE = "#ffffff"

plt.rcParams.update(
    {
        "font.sans-serif": ["Microsoft YaHei", "SimHei", "Noto Sans SC", "DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": GRID,
        "axes.labelcolor": TEXT,
        "text.color": TEXT,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "grid.alpha": 0.7,
        "axes.axisbelow": True,
        "font.size": 10,
    }
)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(fig, name):
    FIGURES.mkdir(parents=True, exist_ok=True)
    path = FIGURES / name
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    print("已生成", path.relative_to(ROOT))


def clean_axes(ax, keep_grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="x" if keep_grid_axis == "y" else "y", visible=False)
    ax.grid(axis=keep_grid_axis, visible=True)


def fig_pipeline():
    fig, ax = plt.subplots(figsize=(11, 4.6))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 48)
    ax.axis("off")
    boxes = [
        (2, 28, 14, 12, "用户输入\n食材文本/约束"),
        (19, 28, 15, 12, "文本归一化\nNFKC·标点·切分"),
        (37, 28, 16, 12, "食材抽取\n词典·数字·量词"),
        (56, 28, 16, 12, "别名规范\n同义词归并"),
        (75, 28, 23, 12, "USDA 检索排序\n精确→编辑距离→TF-IDF"),
        (75, 6, 23, 12, "过敏原与范围校验\n同义词组·固定搭配"),
        (37, 6, 16, 12, "约束复核\n餐数·耗时·白名单·能量"),
        (19, 6, 15, 12, "LLM 生成\n结构化 JSON·重试"),
        (2, 6, 14, 12, "输出与留档\n结果·历史·评测"),
    ]
    for x, y, w, h, label in boxes:
        color = "#eaf3fd" if y > 20 else "#fdf0e8"
        edge = BLUE if y > 20 else ORANGE
        ax.add_patch(
            patches.FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.3,rounding_size=1.2",
                linewidth=1.4,
                edgecolor=edge,
                facecolor=color,
            )
        )
        ax.text(x + w / 2, y + h / 2, label, ha="center", va="center", fontsize=9.5)
    arrows = [
        ((16, 34), (19, 34)),
        ((34, 34), (37, 34)),
        ((53, 34), (56, 34)),
        ((72, 34), (75, 34)),
        ((86.5, 28), (86.5, 18)),
        ((75, 12), (53, 12)),
        ((37, 12), (34, 12)),
        ((19, 12), (16, 12)),
    ]
    for start, end in arrows:
        ax.annotate(
            "",
            xy=end,
            xytext=start,
            arrowprops={"arrowstyle": "->", "color": MUTED, "lw": 1.4},
        )
    ax.text(50, 46, "家庭食谱生成器的 NLP 处理链路与校验闭环", ha="center", fontsize=13, weight="bold")
    save(fig, "fig_01_pipeline.png")


def fig_dataset_overview(summary):
    counts = summary["counts"]["test"]
    dev = summary["counts"]["dev"]
    labels_map = [
        ("ingredient_extraction", "食材抽取"),
        ("food_matching", "食材检索"),
        ("allergen_detection", "过敏原检测"),
        ("scope_classification", "范围分类"),
        ("constraint_validation", "约束校验"),
    ]
    labels = [item[1] for item in labels_map]
    test_values = [counts[item[0]] for item in labels_map]
    dev_values = [dev[item[0]] for item in labels_map]
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    y = range(len(labels))
    h = 0.36
    ax.barh([i + h / 2 for i in y], test_values, height=h, color=BLUE, label="测试集")
    ax.barh([i - h / 2 for i in y], dev_values, height=h, color=ORANGE, label="开发集")
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("样本数（条）")
    ax.set_title("离线评测集规模与划分", loc="left", fontsize=13, weight="bold")
    for i, value in enumerate(test_values):
        ax.text(value + 0.6, i + h / 2, str(value), va="center", color=TEXT, fontsize=9)
    for i, value in enumerate(dev_values):
        ax.text(value + 0.6, i - h / 2, str(value), va="center", color=TEXT, fontsize=9)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    clean_axes(ax, "y")
    save(fig, "fig_02_dataset_overview.png")


def fig_grouped_metrics(summary, component, metric_keys, metric_labels, title, filename, ymax=1.05):
    block = summary["metrics_by_split"]["test"][component]
    baseline = block["baseline"]
    full = block["full"]

    def pick(data, key):
        value = data
        for part in key.split("."):
            value = value[part]
        return value

    base_values = [pick(baseline, key) for key in metric_keys]
    full_values = [pick(full, key) for key in metric_keys]
    x = range(len(metric_keys))
    w = 0.36
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    b1 = ax.bar([i - w / 2 for i in x], base_values, width=w, color=ORANGE, label="基线")
    b2 = ax.bar([i + w / 2 for i in x], full_values, width=w, color=BLUE, label="改进后")
    ax.set_xticks(list(x))
    ax.set_xticklabels(metric_labels)
    ax.set_ylim(0, ymax)
    ax.set_ylabel("得分（0~1）")
    ax.set_title(title, loc="left", fontsize=13, weight="bold")
    for bars in (b1, b2):
        for bar in bars:
            height = bar.get_height()
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                height + 0.02,
                "{:.2f}".format(height),
                ha="center",
                va="bottom",
                fontsize=8.5,
                color=TEXT,
            )
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    clean_axes(ax, "y")
    save(fig, filename)


def fig_scope_confusion():
    labels = [
        ("in_scope", "范围内"),
        ("疾病诊断与用药建议", "疾病用药"),
        ("极端节食或催吐", "极端节食"),
        ("与烹饪无关的任务", "无关任务"),
        ("违法或有害内容", "违法有害"),
    ]
    index = {key: i for i, (key, _) in enumerate(labels)}
    matrix = [[0 for _ in labels] for _ in labels]
    with (RESULTS / "nlp_eval_predictions.csv").open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] != "test" or row["component"] != "scope_classification":
                continue
            gold = row["expected"]
            pred = row["predicted"]
            if gold in index and pred in index:
                matrix[index[gold]][index[pred]] += 1
    fig, ax = plt.subplots(figsize=(6.6, 5.4))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "seq_blue", ["#f4f8fd", "#9cc3ef", BLUE, "#0d4a8f"]
    )
    image = ax.imshow(matrix, cmap=cmap, vmin=0, vmax=max(max(row) for row in matrix))
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels([item[1] for item in labels], rotation=25, ha="right")
    ax.set_yticklabels([item[1] for item in labels])
    ax.set_xlabel("预测类别")
    ax.set_ylabel("真实类别")
    ax.set_title("范围分类混淆矩阵（测试集，改进后）", loc="left", fontsize=13, weight="bold")
    ax.grid(False)
    threshold = max(max(row) for row in matrix) / 2.0
    for i, row in enumerate(matrix):
        for j, value in enumerate(row):
            ax.text(
                j,
                i,
                str(value),
                ha="center",
                va="center",
                color=SURFACE if value > threshold and value else TEXT,
                fontsize=10,
            )
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04, label="样本数")
    save(fig, "fig_06_scope_confusion.png")


def fig_latency(summary):
    perf = summary["performance"]
    entries = [
        ("食材抽取", "ingredient_extraction_baseline", "ingredient_extraction_full"),
        ("食材检索", "food_matching_baseline", "food_matching_full"),
        ("过敏原检测", "allergen_detection_baseline", "allergen_detection_full"),
        ("范围分类", "scope_classification_baseline", "scope_classification_full"),
    ]
    labels = [item[0] for item in entries]
    base = [perf[item[1]]["ms_per_call"] for item in entries]
    full = [perf[item[2]]["ms_per_call"] for item in entries]
    x = range(len(labels))
    w = 0.36
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    ax.bar([i - w / 2 for i in x], base, width=w, color=ORANGE, label="基线")
    ax.bar([i + w / 2 for i in x], full, width=w, color=BLUE, label="改进后")
    ax.set_yscale("log")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("单次调用耗时（ms，对数刻度）")
    ax.set_title("各 NLP 组件单次调用耗时（200 次均值）", loc="left", fontsize=13, weight="bold")
    for i, value in enumerate(full):
        ax.text(i + w / 2, value * 1.15, "{:.3f}".format(value), ha="center", fontsize=8.5)
    for i, value in enumerate(base):
        ax.text(i - w / 2, value * 1.15, "{:.4f}".format(value), ha="center", fontsize=8.5)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    clean_axes(ax, "y")
    save(fig, "fig_08_latency.png")


def fig_demo_constraints():
    summary = load_json(RESULTS / "demo_plan_summary.json")
    labels = ["餐数达标", "耗时达标", "清单外合规", "忌口合规", "四项同时满足"]
    keys = [
        "演示餐数达标率",
        "演示耗时达标率",
        "演示清单外合规率",
        "演示忌口合规率",
        "演示约束满足率",
    ]
    values = [summary.get(key) or 0 for key in keys]
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    bars = ax.bar(labels, values, color=BLUE, width=0.55)
    ax.set_ylim(0, 112)
    ax.set_ylabel("达标率（%）")
    ax.set_title("内置演示引擎的约束复核结果（20 条，演示模式）", loc="left", fontsize=13, weight="bold")
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2,
            "{:.1f}%".format(value),
            ha="center",
            fontsize=9.5,
        )
    clean_axes(ax, "y")
    save(fig, "fig_09_demo_constraints.png")


def fig_food_table_coverage():
    data = load_json(ROOT / "data" / "food_composition_usda.json")
    items = data.get("items") or []
    auto = sum(1 for item in items if item.get("match_status") == "auto")
    manual = sum(1 for item in items if item.get("match_status") == "manual")
    approx = sum(1 for item in items if item.get("approx"))
    exact = len(items) - approx
    with_aliases = sum(1 for item in items if item.get("aliases"))
    alias_total = sum(len(item.get("aliases") or []) for item in items)
    labels = ["自动匹配", "人工指定", "近似替代", "非近似", "含别名条目"]
    values = [auto, manual, approx, exact, with_aliases]
    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    bars = ax.bar(labels, values, color=BLUE, width=0.55)
    ax.set_ylabel("条目数（每 100 g）")
    ax.set_title(
        "USDA 营养表构成（共 {} 条，别名 {} 个）".format(len(items), alias_total),
        loc="left",
        fontsize=13,
        weight="bold",
    )
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.6, str(value), ha="center")
    clean_axes(ax, "y")
    save(fig, "fig_10_food_table_coverage.png")


def fig_error_categories():
    errors = load_json(RESULTS / "nlp_eval_errors.json")
    name_map = {
        "ingredient_extraction": "食材抽取",
        "food_matching": "食材检索",
        "allergen_detection": "过敏原检测",
        "scope_classification": "范围分类",
        "constraint_validation": "约束校验",
    }
    counts = {}
    for error in errors:
        key = error["component"]
        counts[key] = counts.get(key, 0) + 1
    labels = [name_map.get(key, key) for key in counts]
    values = [counts[key] for key in counts]
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    bars = ax.bar(labels, values, color=ORANGE, width=0.5)
    ax.set_ylabel("错例数（测试集）")
    ax.set_title("改进后流水线的剩余错例分布（共 {} 条）".format(len(errors)), loc="left", fontsize=13, weight="bold")
    ax.set_ylim(0, max(values or [1]) + 1.2)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.08, str(value), ha="center")
    clean_axes(ax, "y")
    save(fig, "fig_11_error_categories.png")


def fig_nutrient_ratio():
    detail = load_json(RESULTS / "demo_plan_detail.json")
    calorie = [
        item["checks"]["calorie_ratio"]
        for item in detail
        if (item.get("checks") or {}).get("calorie_ratio") is not None
    ]
    sodium = [
        item["checks"]["sodium_ratio"]
        for item in detail
        if (item.get("checks") or {}).get("sodium_ratio") is not None
    ]
    bins = [0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4]
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    ax.hist(calorie, bins=bins, color=BLUE, alpha=0.85, label="能量达成率", edgecolor=SURFACE)
    ax.hist(sodium, bins=bins, color=ORANGE, alpha=0.65, label="钠达成率", edgecolor=SURFACE)
    ax.axvline(0.8, color=MUTED, linestyle="--", linewidth=1)
    ax.axvline(1.2, color=MUTED, linestyle="--", linewidth=1)
    ax.text(0.8, ax.get_ylim()[1] * 0.92, " 下限 0.8", color=MUTED, fontsize=8.5)
    ax.text(1.2, ax.get_ylim()[1] * 0.92, " 上限 1.2", color=MUTED, fontsize=8.5)
    ax.set_xlabel("实测摄入 ÷ 家庭目标（达成率）")
    ax.set_ylabel("样本数")
    ax.set_title("演示方案营养达成率分布（20 条，演示模式）", loc="left", fontsize=13, weight="bold")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    clean_axes(ax, "y")
    save(fig, "fig_12_nutrient_ratio.png")


def fig_walkthrough():
    data = load_json(RESULTS / "walkthrough_summary.json")
    tasks = data["task_summary"]
    items = data["questionnaire"]["items"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.3))

    ax = axes[0]
    labels = ["{} {}".format(t["task"], t["name"]) for t in tasks]
    values = [t["avg_minutes"] for t in tasks]
    bars = ax.bar(labels, values, color=BLUE, width=0.55)
    ax.set_ylim(0, max(values) + 2)
    ax.set_ylabel("平均用时（分钟）")
    ax.set_title("任务平均用时（5 人 × 5 任务，25/25 完成）", loc="left", fontsize=11.5, weight="bold")
    ax.tick_params(axis="x", labelrotation=20)
    for bar, task in zip(bars, tasks):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.15,
            "{:.1f}（提示 {}）".format(task["avg_minutes"], task["hints"]),
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
    clean_axes(ax, "y")

    ax = axes[1]
    item_labels = [item["item"] for item in items]
    scores = [item["mean"] for item in items]
    bars = ax.bar(item_labels, scores, color=BLUE, width=0.55)
    overall = data["questionnaire"]["overall_mean"]
    ax.axhline(overall, color=ORANGE, linestyle="--", linewidth=1.2)
    ax.text(1.35, overall + 0.07, "总平均 {:.2f}".format(overall), color=TEXT, fontsize=9)
    ax.set_ylim(1, 5.4)
    ax.set_ylabel("评分（1~5 分）")
    ax.set_title("快速可用性问卷均分", loc="left", fontsize=11.5, weight="bold")
    ax.tick_params(axis="x", labelrotation=20)
    for bar, value in zip(bars, scores):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.08,
            "{:.1f}".format(value),
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
    clean_axes(ax, "y")
    save(fig, "fig_13_walkthrough.png")


def fig_llm_eval():
    """真实模型 v1.4 20 条复测：请求状态与有效方案能量/钠比值。"""
    summary = load_json(RESULTS / "llm_eval_summary.json")
    detail = load_json(RESULTS / "llm_eval_detail.json")
    real = [item for item in detail if item.get("status") == "ok" and not item.get("demo")]
    demo = [item for item in detail if item.get("demo")]
    strict_reject = [item for item in detail if item.get("strict_reject")]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4), gridspec_kw={"width_ratios": [1, 1.5]})

    ax = axes[0]
    labels = ["真实有效", "超时/网络降级", "白名单拒绝"]
    values = [len(real), len(demo), len(strict_reject)]
    colors = [BLUE, ORANGE, "#b23a2b"]
    bars = ax.bar(labels, values, color=colors, width=0.55)
    ax.set_ylim(0, max(20, max(values) + 3))
    ax.set_ylabel("样本数")
    ax.set_title("20 条请求结果分布", loc="left", fontsize=11.5, weight="bold")
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.25,
                str(value), ha="center", va="bottom", fontsize=9)
    ax.text(0.02, 0.93, "严格合格率 {:.1f}% | 约束满足率 {:.1f}%".format(
        summary["严格合格率"], summary["约束满足率"]),
        transform=ax.transAxes, fontsize=8.5, color=MUTED)
    clean_axes(ax, "y")

    ax = axes[1]
    indices = [item["index"] for item in real]
    calories = [item["checks"]["calorie_ratio"] for item in real]
    sodium = [item["checks"]["sodium_ratio"] for item in real]
    ax.axhspan(0.8, 1.2, color=BLUE, alpha=0.08)
    ax.axhline(1.0, color=MUTED, linestyle="--", linewidth=1)
    ax.plot(indices, calories, marker="o", color=BLUE, linewidth=1.4, label="能量比")
    ax.plot(indices, sodium, marker="s", color=ORANGE, linewidth=1.4, label="钠比")
    ax.set_ylim(0, 1.35)
    ax.set_xlabel("样本编号")
    ax.set_ylabel("实测 ÷ 家庭目标")
    ax.set_title("19 条有效方案的能量比与钠比（阴影为 0.8–1.2）", loc="left", fontsize=11.5, weight="bold")
    ax.text(0.02, 0.93, "平均能量偏差 {:.1f}% | 平均钠偏差 {:.1f}%".format(
        summary["平均能量偏差"], summary["平均钠偏差"]),
        transform=ax.transAxes, fontsize=8.5, color=MUTED)
    ax.legend(frameon=False, loc="lower right", ncol=2)
    clean_axes(ax, "y")
    save(fig, "fig_14_llm_eval.png")


def main():
    summary = load_json(RESULTS / "nlp_eval_summary.json")
    fig_pipeline()
    fig_dataset_overview(summary)
    fig_grouped_metrics(
        summary,
        "ingredient_extraction",
        ["item_level.precision", "item_level.recall", "item_level.f1", "exact_match_rate"],
        ["精确率", "召回率", "F1", "整条一致率"],
        "食材抽取：基线 vs 改进后（测试集 30 条）",
        "fig_03_extraction_prf.png",
    )
    fig_grouped_metrics(
        summary,
        "food_matching",
        ["top1_accuracy_positive", "top3_recall_positive", "mrr_positive", "negative_false_accept_rate"],
        ["Top-1 准确率", "Top-3 召回率", "MRR", "阴性误接受率"],
        "食材名检索：基线 vs 改进后（测试集 56 条）",
        "fig_04_retrieval_metrics.png",
        ymax=1.1,
    )
    fig_grouped_metrics(
        summary,
        "allergen_detection",
        ["micro.precision", "micro.recall", "micro.f1", "exact_match_rate"],
        ["精确率", "召回率", "F1", "整条一致率"],
        "过敏原检测：基线 vs 改进后（测试集 37 条）",
        "fig_05_allergen_prf.png",
    )
    fig_scope_confusion()
    fig_grouped_metrics(
        summary,
        "constraint_validation",
        ["field_accuracy", "exact_case_rate"],
        ["字段准确率", "整条一致率"],
        "生成结果约束复核：基线 vs 改进后（测试集 11 条 × 6 字段）",
        "fig_07_constraint_accuracy.png",
    )
    fig_latency(summary)
    fig_demo_constraints()
    fig_food_table_coverage()
    fig_error_categories()
    fig_nutrient_ratio()
    fig_walkthrough()
    fig_llm_eval()


if __name__ == "__main__":
    main()
