#!/usr/bin/env python3
"""Tests for business review generation and governed frozen projection."""

from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from uat_cases import (  # noqa: E402
    REVIEW_FIELDS,
    build_review_rows,
    project_frozen_cases,
    read_jsonl,
)
from uat_scoring import (  # noqa: E402
    KB_REQUIRED_FIELDS,
    ContractError,
    read_config,
    read_csv_rows,
)


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "04-examples"
CLI = REPO / "tools" / "uat_cases.py"


def load_inputs():
    candidates = read_jsonl(EXAMPLES / "candidate_sample.jsonl")
    reviews = read_csv_rows(
        EXAMPLES / "business_review_sample.csv", set(REVIEW_FIELDS)
    )
    kb = read_csv_rows(EXAMPLES / "kb_sample.csv", KB_REQUIRED_FIELDS)
    config = read_config(EXAMPLES / "demo-project.json")
    return candidates, reviews, kb, config


class UatCasesTest(unittest.TestCase):
    def test_review_template_hides_machine_only_fields(self) -> None:
        candidates, _, _, _ = load_inputs()
        rows = build_review_rows(candidates)
        self.assertEqual(len(rows), 7)
        self.assertEqual(list(rows[0]), REVIEW_FIELDS)
        self.assertNotIn("generator_config", rows[0])
        self.assertNotIn("suggested_answer_draft", rows[0])

    def test_projection_only_freezes_fully_approved_cases(self) -> None:
        candidates, reviews, kb, config = load_inputs()
        reviews[0]["input_text"] = "审核表中的上下文字段即使被改动也不应成为冻结来源"
        frozen, rejected = project_frozen_cases(candidates, reviews, kb, config)
        self.assertEqual(len(frozen), 6)
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["case_id"], "CASE-DEMO-006")
        self.assertEqual(rejected[0]["reason"], "COMPLIANCE_NOT_APPROVED")

        by_case = {row["case_id"]: row for row in frozen}
        self.assertNotIn("CASE-DEMO-006", by_case)
        self.assertEqual(
            by_case["CASE-DEMO-001"]["expected_answer_text"],
            "请在申请页面进入共同申请人模块并选择添加。",
        )
        self.assertEqual(
            by_case["CASE-DEMO-001"]["Q"], "我想加一个共同申请人，入口在哪？"
        )
        self.assertEqual(
            by_case["CASE-DEMO-005"]["expected_answer_text"],
            config["human_handoff_text"],
        )
        self.assertTrue(all(row["kb_version"] == config["kb_version"] for row in frozen))

    def test_unknown_approved_qa_id_is_rejected(self) -> None:
        candidates, reviews, kb, config = load_inputs()
        reviews[0]["approved_qa_id"] = "QA-NOT-FOUND"
        with self.assertRaisesRegex(ContractError, "无法关联"):
            project_frozen_cases(candidates, reviews, kb, config)

    def test_approved_row_requires_an_explicit_business_decision(self) -> None:
        candidates, reviews, kb, config = load_inputs()
        reviews[0]["business_decision"] = ""
        with self.assertRaisesRegex(ContractError, "business_decision 为空"):
            project_frozen_cases(candidates, reviews, kb, config)

    def test_cli_generates_review_and_projection_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            review_output = temp / "business_review.csv"
            subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "review-template",
                    "--output",
                    str(review_output),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=True,
            )
            with review_output.open(encoding="utf-8-sig", newline="") as handle:
                review_rows = list(csv.DictReader(handle))
            self.assertEqual(len(review_rows), 7)

            frozen_output = temp / "frozen.csv"
            rejections_output = temp / "rejections.csv"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "freeze",
                    "--output",
                    str(frozen_output),
                    "--rejections",
                    str(rejections_output),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("冻结 6，未冻结 1", completed.stdout)
            self.assertTrue(frozen_output.is_file())
            self.assertTrue(rejections_output.is_file())

    def test_review_template_refuses_to_overwrite_human_work(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "review.csv"
            output.write_text("human work", encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(CLI),
                    "review-template",
                    "--output",
                    str(output),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertIn("防止覆盖人工结果", completed.stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), "human work")


if __name__ == "__main__":
    unittest.main()
