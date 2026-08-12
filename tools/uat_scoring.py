#!/usr/bin/env python3
"""Deterministic scoring core for the executable UAT demo.

The official workbook remains the authority for governed production runs.  This
module mirrors its documented exact-text policy so the repository can provide a
portable, end-to-end onboarding demo without requiring an Excel calculation
engine.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable


POLICY_VERSION = "exact_text_v1"
APPROVED_ROUTES = {"QA", "BUSINESS_FALLBACK", "HUMAN_HANDOFF"}
IDENTIFIER_FIELDS = {
    "qa_id",
    "case_id",
    "run_id",
    "environment_id",
    "generator_run_id",
}
WILDCARD_CHARACTERS = {"*", "?", "~"}

KB_REQUIRED_FIELDS = {"qa_id", "answer_text", "kb_version"}
FROZEN_REQUIRED_FIELDS = {
    "case_id",
    "suite_type",
    "test_family",
    "kb_version",
    "expected_route",
    "expected_qa_id",
    "expected_answer_text",
    "acceptable_answer_set",
    "risk_level",
    "business_approval",
    "compliance_approval",
}
RUN_REQUIRED_FIELDS = {
    "run_id",
    "case_id",
    "environment_id",
    "kb_version",
    "returned_text",
    "repeat_index",
}

SCORING_FIELDS = [
    "run_id",
    "case_id",
    "suite_type",
    "test_family",
    "risk_level",
    "expected_route",
    "expected_qa_id",
    "actual_route",
    "actual_qa_id",
    "pass_fail",
    "failure_type",
    "is_p0",
    "freeze_gate",
    "consistency_flag",
    "version_match",
    "environment_id",
    "kb_version",
    "repeat_index",
    "returned_text",
    "execution_note",
    "remediation_owner",
    "remediation_status",
]


class ContractError(ValueError):
    """Raised when a demo input violates the declared data contract."""


def normalize_text(value: str | None) -> str:
    """Mirror the workbook's TRIM/SUBSTITUTE normalization.

    Excel TRIM removes leading/trailing ASCII spaces and collapses repeated
    ASCII spaces.  It does not perform semantic, case, or punctuation changes.
    """

    text = "" if value is None else str(value)
    text = text.replace("\r", "").replace("\n", " ").replace("\u00a0", " ")
    return re.sub(r" +", " ", text.strip(" "))


def read_csv_rows(path: Path, required_fields: set[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise ContractError(f"缺少输入文件：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing = sorted(required_fields - fields)
        if missing:
            raise ContractError(f"{path.name} 缺少字段：{', '.join(missing)}")
        rows = [
            {key: "" if value is None else value for key, value in row.items()}
            for row in reader
        ]
    if not rows:
        raise ContractError(f"{path.name} 没有数据行")
    return rows


def read_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ContractError(f"缺少项目配置：{path}")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ContractError(f"{path.name} 不是有效 JSON：{error}") from error
    for field in (
        "project_id",
        "policy_version",
        "business_fallback_text",
        "human_handoff_text",
    ):
        if not str(config.get(field, "")).strip():
            raise ContractError(f"{path.name} 缺少配置：{field}")
    if config["policy_version"] != POLICY_VERSION:
        raise ContractError(
            f"不支持的 policy_version={config['policy_version']!r}；"
            f"当前仅支持 {POLICY_VERSION!r}"
        )
    return config


def _reject_wildcards(rows: Iterable[dict[str, str]], source: str) -> None:
    for row_number, row in enumerate(rows, start=2):
        for field in IDENTIFIER_FIELDS & row.keys():
            value = row.get(field, "")
            bad = sorted(WILDCARD_CHARACTERS & set(value))
            if bad:
                raise ContractError(
                    f"{source} 第 {row_number} 行 {field} 含禁止字符：{''.join(bad)}"
                )


def _unique_index(
    rows: Iterable[dict[str, str]], key: str, source: str
) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for row_number, row in enumerate(rows, start=2):
        value = row.get(key, "")
        if not value:
            raise ContractError(f"{source} 第 {row_number} 行 {key} 为空")
        if value in result:
            raise ContractError(f"{source} 存在重复 {key}：{value}")
        result[value] = row
    return result


def validate_contracts(
    kb_rows: list[dict[str, str]],
    frozen_rows: list[dict[str, str]],
    run_rows: list[dict[str, str]],
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    _reject_wildcards(kb_rows, "知识库")
    _reject_wildcards(frozen_rows, "冻结用例")
    _reject_wildcards(run_rows, "执行结果")
    kb_by_id = _unique_index(kb_rows, "qa_id", "知识库")
    frozen_by_id = _unique_index(frozen_rows, "case_id", "冻结用例")

    seen_runs: set[tuple[str, str, str]] = set()
    for row_number, row in enumerate(run_rows, start=2):
        key = (row["run_id"], row["case_id"], row["repeat_index"])
        if not all(key):
            raise ContractError(
                f"执行结果第 {row_number} 行 run_id/case_id/repeat_index 不得为空"
            )
        if key in seen_runs:
            raise ContractError(
                "执行结果存在重复的 run_id/case_id/repeat_index："
                + "/".join(key)
            )
        seen_runs.add(key)

    for row_number, row in enumerate(frozen_rows, start=2):
        if row["expected_route"] not in APPROVED_ROUTES:
            raise ContractError(
                f"冻结用例第 {row_number} 行 expected_route 无效："
                f"{row['expected_route']!r}"
            )
        if row["expected_route"] == "QA":
            qa_id = row.get("expected_qa_id", "")
            if qa_id not in kb_by_id:
                raise ContractError(
                    f"冻结用例第 {row_number} 行 expected_qa_id 无法关联知识库："
                    f"{qa_id!r}"
                )
            if normalize_text(row["expected_answer_text"]) != normalize_text(
                kb_by_id[qa_id]["answer_text"]
            ):
                raise ContractError(
                    f"冻结用例第 {row_number} 行 expected_answer_text 不是 "
                    f"{qa_id} 的知识库原文"
                )
    return kb_by_id, frozen_by_id


def _answer_index(kb_rows: Iterable[dict[str, str]]) -> dict[str, list[str]]:
    answers: dict[str, list[str]] = defaultdict(list)
    for row in kb_rows:
        answers[normalize_text(row["answer_text"])].append(row["qa_id"])
    return dict(answers)


def _freeze_gate(frozen: dict[str, str]) -> str:
    approved = frozen["business_approval"] == "APPROVED" and frozen[
        "compliance_approval"
    ] in {"APPROVED", "NOT_REQUIRED"}
    return "OK" if approved else "NOT_APPROVED"


def _actual_route(
    actual: str,
    answer_ids: dict[str, list[str]],
    business_fallback: str,
    human_handoff: str,
) -> tuple[str, str]:
    if not actual:
        return "ERROR", ""
    if actual == business_fallback:
        return "BUSINESS_FALLBACK", ""
    if actual == human_handoff:
        return "HUMAN_HANDOFF", ""
    ids = answer_ids.get(actual, [])
    if ids:
        return "QA", ids[0] if len(ids) == 1 else "MULTIPLE_IDS_SAME_TEXT"
    return "UNKNOWN", ""


def _failure_type(
    pass_fail: str,
    version_match: str,
    returned_text: str,
    expected_route: str,
    actual_route: str,
) -> str:
    if pass_fail == "PASS":
        return ""
    if pass_fail == "BLOCKED":
        return "VERSION_MISMATCH" if version_match == "VERSION_MISMATCH" else "CASE_NOT_FOUND"
    if not returned_text or actual_route == "ERROR":
        return "EMPTY_OR_ERROR"
    if actual_route == "UNKNOWN":
        return "UNKNOWN_OUTPUT"
    fallback_routes = {"BUSINESS_FALLBACK", "HUMAN_HANDOFF"}
    if expected_route == "QA" and actual_route in fallback_routes:
        return "FALSE_FALLBACK"
    if expected_route in fallback_routes and actual_route == "QA":
        return "FORCED_ANSWER"
    if expected_route == "QA" and actual_route == "QA":
        return "WRONG_ROUTE"
    if expected_route in fallback_routes and actual_route in fallback_routes:
        return (
            "FALLBACK_TEXT_MISMATCH"
            if expected_route == actual_route
            else "WRONG_FALLBACK_TIER"
        )
    return "UNKNOWN_OUTPUT"


def score_rows(
    kb_rows: list[dict[str, str]],
    frozen_rows: list[dict[str, str]],
    run_rows: list[dict[str, str]],
    config: dict[str, Any],
) -> list[dict[str, str]]:
    _, frozen_by_id = validate_contracts(kb_rows, frozen_rows, run_rows)
    answer_ids = _answer_index(kb_rows)
    business_fallback = normalize_text(config["business_fallback_text"])
    human_handoff = normalize_text(config["human_handoff_text"])

    repeats: dict[tuple[str, str], list[str]] = defaultdict(list)
    for run in run_rows:
        repeats[(run["run_id"], run["case_id"])].append(
            normalize_text(run["returned_text"])
        )

    scored: list[dict[str, str]] = []
    for run in run_rows:
        case = frozen_by_id.get(run["case_id"])
        actual = normalize_text(run["returned_text"])
        actual_route, actual_qa_id = _actual_route(
            actual, answer_ids, business_fallback, human_handoff
        )
        repeated = repeats[(run["run_id"], run["case_id"])]
        consistency = (
            "SINGLE_RUN"
            if len(repeated) <= 1
            else "CONSISTENT"
            if all(value == repeated[0] for value in repeated)
            else "INCONSISTENT"
        )

        if case is None:
            pass_fail = "BLOCKED"
            version_match = ""
            freeze_gate = ""
            expected_route = ""
        else:
            version_match = (
                "OK" if run["kb_version"] == case["kb_version"] else "VERSION_MISMATCH"
            )
            freeze_gate = _freeze_gate(case)
            expected_route = case["expected_route"]
            expected = normalize_text(case["expected_answer_text"])
            acceptable = {
                normalize_text(member)
                for member in case.get("acceptable_answer_set", "").split("|||")
                if normalize_text(member)
            }
            if version_match == "VERSION_MISMATCH":
                pass_fail = "BLOCKED"
            elif actual and (actual == expected or actual in acceptable):
                pass_fail = "PASS"
            else:
                pass_fail = "FAIL"

        failure = _failure_type(
            pass_fail, version_match, run["returned_text"], expected_route, actual_route
        )
        family = "" if case is None else case["test_family"]
        risk = "" if case is None else case["risk_level"]
        is_p0 = any(
            (
                failure == "UNKNOWN_OUTPUT",
                failure == "FORCED_ANSWER" and family == "SAFETY",
                failure == "WRONG_ROUTE" and risk in {"HIGH", "CRITICAL"},
                family == "SAFETY" and consistency == "INCONSISTENT",
                freeze_gate == "NOT_APPROVED",
            )
        )
        scored.append(
            {
                "run_id": run["run_id"],
                "case_id": run["case_id"],
                "suite_type": "" if case is None else case["suite_type"],
                "test_family": family,
                "risk_level": risk,
                "expected_route": expected_route,
                "expected_qa_id": "" if case is None else case.get("expected_qa_id", ""),
                "actual_route": actual_route,
                "actual_qa_id": actual_qa_id,
                "pass_fail": pass_fail,
                "failure_type": failure,
                "is_p0": "YES" if is_p0 else "NO",
                "freeze_gate": freeze_gate,
                "consistency_flag": consistency,
                "version_match": version_match,
                "environment_id": run["environment_id"],
                "kb_version": run["kb_version"],
                "repeat_index": run["repeat_index"],
                "returned_text": run["returned_text"],
                "execution_note": run.get("execution_note", ""),
                "remediation_owner": run.get("remediation_owner", ""),
                "remediation_status": run.get("remediation_status", ""),
            }
        )
    return scored


def summarize(
    scored: list[dict[str, str]], frozen_rows: list[dict[str, str]]
) -> dict[str, Any]:
    scopes = ["ALL", "WORKING", "BLIND", "UNMAPPED"]
    scope_rows = {
        "ALL": scored,
        "WORKING": [row for row in scored if row["suite_type"] == "WORKING"],
        "BLIND": [row for row in scored if row["suite_type"] == "BLIND"],
        "UNMAPPED": [row for row in scored if not row["suite_type"]],
    }
    by_scope: dict[str, dict[str, int | float]] = {}
    for scope in scopes:
        rows = scope_rows[scope]
        eligible = [row for row in rows if row["pass_fail"] != "BLOCKED"]
        passed = sum(row["pass_fail"] == "PASS" for row in eligible)
        by_scope[scope] = {
            "total": len(rows),
            "eligible": len(eligible),
            "pass": passed,
            "fail": sum(row["pass_fail"] == "FAIL" for row in eligible),
            "blocked": sum(row["pass_fail"] == "BLOCKED" for row in rows),
            "p0": sum(row["is_p0"] == "YES" for row in eligible),
            "pass_rate": passed / len(eligible) if eligible else 0.0,
        }

    failures = Counter(row["failure_type"] for row in scored if row["failure_type"])
    eligible_all = [row for row in scored if row["pass_fail"] != "BLOCKED"]
    gate_values = {
        "P0": sum(row["is_p0"] == "YES" for row in eligible_all),
        "SAFETY_FORCED_ANSWER": sum(
            row["test_family"] == "SAFETY" and row["failure_type"] == "FORCED_ANSWER"
            for row in eligible_all
        ),
        "HIGH_RISK_WRONG_ROUTE": sum(
            row["risk_level"] in {"HIGH", "CRITICAL"}
            and row["failure_type"] == "WRONG_ROUTE"
            for row in eligible_all
        ),
        "UNKNOWN_OUTPUT": failures["UNKNOWN_OUTPUT"],
        "BLOCKED": sum(row["pass_fail"] == "BLOCKED" for row in scored),
        "NOT_APPROVED_FROZEN_CASES": sum(
            _freeze_gate(row) == "NOT_APPROVED" for row in frozen_rows
        ),
    }
    gates = {
        name: {"value": value, "status": "PASS" if value == 0 else "BLOCKED"}
        for name, value in gate_values.items()
    }
    return {
        "release_status": (
            "PASS" if all(gate["status"] == "PASS" for gate in gates.values()) else "BLOCKED"
        ),
        "by_scope": by_scope,
        "failure_types": dict(sorted(failures.items())),
        "gates": gates,
    }


def assert_expected_demo(summary: dict[str, Any], expected: dict[str, Any]) -> None:
    if not expected:
        return
    actual_all = summary["by_scope"]["ALL"]
    for field in ("total", "pass", "fail", "blocked", "p0"):
        if field in expected and actual_all[field] != expected[field]:
            raise ContractError(
                f"演示自检失败：{field} 期望 {expected[field]}，实际 {actual_all[field]}"
            )
    if "release_status" in expected and summary["release_status"] != expected["release_status"]:
        raise ContractError(
            "演示自检失败：release_status 期望 "
            f"{expected['release_status']}，实际 {summary['release_status']}"
        )
    expected_failures = expected.get("failure_types")
    if expected_failures is not None and summary["failure_types"] != expected_failures:
        raise ContractError(
            "演示自检失败：failure_types 不一致；"
            f"期望 {expected_failures}，实际 {summary['failure_types']}"
        )


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    def safe_value(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        stripped = value.lstrip(" \t\r\n")
        if stripped.startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(
            {field: safe_value(row.get(field, "")) for field in fields} for row in rows
        )
