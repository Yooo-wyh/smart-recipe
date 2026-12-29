"""稳定性检查：连续两次独立运行离线评测，比较指标、错例与逐条预测是否一致。

每次运行写入临时目录，不覆盖 results/ 下的正式结果；只把两次运行的对比结论
写入 results/stability_check.json。

用法：
    python scripts/check_stability.py
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "stability_check.json"


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _core(summary):
    return {
        "counts": summary.get("counts"),
        "metrics_by_split": summary.get("metrics_by_split"),
        "error_count_test": summary.get("error_count_test"),
    }


def _run_once(out_dir):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_nlp.py"), "--out-dir", str(out_dir)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads((Path(out_dir) / "nlp_eval_summary.json").read_text(encoding="utf-8"))
    return {
        "summary": summary,
        "errors_sha256": _sha256(Path(out_dir) / "nlp_eval_errors.json"),
        "predictions_sha256": _sha256(Path(out_dir) / "nlp_eval_predictions.csv"),
        "stdout_tail": result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "",
    }


def main():
    with tempfile.TemporaryDirectory(prefix="nlp_stability_a_") as dir_a, \
            tempfile.TemporaryDirectory(prefix="nlp_stability_b_") as dir_b:
        first = _run_once(dir_a)
        second = _run_once(dir_b)
    core_a = _core(first["summary"])
    core_b = _core(second["summary"])
    report = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "check": "连续两次独立运行 scripts/eval_nlp.py（临时输出目录），比较指标块、错例与逐条预测",
        "metrics_identical": core_a == core_b,
        "errors_identical": first["errors_sha256"] == second["errors_sha256"],
        "predictions_identical": first["predictions_sha256"] == second["predictions_sha256"],
        "errors_sha256": first["errors_sha256"],
        "predictions_sha256": first["predictions_sha256"],
        "performance_run_a_ms": {
            key: value["ms_per_call"]
            for key, value in first["summary"]["performance"].items()
        },
        "performance_run_b_ms": {
            key: value["ms_per_call"]
            for key, value in second["summary"]["performance"].items()
        },
        "note": "指标、错例与预测为确定性输出；performance 计时受机器负载影响，只作量级参考。",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("指标一致:", report["metrics_identical"])
    print("错例一致:", report["errors_identical"])
    print("预测一致:", report["predictions_identical"])
    print("已写入:", OUT.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
