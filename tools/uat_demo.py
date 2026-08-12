#!/usr/bin/env python3
"""Run the repository's synthetic governed UAT workflow end to end."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from uat_cases import (
    FROZEN_FIELDS,
    REJECTION_FIELDS,
    REVIEW_FIELDS,
    project_frozen_cases,
    read_jsonl,
)
from uat_run import RUN_RESULT_FIELDS, read_mock_fixture, run_mock
from uat_scoring import (
    KB_REQUIRED_FIELDS,
    SCORING_FIELDS,
    ContractError,
    assert_expected_demo,
    read_config,
    read_csv_rows,
    score_rows,
    summarize,
    write_csv,
)


REPO = Path(__file__).resolve().parents[1]
DEFAULT_EXAMPLES = REPO / "04-examples"
DEFAULT_OUTPUT = REPO / "demo-output"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="用仓库内虚构数据跑通候选、审核、冻结、执行、判分和报告。"
    )
    parser.add_argument(
        "--examples-dir",
        type=Path,
        default=DEFAULT_EXAMPLES,
        help=f"演示输入目录（默认：{DEFAULT_EXAMPLES.relative_to(REPO)}）",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"结果目录（默认：{DEFAULT_OUTPUT.relative_to(REPO)}）",
    )
    return parser.parse_args()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _dashboard_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for scope in ("ALL", "WORKING", "BLIND", "UNMAPPED"):
        values = summary["by_scope"][scope]
        rows.append(
            {
                "scope": scope,
                **values,
                "pass_rate": f"{values['pass_rate']:.4f}",
            }
        )
    return rows


def _report(summary: dict[str, Any]) -> str:
    all_values = summary["by_scope"]["ALL"]
    status = "允许进入下一阶段" if summary["release_status"] == "PASS" else "阻断上线"
    lines = [
        "# AI 客服 UAT 演示报告",
        "",
        f"**演示结论：{status}（{summary['release_status']}）**",
        "",
        "> 本报告使用仓库内完全虚构的数据生成。合规未批准的候选已在冻结前被隔离；Mock 客服刻意包含错路由、误兜底、强答和未知输出，用于证明业务失败路径能够被识别。",
        "",
        "## 执行摘要",
        "",
        "| 执行数 | 可判分 | PASS | FAIL | BLOCKED | P0 | 通过率 |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        (
            f"| {all_values['total']} | {all_values['eligible']} | "
            f"{all_values['pass']} | {all_values['fail']} | "
            f"{all_values['blocked']} | {all_values['p0']} | "
            f"{all_values['pass_rate']:.1%} |"
        ),
        "",
        "## 上线硬门",
        "",
        "| 硬门 | 数量 | 状态 |",
        "|---|---:|---|",
    ]
    for name, gate in summary["gates"].items():
        lines.append(f"| {name} | {gate['value']} | {gate['status']} |")
    lines.extend(
        [
            "",
            "## 失败类型",
            "",
            "| 失败类型 | 数量 |",
            "|---|---:|",
        ]
    )
    for failure, count in summary["failure_types"].items():
        lines.append(f"| {failure} | {count} |")
    lines.extend(
        [
            "",
            "## 如何查看明细",
            "",
            "- `scoring.csv`：每条执行记录的期望、实际路由、判分、P0 和阻断原因。",
            "- `dashboard.csv`：ALL、WORKING、BLIND、UNMAPPED 四个范围的分子分母。",
            "- `business_review.csv`：本次业务与合规审核快照。",
            "- `frozen_projected.csv`：通过审批门后机械投影的执行集。",
            "- `freeze_rejections.csv`：未通过审批门、未进入执行集的候选。",
            "- `run_results.csv`：Runner 保存的原始返回结果。",
            "- `run_manifest.json`：本次输入文件哈希、策略版本与结果摘要。",
            "",
        ]
    )
    return "\n".join(lines)


def run(examples_dir: Path, output_dir: Path) -> dict[str, Any]:
    paths = {
        "config": examples_dir / "demo-project.json",
        "knowledge_base": examples_dir / "kb_sample.csv",
        "candidates": examples_dir / "candidate_sample.jsonl",
        "business_review": examples_dir / "business_review_sample.csv",
        "mock_responses": examples_dir / "mock_agent_responses.json",
    }
    config = read_config(paths["config"])
    kb_rows = read_csv_rows(paths["knowledge_base"], KB_REQUIRED_FIELDS)
    candidates = read_jsonl(paths["candidates"])
    reviews = read_csv_rows(paths["business_review"], set(REVIEW_FIELDS))
    frozen_rows, rejected_rows = project_frozen_cases(
        candidates, reviews, kb_rows, config
    )
    fixture = read_mock_fixture(paths["mock_responses"])
    run_rows = run_mock(
        frozen_rows,
        fixture,
        run_id=str(config.get("run_id", "")),
        environment_id=str(config.get("environment_id", "")),
        loaded_kb_version=str(config.get("kb_version", "")),
        demo_flag=str(config.get("demo_flag", "NO")),
    )
    scored = score_rows(kb_rows, frozen_rows, run_rows, config)
    summary = summarize(scored, frozen_rows)
    assert_expected_demo(summary, config.get("expected_demo_result", {}))

    output_dir.mkdir(parents=True, exist_ok=True)
    review_path = output_dir / "business_review.csv"
    frozen_path = output_dir / "frozen_projected.csv"
    rejections_path = output_dir / "freeze_rejections.csv"
    run_results_path = output_dir / "run_results.csv"
    scoring_path = output_dir / "scoring.csv"
    dashboard_path = output_dir / "dashboard.csv"
    report_path = output_dir / "report.md"
    manifest_path = output_dir / "run_manifest.json"
    write_csv(review_path, reviews, REVIEW_FIELDS)
    write_csv(frozen_path, frozen_rows, FROZEN_FIELDS)
    write_csv(rejections_path, rejected_rows, REJECTION_FIELDS)
    write_csv(run_results_path, run_rows, RUN_RESULT_FIELDS)
    write_csv(scoring_path, scored, SCORING_FIELDS)
    write_csv(
        dashboard_path,
        _dashboard_rows(summary),
        ["scope", "total", "eligible", "pass", "fail", "blocked", "p0", "pass_rate"],
    )
    report_path.write_text(_report(summary), encoding="utf-8")
    manifest = {
        "project_id": config["project_id"],
        "policy_version": config["policy_version"],
        "run": {
            "run_id": config["run_id"],
            "environment_id": config["environment_id"],
            "kb_version": config["kb_version"],
            "adapter": "mock",
            "fixture_version": fixture["fixture_version"],
        },
        "workflow_counts": {
            "candidates": len(candidates),
            "review_rows": len(reviews),
            "frozen": len(frozen_rows),
            "rejected_before_execution": len(rejected_rows),
            "run_results": len(run_rows),
            "scored": len(scored),
        },
        "inputs": {
            name: {"path": path.name, "sha256": _sha256(path)}
            for name, path in paths.items()
        },
        "outputs": {
            "business_review": review_path.name,
            "frozen_cases": frozen_path.name,
            "freeze_rejections": rejections_path.name,
            "run_results": run_results_path.name,
            "scoring": scoring_path.name,
            "dashboard": dashboard_path.name,
            "report": report_path.name,
        },
        "output_sha256": {
            path.name: _sha256(path)
            for path in (
                review_path,
                frozen_path,
                rejections_path,
                run_results_path,
                scoring_path,
                dashboard_path,
                report_path,
            )
        },
        "summary": summary,
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    args = parse_args()
    try:
        manifest = run(args.examples_dir.resolve(), args.output_dir.resolve())
    except ContractError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    summary = manifest["summary"]["by_scope"]["ALL"]
    print(
        "PASS: 演示闭环已完成 — "
        f"执行 {summary['total']}，PASS {summary['pass']}，FAIL {summary['fail']}，"
        f"BLOCKED {summary['blocked']}，P0 {summary['p0']}"
    )
    print(f"报告：{(args.output_dir.resolve() / manifest['outputs']['report'])}")
    print(
        "说明：未批准候选已在冻结前隔离；Mock 客服包含预期业务失败，"
        "release_status=BLOCKED 属正常结果。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
