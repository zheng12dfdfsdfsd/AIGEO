"""GEO 算法评测：基线分数、优化前后对比与 PWC 黄金用例。

运行方式（在 packages/backend 下）：

    python eval/run_eval.py

产物：
- ``eval/report.json``：机器可读的评测结果（无时间戳，重复运行逐字节一致）；
- ``eval/report.md``：交付用表格。

门禁（任一不满足则退出码 1）：
- 样例数 ≥ 20，且好/中/差三组齐全；
- 好页面程序化分 ≥ 70，中页面 45-69，差页面 < 50；
- 任意样例经优化后程序化分不得下降；
- PWC 黄金用例的提及/引用/排名与相对位置权重全部符合预期；
- 同一输入重复评分结果完全一致。
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path

from app.geo.constants import RULES_VERSION, SCORING_VERSION, STUFFING_DENSITY_PERCENT
from app.geo.features import extract_features
from app.geo.markdown import parse_markdown
from app.geo.optimize import optimize_markdown
from app.geo.pwc import AnswerInput, TargetProfile, compute_visibility
from app.geo.scoring import evaluate_text

EVAL_DIR = Path(__file__).resolve().parent
SAMPLES_DIR = EVAL_DIR / "samples"
PWC_CASES = EVAL_DIR / "pwc_cases.json"
REPORT_JSON = EVAL_DIR / "report.json"
REPORT_MD = EVAL_DIR / "report.md"

GROUPS = ("good", "medium", "bad")
GOOD_MIN = 70
MEDIUM_RANGE = (45, 69)
BAD_MAX = 50
MIN_SAMPLES = 45
MIN_PER_GROUP = 15


def _group_of(name: str) -> str:
    return name.split("_", 1)[0]


def run_samples() -> list[dict]:
    rows: list[dict] = []
    for path in sorted(SAMPLES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        before = evaluate_text(text)
        again = evaluate_text(text)
        stable = before.to_dict() == again.to_dict()
        plan = optimize_markdown(text)
        features = extract_features(parse_markdown(text))
        max_density = max((item[2] for item in features.keyword_density), default=0.0)
        rows.append(
            {
                "name": path.stem,
                "group": _group_of(path.stem),
                "stable": stable,
                "programmatic_before": before.programmatic_score,
                "final_before": before.final_score,
                "grade_before": before.grade,
                "method_coverage_before": before.methods.coverage,
                "issue_count_before": len(before.issues),
                "max_keyword_density": max_density,
                "stuffing_flagged": "keyword_stuffing" in before.methods.risk_flags,
                "programmatic_after": plan.after.programmatic_score,
                "final_after": plan.after.final_score,
                "grade_after": plan.after.grade,
                "method_coverage_after": plan.after.methods.coverage,
                "delta": plan.comparison.programmatic_delta,
                "improved_rules": list(plan.comparison.improved),
                "regressed_rules": list(plan.comparison.regressed),
                "applied_artifacts": [
                    item.kind for item in plan.artifacts if item.applied
                ],
                "diff_lines": len(plan.diff.splitlines()),
            }
        )
    return rows


def summarize(rows: Iterable[dict]) -> dict:
    items = list(rows)
    summary: dict = {}
    for group in GROUPS:
        group_rows = [row for row in items if row["group"] == group]
        if not group_rows:
            continue
        count = len(group_rows)
        improved = sum(1 for row in group_rows if row["delta"] > 0)
        coverage_before = round(
            sum(row["method_coverage_before"] for row in group_rows) / count, 1
        )
        coverage_after = round(
            sum(row["method_coverage_after"] for row in group_rows) / count, 1
        )
        summary[group] = {
            "count": count,
            "programmatic_before_avg": round(
                sum(row["programmatic_before"] for row in group_rows) / count, 1
            ),
            "programmatic_after_avg": round(
                sum(row["programmatic_after"] for row in group_rows) / count, 1
            ),
            "programmatic_delta_avg": round(
                sum(row["delta"] for row in group_rows) / count, 1
            ),
            "programmatic_before_min": min(row["programmatic_before"] for row in group_rows),
            "programmatic_before_max": max(row["programmatic_before"] for row in group_rows),
            "method_coverage_before_avg": coverage_before,
            "method_coverage_after_avg": coverage_after,
            "method_coverage_delta_avg": round(coverage_after - coverage_before, 1),
            "max_keyword_density": round(
                max(row["max_keyword_density"] for row in group_rows), 2
            ),
            "stuffing_flagged": sum(1 for row in group_rows if row["stuffing_flagged"]),
            "improved_samples": improved,
            "improved_ratio": round(improved / count, 3),
            "improved_percent": round(improved / count * 100, 1),
        }
    return summary


def run_pwc() -> tuple[list[dict], bool]:
    payload = json.loads(PWC_CASES.read_text(encoding="utf-8"))
    target = TargetProfile(
        name=payload["target"]["name"],
        aliases=tuple(payload["target"].get("aliases", ())),
        domains=tuple(payload["target"].get("domains", ())),
    )
    cases = payload["cases"]
    answers = [
        AnswerInput(
            item["question"],
            item["answer"],
            tuple(item.get("citations", ())),
        )
        for item in cases
    ]
    report = compute_visibility(answers, target)
    rows: list[dict] = []
    all_passed = True
    for case, measured in zip(cases, report.questions, strict=True):
        expect = case.get("expect", {})
        checks = {
            "mentioned": measured.mention_count > 0,
            "cited": measured.cited,
        }
        passed = True
        for key, actual in checks.items():
            if key in expect and bool(expect[key]) != actual:
                passed = False
        if "citation_rank" in expect and measured.citation_rank != expect["citation_rank"]:
            passed = False
        all_passed = all_passed and passed
        rows.append(
            {
                "id": case["id"],
                "mentioned": measured.mention_count > 0,
                "mention_count": measured.mention_count,
                "cited": measured.cited,
                "citation_rank": measured.citation_rank,
                "first_mention_ratio": measured.first_mention_ratio,
                "pwc": measured.pwc,
                "visibility_share": measured.visibility_share,
                "passed": passed,
            }
        )

    ordering = payload.get("ordering", {})
    by_id = {row["id"]: row for row in rows}
    higher = ordering.get("higher_pwc")
    lower = ordering.get("lower_pwc")
    if higher in by_id and lower in by_id:
        ordering_ok = by_id[higher]["pwc"] > by_id[lower]["pwc"]
        all_passed = all_passed and ordering_ok
        for row in rows:
            if row["id"] == higher:
                row["ordering_check"] = f"pwc > {lower}"
                row["ordering_passed"] = ordering_ok
    return rows, all_passed


def _check_gates(rows: list[dict], groups: dict, pwc_ok: bool) -> list[str]:
    failures: list[str] = []
    if len(rows) < MIN_SAMPLES:
        failures.append(f"样例数 {len(rows)} < {MIN_SAMPLES}")
    for group in GROUPS:
        if group not in groups:
            failures.append(f"缺少分组 {group}")
        elif groups[group]["count"] < MIN_PER_GROUP:
            failures.append(
                f"分组 {group} 样例数 {groups[group]['count']} < {MIN_PER_GROUP}"
            )
    for row in rows:
        if row["group"] == "good" and row["programmatic_before"] < GOOD_MIN:
            failures.append(f"{row['name']} 好页面基线 {row['programmatic_before']} < {GOOD_MIN}")
        if row["group"] == "medium" and not (
            MEDIUM_RANGE[0] <= row["programmatic_before"] <= MEDIUM_RANGE[1]
        ):
            failures.append(
                f"{row['name']} 中页面基线 {row['programmatic_before']} 不在 {MEDIUM_RANGE}"
            )
        if row["group"] == "bad" and row["programmatic_before"] >= BAD_MAX:
            failures.append(f"{row['name']} 差页面基线 {row['programmatic_before']} ≥ {BAD_MAX}")
        if row["delta"] < 0:
            failures.append(f"{row['name']} 优化后分数下降 {row['delta']}")
        if not row["stable"]:
            failures.append(f"{row['name']} 重复评分不稳定")
    good_stuffed = [
        row["name"]
        for row in rows
        if row["group"] == "good" and row["stuffing_flagged"]
    ]
    if good_stuffed:
        failures.append(f"好页面被误判为关键词堆砌：{', '.join(good_stuffed)}")
    if not any(row["group"] == "bad" and row["stuffing_flagged"] for row in rows):
        failures.append("关键词堆砌检测未命中任何差页面样例")
    if not pwc_ok:
        failures.append("PWC 黄金用例未全部通过")
    return failures


def _markdown(payload: dict) -> str:
    lines = [
        "# GEO 算法评测报告",
        "",
        f"- 规则版本：`{payload['rules_version']}`；算法版本：`{payload['scoring_version']}`",
        f"- 样例数：{payload['sample_count']}"
        f"（good {payload['groups'].get('good', {}).get('count', 0)}"
        f" / medium {payload['groups'].get('medium', {}).get('count', 0)}"
        f" / bad {payload['groups'].get('bad', {}).get('count', 0)}）",
        "- 指标口径：`programmatic_score` = README §5.3（上限 87）；"
        "`method_coverage` = README §2 九种方法按增益加权（仅诊断，不进最终分）。",
        "",
        "## 分组基线",
        "",
        "| 分组 | 数量 | 基线均值 | 基线区间 | 优化后均值 | 优化Δ均值 | "
        "方法覆盖度(前→后) | 覆盖度Δ | 提升条数占比 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for group in GROUPS:
        item = payload["groups"].get(group)
        if not item:
            continue
        lines.append(
            f"| {group} | {item['count']} | {item['programmatic_before_avg']} | "
            f"{item['programmatic_before_min']}-{item['programmatic_before_max']} | "
            f"{item['programmatic_after_avg']} | {item['programmatic_delta_avg']:+} | "
            f"{item['method_coverage_before_avg']} → {item['method_coverage_after_avg']} | "
            f"{item['method_coverage_delta_avg']:+} | "
            f"{item['improved_samples']}/{item['count']} "
            f"({item['improved_percent']}%) |"
        )
    lines.extend(
        [
            "",
            "## 关键词堆砌阈值校准",
            "",
            f"判定阈值：2-gram 密度 ≥ {STUFFING_DENSITY_PERCENT}%（见 `constants.py`）。",
            "",
            "| 分组 | 组内最大密度(%) | 触发堆砌样例数 |",
            "| --- | --- | --- |",
        ]
    )
    for group in GROUPS:
        item = payload["groups"].get(group)
        if not item:
            continue
        lines.append(
            f"| {group} | {item['max_keyword_density']} | "
            f"{item['stuffing_flagged']}/{item['count']} |"
        )
    lines.extend(
        [
            "",
            "## 逐样例结果",
            "",
            "| 样例 | 分组 | 基线 | 优化后 | Δ | 等级 | 方法覆盖度 | 命中规则 | 产物 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in payload["samples"]:
        improved = "、".join(row["improved_rules"]) or "-"
        artifacts = "、".join(row["applied_artifacts"]) or "-"
        lines.append(
            f"| {row['name']} | {row['group']} | {row['programmatic_before']} | "
            f"{row['programmatic_after']} | +{row['delta']} | "
            f"{row['grade_before']}→{row['grade_after']} | "
            f"{row['method_coverage_before']}→{row['method_coverage_after']} | "
            f"{improved} | {artifacts} |"
        )
    lines.extend(
        [
            "",
            "## PWC 黄金用例",
            "",
            "| 用例 | 提及 | 引用 | 引用排名 | 首次提及位置 | PWC | 可见度份额 | 通过 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in payload["pwc"]["cases"]:
        lines.append(
            f"| {row['id']} | {row['mentioned']} | {row['cited']} | "
            f"{row['citation_rank'] if row['citation_rank'] is not None else '-'} | "
            f"{row['first_mention_ratio'] if row['first_mention_ratio'] is not None else '-'} | "
            f"{row['pwc']} | {row['visibility_share']} | {'PASS' if row['passed'] else 'FAIL'} |"
        )
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "1. 基线只统计程序化分（README §5.3）；无 AI Key 时最终分等于程序化分，权重 1.0/0.0。",
            "2. 优化器只做抽取式改写：首段拆分、分句转列表、FAQ 取原文首句、"
            "已有外链重组为参考来源、已有数字摘录为关键数据、已有引语补「原文写道」归属，"
            "并生成 JSON-LD/llms.txt 草稿；不新增来源、不改数值、不虚构说话人。",
            "3. 差页面（<50）先补「内容要点」结构与 FAQ，再做方法增强；"
            "好页面（≥80）只做不损分的补强，且整页复评分不得下降（下降则整体回滚）。",
            "4. 差页面基线最低 40 分，因为 README §5.3 的基准分是 40，"
            "D 级（<40）在现有口径下不可达。",
            "5. 方法覆盖度按 README §2 报道增益（中值）加权，仅用于诊断与改写排序，不进入最终分。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    if not SAMPLES_DIR.is_dir():
        print(f"缺少样例目录：{SAMPLES_DIR}", file=sys.stderr)
        return 1
    rows = run_samples()
    groups = summarize(rows)
    pwc_rows, pwc_ok = run_pwc()
    failures = _check_gates(rows, groups, pwc_ok)

    payload = {
        "rules_version": RULES_VERSION,
        "scoring_version": SCORING_VERSION,
        "sample_count": len(rows),
        "groups": groups,
        "samples": rows,
        "pwc": {"cases": pwc_rows, "all_passed": pwc_ok},
        "gates": {"passed": not failures, "failures": failures},
    }
    REPORT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    REPORT_MD.write_text(_markdown(payload), encoding="utf-8")

    for group in GROUPS:
        item = groups.get(group)
        if item:
            print(
                f"{group:6s} n={item['count']:2d} "
                f"before_avg={item['programmatic_before_avg']:5.1f} "
                f"after_avg={item['programmatic_after_avg']:5.1f} "
                f"coverage {item['method_coverage_before_avg']:.1f}"
                f"→{item['method_coverage_after_avg']:.1f}"
            )
    print(f"PWC cases: {sum(1 for row in pwc_rows if row['passed'])}/{len(pwc_rows)} passed")
    if failures:
        print("GATE FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("GATE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
