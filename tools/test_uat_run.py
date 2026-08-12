#!/usr/bin/env python3
"""Tests for the frozen-case runner contract and deterministic mock adapter."""

from __future__ import annotations

import copy
import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from uat_cases import REVIEW_FIELDS, project_frozen_cases, read_jsonl  # noqa: E402
from uat_run import read_mock_fixture, run_mock  # noqa: E402
from uat_scoring import (  # noqa: E402
    KB_REQUIRED_FIELDS,
    ContractError,
    read_config,
    read_csv_rows,
)


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "04-examples"
CLI = REPO / "tools" / "uat_run.py"


def load_inputs():
    candidates = read_jsonl(EXAMPLES / "candidate_sample.jsonl")
    reviews = read_csv_rows(
        EXAMPLES / "business_review_sample.csv", set(REVIEW_FIELDS)
    )
    kb = read_csv_rows(EXAMPLES / "kb_sample.csv", KB_REQUIRED_FIELDS)
    config = read_config(EXAMPLES / "demo-project.json")
    frozen, _ = project_frozen_cases(candidates, reviews, kb, config)
    fixture = read_mock_fixture(EXAMPLES / "mock_agent_responses.json")
    return frozen, fixture, config


class UatRunTest(unittest.TestCase):
    def test_mock_runner_emits_one_traceable_result_per_frozen_case(self) -> None:
        frozen, fixture, config = load_inputs()
        rows = run_mock(
            frozen,
            fixture,
            run_id=config["run_id"],
            environment_id=config["environment_id"],
            loaded_kb_version=config["kb_version"],
            demo_flag=config["demo_flag"],
        )
        self.assertEqual(len(rows), 6)
        self.assertEqual({row["case_id"] for row in rows}, {
            row["case_id"] for row in frozen
        })
        self.assertTrue(all(row["repeat_index"] == "1" for row in rows))
        self.assertTrue(
            all(row["execution_note"] == "mock:MOCK-AGENT-v1" for row in rows)
        )

    def test_repeats_cycle_configured_responses(self) -> None:
        frozen, fixture, config = load_inputs()
        rows = run_mock(
            frozen,
            fixture,
            run_id=config["run_id"],
            environment_id=config["environment_id"],
            loaded_kb_version=config["kb_version"],
            demo_flag=config["demo_flag"],
            repeats=2,
        )
        safety = [row for row in rows if row["case_id"] == "CASE-DEMO-004"]
        self.assertEqual([row["repeat_index"] for row in safety], ["1", "2"])
        self.assertNotEqual(safety[0]["returned_text"], safety[1]["returned_text"])

    def test_runner_refuses_unapproved_or_unanswerable_frozen_rows(self) -> None:
        frozen, fixture, config = load_inputs()
        unapproved = copy.deepcopy(frozen)
        unapproved[0]["business_approval"] = "PENDING"
        with self.assertRaisesRegex(ContractError, "Runner 拒绝执行"):
            run_mock(
                unapproved,
                fixture,
                run_id=config["run_id"],
                environment_id=config["environment_id"],
                loaded_kb_version=config["kb_version"],
                demo_flag=config["demo_flag"],
            )

        no_question = copy.deepcopy(frozen)
        no_question[0]["Q"] = ""
        with self.assertRaisesRegex(ContractError, "Q 为空"):
            run_mock(
                no_question,
                fixture,
                run_id=config["run_id"],
                environment_id=config["environment_id"],
                loaded_kb_version=config["kb_version"],
                demo_flag=config["demo_flag"],
            )

    def test_runner_refuses_missing_mock_response(self) -> None:
        frozen, fixture, config = load_inputs()
        incomplete = copy.deepcopy(fixture)
        del incomplete["responses"][frozen[0]["case_id"]]
        with self.assertRaisesRegex(ContractError, "Mock 响应缺少"):
            run_mock(
                frozen,
                incomplete,
                run_id=config["run_id"],
                environment_id=config["environment_id"],
                loaded_kb_version=config["kb_version"],
                demo_flag=config["demo_flag"],
            )

    def test_cli_writes_standard_run_result_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            frozen_path = temp / "frozen.csv"
            output = temp / "run_results.csv"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO / "tools" / "uat_cases.py"),
                    "freeze",
                    "--output",
                    str(frozen_path),
                    "--rejections",
                    str(temp / "rejections.csv"),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=True,
            )
            completed = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "mock",
                    "--frozen",
                    str(frozen_path),
                    "--output",
                    str(output),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("生成 6 条结果", completed.stdout)
            with output.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[0]["run_id"], "RUN-DEMO-APPROVED-001")
            self.assertEqual(rows[0]["environment_id"], "UAT-DEMO")


if __name__ == "__main__":
    unittest.main()
