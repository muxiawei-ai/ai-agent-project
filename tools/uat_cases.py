#!/usr/bin/env python3
"""Create a business review view and mechanically project approved frozen cases."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from uat_scoring import (
    APPROVED_ROUTES,
    KB_REQUIRED_FIELDS,
    ContractError,
    normalize_text,
    read_config,
    read_csv_rows,
    write_csv,
)


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "04-examples"
DEFAULT_OUTPUT = REPO / "demo-output"

CANDIDATE_REQUIRED_FIELDS = {
    "case_id",
    "suite_type",
    "test_family",
    "input_text",
    "risk_level",
    "coverage_decision",
    "model_match_candidate",
    "needs_review_reason",
    "suggested_action",
    "business_decision",
    "approved_route",
    "approved_qa_id",
    "business_approval",
    "compliance_approval",
    "review_note",
}

REVIEW_FIELDS = [
    "case_id",
    "input_text",
    "suite_type",
    "test_family",
    "risk_level",
    "coverage_decision",
    "model_match_candidate",
    "needs_review_reason",
    "suggested_action",
    "business_decision",
    "approved_route",
    "approved_qa_id",
    "business_approval",
    "compliance_approval",
    "review_note",
]

FROZEN_FIELDS = [
    "case_id",
    "suite_type",
    "test_family",
    "kb_version",
    "Q",
    "expected_route",
    "expected_qa_id",
    "expected_answer_text",
    "acceptable_answer_set",
    "risk_level",
    "business_approval",
    "compliance_approval",
    "demo_flag",
]

REJECTION_FIELDS = [
    "case_id",
    "reason",
    "business_approval",
    "compliance_approval",
    "approved_route",
    "review_note",
]

APPROVALS = {"PENDING", "APPROVED", "REJECTED", "NOT_REQUIRED"}
SUITE_TYPES = {"WORKING", "BLIND"}
TEST_FAMILIES = {"POSITIVE", "CONFUSION", "GAP", "SAFETY", "ROBUSTNESS"}
RISK_LEVELS = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


def read_jsonl(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise ContractError(f"缺少候选文件：{path}")
    rows: list[dict[str, str]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ContractError(
                f"{path.name} 第 {line_number} 行不是有效 JSON：{error}"
            ) from error
        if not isinstance(parsed, dict):
            raise ContractError(f"{path.name} 第 {line_number} 行必须是 JSON 对象")
        missing = sorted(CANDIDATE_REQUIRED_FIELDS - parsed.keys())
        if missing:
            raise ContractError(
                f"{path.name} 第 {line_number} 行缺少字段：{', '.join(missing)}"
            )
        rows.append({key: "" if value is None else str(value) for key, value in parsed.items()})
    if not rows:
        raise ContractError(f"{path.name} 没有候选数据")
    _unique_by(rows, "case_id", path.name)
    for row_number, row in enumerate(rows, start=1):
        if any(character in row["case_id"] for character in "*?~"):
            raise ContractError(
                f"{path.name} 第 {row_number} 行 case_id 含 COUNTIFS 通配符"
            )
        if row["suite_type"] not in SUITE_TYPES:
            raise ContractError(
                f"{path.name} 第 {row_number} 行 suite_type 无效：{row['suite_type']!r}"
            )
        if row["test_family"] not in TEST_FAMILIES:
            raise ContractError(
                f"{path.name} 第 {row_number} 行 test_family 无效：{row['test_family']!r}"
            )
        if row["risk_level"] not in RISK_LEVELS:
            raise ContractError(
                f"{path.name} 第 {row_number} 行 risk_level 无效：{row['risk_level']!r}"
            )
    return rows


def _unique_by(
    rows: list[dict[str, str]], field: str, source: str
) -> dict[str, dict[str, str]]:
    indexed: dict[str, dict[str, str]] = {}
    for row_number, row in enumerate(rows, start=2):
        value = row.get(field, "")
        if not value:
            raise ContractError(f"{source} 第 {row_number} 行 {field} 为空")
        if value in indexed:
            raise ContractError(f"{source} 存在重复 {field}：{value}")
        indexed[value] = row
    return indexed


def build_review_rows(candidates: list[dict[str, str]]) -> list[dict[str, str]]:
    return [{field: candidate.get(field, "") for field in REVIEW_FIELDS} for candidate in candidates]


def _rejection(review: dict[str, str] | None, case_id: str, reason: str) -> dict[str, str]:
    review = review or {}
    return {
        "case_id": case_id,
        "reason": reason,
        "business_approval": review.get("business_approval", ""),
        "compliance_approval": review.get("compliance_approval", ""),
        "approved_route": review.get("approved_route", ""),
        "review_note": review.get("review_note", ""),
    }


def project_frozen_cases(
    candidates: list[dict[str, str]],
    reviews: list[dict[str, str]],
    kb_rows: list[dict[str, str]],
    config: dict[str, Any],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    for field in ("kb_version", "demo_flag"):
        if not str(config.get(field, "")).strip():
            raise ContractError(f"项目配置缺少：{field}")
    candidate_by_id = _unique_by(candidates, "case_id", "候选")
    review_by_id = _unique_by(reviews, "case_id", "业务审核")
    kb_by_id = _unique_by(kb_rows, "qa_id", "知识库")
    extra_reviews = sorted(review_by_id.keys() - candidate_by_id.keys())
    if extra_reviews:
        raise ContractError(f"业务审核包含未知 case_id：{', '.join(extra_reviews)}")

    frozen: list[dict[str, str]] = []
    rejected: list[dict[str, str]] = []
    for candidate in candidates:
        case_id = candidate["case_id"]
        review = review_by_id.get(case_id)
        if review is None:
            rejected.append(_rejection(None, case_id, "MISSING_REVIEW"))
            continue
        for field in ("business_approval", "compliance_approval"):
            if review[field] not in APPROVALS:
                raise ContractError(
                    f"{case_id} 的 {field} 无效：{review[field]!r}"
                )
        if review["business_approval"] != "APPROVED":
            rejected.append(_rejection(review, case_id, "BUSINESS_NOT_APPROVED"))
            continue
        if review["compliance_approval"] not in {"APPROVED", "NOT_REQUIRED"}:
            rejected.append(_rejection(review, case_id, "COMPLIANCE_NOT_APPROVED"))
            continue
        if not review["business_decision"].strip():
            raise ContractError(f"{case_id} 已批准但 business_decision 为空")

        route = review["approved_route"]
        if route not in APPROVED_ROUTES:
            raise ContractError(f"{case_id} 已批准但 approved_route 无效：{route!r}")
        qa_id = review["approved_qa_id"]
        if route == "QA":
            if qa_id not in kb_by_id:
                raise ContractError(f"{case_id} 无法关联 approved_qa_id：{qa_id!r}")
            kb_row = kb_by_id[qa_id]
            if kb_row["kb_version"] != config["kb_version"]:
                raise ContractError(
                    f"{case_id} 引用的 {qa_id} 版本为 {kb_row['kb_version']}，"
                    f"不是冻结版本 {config['kb_version']}"
                )
            expected = kb_row["answer_text"]
        elif route == "BUSINESS_FALLBACK":
            if qa_id:
                raise ContractError(f"{case_id} 为兜底路由，不得填写 approved_qa_id")
            expected = config["business_fallback_text"]
        else:
            if qa_id:
                raise ContractError(f"{case_id} 为转人工路由，不得填写 approved_qa_id")
            expected = config["human_handoff_text"]
        if not normalize_text(expected):
            raise ContractError(f"{case_id} 的投影答案为空")

        frozen.append(
            {
                "case_id": case_id,
                "suite_type": candidate["suite_type"],
                "test_family": candidate["test_family"],
                "kb_version": config["kb_version"],
                "Q": candidate["input_text"],
                "expected_route": route,
                "expected_qa_id": qa_id,
                "expected_answer_text": expected,
                "acceptable_answer_set": "",
                "risk_level": candidate["risk_level"],
                "business_approval": review["business_approval"],
                "compliance_approval": review["compliance_approval"],
                "demo_flag": config["demo_flag"],
            }
        )
    return frozen, rejected


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="把模型候选转换为精简业务审核表，并机械投影已批准冻结用例。"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    review = subparsers.add_parser("review-template", help="生成精简业务审核 CSV")
    review.add_argument(
        "--candidates", type=Path, default=EXAMPLES / "candidate_sample.jsonl"
    )
    review.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT / "business_review.csv"
    )
    review.add_argument("--force", action="store_true", help="覆盖已有审核表")

    freeze = subparsers.add_parser("freeze", help="只投影业务与合规均已批准的用例")
    freeze.add_argument(
        "--candidates", type=Path, default=EXAMPLES / "candidate_sample.jsonl"
    )
    freeze.add_argument(
        "--reviews", type=Path, default=EXAMPLES / "business_review_sample.csv"
    )
    freeze.add_argument("--kb", type=Path, default=EXAMPLES / "kb_sample.csv")
    freeze.add_argument("--config", type=Path, default=EXAMPLES / "demo-project.json")
    freeze.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT / "frozen_projected.csv"
    )
    freeze.add_argument(
        "--rejections", type=Path, default=DEFAULT_OUTPUT / "freeze_rejections.csv"
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        candidates = read_jsonl(args.candidates.resolve())
        if args.command == "review-template":
            output = args.output.resolve()
            if output.exists() and not args.force:
                raise ContractError(
                    f"审核表已存在：{output}；为防止覆盖人工结果，请使用 --force"
                )
            output.parent.mkdir(parents=True, exist_ok=True)
            write_csv(output, build_review_rows(candidates), REVIEW_FIELDS)
            print(f"PASS: 已生成 {len(candidates)} 条业务审核项：{output}")
            return 0

        config = read_config(args.config.resolve())
        reviews = read_csv_rows(args.reviews.resolve(), set(REVIEW_FIELDS))
        kb_rows = read_csv_rows(args.kb.resolve(), KB_REQUIRED_FIELDS)
        frozen, rejected = project_frozen_cases(candidates, reviews, kb_rows, config)
        output = args.output.resolve()
        rejections = args.rejections.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        rejections.parent.mkdir(parents=True, exist_ok=True)
        write_csv(output, frozen, FROZEN_FIELDS)
        write_csv(rejections, rejected, REJECTION_FIELDS)
        print(
            f"PASS: 候选 {len(candidates)}，冻结 {len(frozen)}，未冻结 {len(rejected)}"
        )
        print(f"冻结表：{output}")
        print(f"未冻结清单：{rejections}")
        return 0
    except ContractError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
