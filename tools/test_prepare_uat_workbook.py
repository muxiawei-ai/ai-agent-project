#!/usr/bin/env python3
"""Contract test for the deterministic UAT workbook capacity preparer."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


sys.path.insert(0, str(Path(__file__).resolve().parent))

# 工作表与表格一律按名称解析，不写死 sheet8.xml / table2.xml：
# 调整工作表顺序不应让测试变红，那样的红是噪音，会训练维护者忽略它。
from validate_uat_workbook import (  # noqa: E402
    NS,
    sheet_paths,
    table_path_for_sheet,
)


REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "02-templates" / "AI客服-UAT-执行模板.xlsx"
PREPARER = REPO / "tools" / "prepare_uat_workbook.py"

CASE_ROWS = 25
KB_ROWS = 20

# 工作表 -> 该表容量应跟随的行数（表头占第 1 行，故末行 = 行数 + 1）
SHEETS_SIZED_BY_CASES = [
    "03_Candidate_Cases",
    "03b_Review_Results",
    "04_Frozen_Cases",
    "05_Run_Results",
    "06_Scoring",
]
SHEETS_SIZED_BY_KB = ["01_KB_Catalog"]

# 工作表 -> (公式列, 该公式应引用的相对列)，用于确认公式确实被机械复制到末行
FORMULA_SPOT_CHECKS = {
    "06_Scoring": ("AA", "$B"),
    "04_Frozen_Cases": ("N", "$A"),
    "01_KB_Catalog": ("O", "$A"),
}


def formulas_of(archive: zipfile.ZipFile, path: str) -> dict[str, str]:
    root = ET.fromstring(archive.read(path))
    return {
        cell.attrib["r"]: (cell.find("m:f", NS).text or "")
        for cell in root.findall(".//m:c[m:f]", NS)
    }


def table_end_row(archive: zipfile.ZipFile, sheet_path: str) -> int:
    table = ET.fromstring(archive.read(table_path_for_sheet(archive, sheet_path)))
    ref = table.attrib.get("ref", "")
    return int(ref.rsplit(":", 1)[-1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") or 0)


class PrepareWorkbookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.output = Path(cls._temp.name) / "prepared.xlsx"
        subprocess.run(
            [
                sys.executable, str(PREPARER), str(SOURCE), str(cls.output),
                "--case-rows", str(CASE_ROWS), "--kb-rows", str(KB_ROWS),
            ],
            check=True,
            capture_output=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temp.cleanup()

    def test_tables_expand_to_the_requested_capacity(self) -> None:
        with zipfile.ZipFile(self.output) as archive:
            paths = sheet_paths(archive)
            for sheet, rows in (
                [(s, CASE_ROWS) for s in SHEETS_SIZED_BY_CASES]
                + [(s, KB_ROWS) for s in SHEETS_SIZED_BY_KB]
            ):
                with self.subTest(sheet=sheet):
                    self.assertEqual(
                        table_end_row(archive, paths[sheet]),
                        rows + 1,
                        f"{sheet} 的表格范围未扩展到 {rows} 条数据行",
                    )

    def test_formulas_are_copied_to_the_last_row(self) -> None:
        with zipfile.ZipFile(self.output) as archive:
            paths = sheet_paths(archive)
            for sheet, (column, expected_reference) in FORMULA_SPOT_CHECKS.items():
                rows = KB_ROWS if sheet in SHEETS_SIZED_BY_KB else CASE_ROWS
                last = rows + 1
                with self.subTest(sheet=sheet):
                    formulas = formulas_of(archive, paths[sheet])
                    reference = f"{column}{last}"
                    self.assertIn(
                        reference, formulas, f"{sheet}!{reference} 缺少公式"
                    )
                    self.assertIn(
                        f"{expected_reference}{last}",
                        formulas[reference],
                        f"{sheet}!{reference} 的公式未随行号一起下移",
                    )


if __name__ == "__main__":
    unittest.main()
