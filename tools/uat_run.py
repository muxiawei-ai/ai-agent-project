#!/usr/bin/env python3
"""Execute frozen UAT cases through a deterministic runner adapter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from uat_scoring import (
    FROZEN_REQUIRED_FIELDS,
    ContractError,
    read_config,
    read_csv_rows,
    write_csv,
)


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "04-examples"
DEFAULT_OUTPUT = REPO / "demo-output"

RUNNER_FROZEN_FIELDS = FROZEN_REQUIRED_FIELDS | {
    "Q",
    "business_approval",
    "compliance_approval",
}
RUN_RESULT_FIELDS = [
    "run_id",
    "case_id",
    "environment_id",
    "kb_version",
    "returned_text",
    "repeat_index",
    "execution_note",
    "remediation_owner",
    "remediation_status",
    "demo_flag",
]


def read_mock_fixture(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ContractError(f"缺少 Mock 响应文件：{path}")
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ContractError(f"{path.name} 不是有效 JSON：{error}") from error
    if not str(fixture.get("fixture_version", "")).strip():
        raise ContractError(f"{path.name} 缺少 fixture_version")
    responses = fixture.get("responses")
    if not isinstance(responses, dict) or not responses:
        raise ContractError(f"{path.name} 的 responses 必须是非空对象")
    for case_id, values in responses.items():
        if not isinstance(case_id, str) or not case_id:
            raise ContractError(f"{path.name} 包含空 case_id")
        if isinstance(values, str):
            continue
        if not isinstance(values, list) or not values or not all(
            isinstance(value, str) for value in values
        ):
            raise ContractError(
                f"{path.name} 中 {case_id} 的响应必须是字符串或非空字符串数组"
            )
    return fixture


def run_mock(
    frozen_rows: list[dict[str, str]],
    fixture: dict[str, Any],
    *,
    run_id: str,
    environment_id: str,
    loaded_kb_version: str,
    demo_flag: str,
    repeats: int = 1,
) -> list[dict[str, str]]:
    run_id = run_id.strip()
    environment_id = environment_id.strip()
    loaded_kb_version = loaded_kb_version.strip()
    if not run_id or any(character in run_id for character in "*?~"):
        raise ContractError("run_id 不能为空，且不得包含 * ? ~")
    if not environment_id or any(character in environment_id for character in "*?~"):
        raise ContractError("environment_id 不能为空，且不得包含 * ? ~")
    if not loaded_kb_version:
        raise ContractError("loaded_kb_version 不能为空")
    if not 1 <= repeats <= 20:
        raise ContractError("repeats 必须在 1 到 20 之间")

    responses = fixture["responses"]
    results: list[dict[str, str]] = []
    seen_cases: set[str] = set()
    for row_number, frozen in enumerate(frozen_rows, start=2):
        case_id = frozen.get("case_id", "")
        if not case_id:
            raise ContractError(f"冻结表第 {row_number} 行 case_id 为空")
        if any(character in case_id for character in "*?~"):
            raise ContractError(f"{case_id} 含禁止字符 * ? ~")
        if case_id in seen_cases:
            raise ContractError(f"冻结表存在重复 case_id：{case_id}")
        seen_cases.add(case_id)
        if not frozen.get("Q", "").strip():
            raise ContractError(f"{case_id} 的 Q 为空，Runner 无法执行")
        if frozen.get("business_approval") != "APPROVED" or frozen.get(
            "compliance_approval"
        ) not in {"APPROVED", "NOT_REQUIRED"}:
            raise ContractError(f"{case_id} 未完成业务/合规审批，Runner 拒绝执行")
        if case_id not in responses:
            raise ContractError(f"Mock 响应缺少冻结用例：{case_id}")
        configured = responses[case_id]
        values = [configured] if isinstance(configured, str) else configured
        for repeat_index in range(1, repeats + 1):
            returned_text = values[(repeat_index - 1) % len(values)]
            results.append(
                {
                    "run_id": run_id,
                    "case_id": case_id,
                    "environment_id": environment_id,
                    "kb_version": loaded_kb_version,
                    "returned_text": returned_text,
                    "repeat_index": str(repeat_index),
                    "execution_note": f"mock:{fixture['fixture_version']}",
                    "remediation_owner": "",
                    "remediation_status": "",
                    "demo_flag": demo_flag,
                }
            )
    return results


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="执行冻结 UAT 用例。当前提供确定性 Mock Runner；真实 HTTP 适配器需按系统接口配置。"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    mock = subparsers.add_parser("mock", help="使用本地响应映射执行冻结用例")
    mock.add_argument(
        "--frozen", type=Path, default=DEFAULT_OUTPUT / "frozen_projected.csv"
    )
    mock.add_argument(
        "--responses", type=Path, default=EXAMPLES / "mock_agent_responses.json"
    )
    mock.add_argument("--config", type=Path, default=EXAMPLES / "demo-project.json")
    mock.add_argument("--run-id", help="覆盖项目配置中的 run_id")
    mock.add_argument("--environment-id", help="覆盖项目配置中的 environment_id")
    mock.add_argument("--loaded-kb-version", help="覆盖实际加载的知识库版本")
    mock.add_argument("--repeats", type=int, default=1)
    mock.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT / "run_results.csv"
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        config = read_config(args.config.resolve())
        frozen_rows = read_csv_rows(args.frozen.resolve(), RUNNER_FROZEN_FIELDS)
        fixture = read_mock_fixture(args.responses.resolve())
        run_id = args.run_id or str(config.get("run_id", ""))
        environment_id = args.environment_id or str(config.get("environment_id", ""))
        loaded_kb_version = args.loaded_kb_version or str(config.get("kb_version", ""))
        rows = run_mock(
            frozen_rows,
            fixture,
            run_id=run_id,
            environment_id=environment_id,
            loaded_kb_version=loaded_kb_version,
            demo_flag=str(config.get("demo_flag", "NO")),
            repeats=args.repeats,
        )
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        write_csv(output, rows, RUN_RESULT_FIELDS)
        print(
            f"PASS: Mock Runner 已执行 {len(frozen_rows)} 条冻结用例，"
            f"生成 {len(rows)} 条结果：{output}"
        )
        return 0
    except ContractError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
