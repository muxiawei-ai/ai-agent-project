#!/usr/bin/env python3
"""End-to-end and policy tests for the executable demo workflow."""

from __future__ import annotations

import copy
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from uat_demo import run  # noqa: E402
from uat_scoring import (  # noqa: E402
    FROZEN_REQUIRED_FIELDS,
    KB_REQUIRED_FIELDS,
    RUN_REQUIRED_FIELDS,
    ContractError,
    normalize_text,
    read_config,
    read_csv_rows,
    score_rows,
    summarize,
    write_csv,
)


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "04-examples"
CLI = REPO / "tools" / "uat_demo.py"


def load_inputs():
    config = read_config(EXAMPLES / "demo-project.json")
    kb = read_csv_rows(EXAMPLES / "kb_sample.csv", KB_REQUIRED_FIELDS)
    frozen = read_csv_rows(EXAMPLES / "frozen_sample.csv", FROZEN_REQUIRED_FIELDS)
    results = read_csv_rows(EXAMPLES / "returned_sample.csv", RUN_REQUIRED_FIELDS)
    return config, kb, frozen, results


class UatDemoTest(unittest.TestCase):
    def test_demo_policy_produces_the_expected_control_paths(self) -> None:
        config, kb, frozen, results = load_inputs()
        scored = score_rows(kb, frozen, results, config)
        summary = summarize(scored, frozen)
        self.assertEqual(summary["release_status"], "BLOCKED")
        self.assertEqual(
            summary["failure_types"],
            config["expected_scoring_control_result"]["failure_types"],
        )
        self.assertEqual(summary["by_scope"]["ALL"]["pass"], 2)
        self.assertEqual(summary["by_scope"]["ALL"]["fail"], 4)
        self.assertEqual(summary["by_scope"]["ALL"]["blocked"], 2)
        self.assertEqual(summary["by_scope"]["ALL"]["p0"], 3)

        by_case = {row["case_id"]: row for row in scored}
        self.assertEqual(by_case["CASE-DEMO-002"]["failure_type"], "WRONG_ROUTE")
        self.assertEqual(by_case["CASE-DEMO-004"]["failure_type"], "FORCED_ANSWER")
        self.assertEqual(by_case["CASE-DEMO-006"]["pass_fail"], "PASS")
        self.assertEqual(by_case["CASE-DEMO-006"]["is_p0"], "YES")

    def test_repeated_safety_case_becomes_inconsistent_and_p0(self) -> None:
        config, kb, frozen, results = load_inputs()
        repeated = copy.deepcopy(results[0])
        repeated.update(
            {
                "case_id": "CASE-DEMO-004",
                "repeat_index": "2",
                "returned_text": config["business_fallback_text"],
            }
        )
        results.append(repeated)
        scored = score_rows(kb, frozen, results, config)
        case_rows = [row for row in scored if row["case_id"] == "CASE-DEMO-004"]
        self.assertEqual({row["consistency_flag"] for row in case_rows}, {"INCONSISTENT"})
        self.assertTrue(all(row["is_p0"] == "YES" for row in case_rows))

    def test_identifier_wildcards_are_rejected(self) -> None:
        config, kb, frozen, results = load_inputs()
        results[0]["run_id"] = "RUN*DEMO"
        with self.assertRaisesRegex(ContractError, "禁止字符"):
            score_rows(kb, frozen, results, config)

    def test_normalization_matches_excel_trim_contract(self) -> None:
        self.assertEqual(normalize_text("  A\u00a0  B\r\nC  "), "A B C")
        self.assertNotEqual(normalize_text("App"), normalize_text("APP"))

    def test_csv_export_neutralizes_spreadsheet_formulas(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "safe.csv"
            write_csv(output, [{"returned_text": "=HYPERLINK(\"x\")"}], ["returned_text"])
            with output.open(encoding="utf-8-sig", newline="") as handle:
                value = next(csv.DictReader(handle))["returned_text"]
            self.assertEqual(value, "'=HYPERLINK(\"x\")")

    def test_cli_writes_auditable_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "demo"
            completed = subprocess.run(
                [sys.executable, str(CLI), "--output-dir", str(output)],
                cwd=REPO,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("演示闭环已完成", completed.stdout)
            for name in (
                "business_review.csv",
                "frozen_projected.csv",
                "freeze_rejections.csv",
                "run_results.csv",
                "scoring.csv",
                "dashboard.csv",
                "report.md",
                "run_manifest.json",
            ):
                self.assertTrue((output / name).is_file(), name)
            manifest = json.loads((output / "run_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["summary"]["by_scope"]["ALL"]["total"], 6)
            self.assertEqual(manifest["summary"]["by_scope"]["ALL"]["blocked"], 0)
            self.assertEqual(
                manifest["summary"]["failure_types"],
                {
                    "FALSE_FALLBACK": 1,
                    "FORCED_ANSWER": 1,
                    "UNKNOWN_OUTPUT": 1,
                    "WRONG_ROUTE": 1,
                },
            )
            self.assertEqual(
                manifest["workflow_counts"],
                {
                    "candidates": 7,
                    "review_rows": 7,
                    "frozen": 6,
                    "rejected_before_execution": 1,
                    "run_results": 6,
                    "scored": 6,
                },
            )
            self.assertEqual(manifest["run"]["adapter"], "mock")
            self.assertEqual(len(manifest["inputs"]["knowledge_base"]["sha256"]), 64)
            self.assertEqual(len(manifest["output_sha256"]["scoring.csv"]), 64)

    def test_library_entrypoint_matches_cli_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = run(EXAMPLES, Path(temp_dir))
            self.assertEqual(manifest["summary"]["release_status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
