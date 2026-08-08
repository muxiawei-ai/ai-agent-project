#!/usr/bin/env python3
"""Regression checks for the governed AI customer-service UAT workbook."""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def fail(message: str, failures: list[str]) -> None:
    failures.append(message)


def shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return [
        "".join(node.text or "" for node in item.findall(".//m:t", NS))
        for item in root.findall("m:si", NS)
    ]


def cell_text(cell: ET.Element, shared: list[str] | None = None) -> str:
    inline = cell.find("m:is", NS)
    if inline is not None:
        return "".join(node.text or "" for node in inline.findall(".//m:t", NS))
    value = cell.find("m:v", NS)
    if value is None or value.text is None:
        return ""
    if cell.attrib.get("t") == "s" and shared:
        try:
            return shared[int(value.text)]
        except (ValueError, IndexError):
            return ""
    return value.text


def sheet_paths(archive: zipfile.ZipFile) -> dict[str, str]:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {
        rel.attrib["Id"]: rel.attrib["Target"].lstrip("/")
        for rel in rels.findall("r:Relationship", REL_NS)
    }
    return {
        sheet.attrib["name"]: targets[sheet.attrib[RID]]
        for sheet in workbook.findall("m:sheets/m:sheet", NS)
    }


def table_path_for_sheet(archive: zipfile.ZipFile, sheet_path: str) -> str:
    rel_path = sheet_path.replace("worksheets/", "worksheets/_rels/") + ".rels"
    rels = ET.fromstring(archive.read(rel_path))
    for rel in rels.findall("r:Relationship", REL_NS):
        if rel.attrib["Type"].endswith("/table"):
            target = rel.attrib["Target"]
            if target.startswith("/"):
                return target.lstrip("/")
            return "xl/" + target.split("../", 1)[-1]
    raise AssertionError(f"No table relationship found for {sheet_path}")


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    workbook_path = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else repo / "02-templates" / "AI客服-UAT-执行模板.xlsx"
    )
    failures: list[str] = []

    with zipfile.ZipFile(workbook_path) as archive:
        paths = sheet_paths(archive)

        run_table_path = table_path_for_sheet(archive, paths["05_Run_Results"])
        run_table = ET.fromstring(archive.read(run_table_path))
        run_ref = run_table.attrib.get("ref", "")
        run_end_match = re.search(r":?[A-Z]+(\d+)$", run_ref)
        run_end_row = int(run_end_match.group(1)) if run_end_match else 0

        scoring = ET.fromstring(archive.read(paths["06_Scoring"]))
        exact_controls = {
            "01_KB_Catalog": {"O2"},
            "06_Scoring": {"M2", "N2", "O2", "Z2"},
        }
        for sheet_name, references in exact_controls.items():
            root = ET.fromstring(archive.read(paths[sheet_name]))
            formulas = {
                cell.attrib["r"]: (cell.find("m:f", NS).text or "")
                for cell in root.findall(".//m:c[m:f]", NS)
            }
            for reference in references:
                if "EXACT(" not in formulas.get(reference, "").upper():
                    fail(
                        f"{sheet_name}!{reference} no longer enforces case-sensitive exact matching",
                        failures,
                    )

        metadata_error_guards = {"V2", "W2", "X2", "Y2"}
        scoring_formulas = {
            cell.attrib["r"]: (cell.find("m:f", NS).text or "")
            for cell in scoring.findall(".//m:c[m:f]", NS)
        }
        for reference in metadata_error_guards:
            if "IFERROR(" not in scoring_formulas.get(reference, "").upper():
                fail(
                    f"06_Scoring!{reference} does not safely project optional execution metadata",
                    failures,
                )
        formula_rows = []
        for cell in scoring.findall(".//m:c[m:f]", NS):
            match = re.search(r"(\d+)$", cell.attrib["r"])
            if match:
                formula_rows.append(int(match.group(1)))
        if not formula_rows or max(formula_rows) < run_end_row:
            fail(
                "06_Scoring formulas do not cover the prepared RunResults table",
                failures,
            )

        scoring_table_path = table_path_for_sheet(archive, paths["06_Scoring"])
        scoring_table = ET.fromstring(archive.read(scoring_table_path))
        table_ref = scoring_table.attrib.get("ref", "")
        end_match = re.search(r":?[A-Z]+(\d+)$", table_ref)
        if not end_match or int(end_match.group(1)) < run_end_row:
            fail(
                f"ScoringTable ends at {table_ref or 'unknown'}, before {run_ref or 'RunResults'}",
                failures,
            )

        dashboard = ET.fromstring(archive.read(paths["07_Dashboard"]))
        rate_formulas = []
        for cell in dashboard.findall(".//m:c[m:f]", NS):
            row = int(re.search(r"(\d+)$", cell.attrib["r"]).group(1))
            formula = cell.find("m:f", NS).text or ""
            if 6 <= row <= 14 and "5000" in formula:
                rate_formulas.append((cell.attrib["r"], formula))
        missing_blocked_filter = [
            ref
            for ref, formula in rate_formulas
            if '"<>BLOCKED"' not in formula.replace(" ", "").upper()
        ]
        if not rate_formulas or missing_blocked_filter:
            fail(
                "Dashboard rate denominators do not consistently exclude BLOCKED rows"
                + (f" ({', '.join(missing_blocked_filter)})" if missing_blocked_filter else ""),
                failures,
            )

        selfcheck = ET.fromstring(archive.read(paths["99_Selfcheck"]))
        selfcheck_text = "\n".join(
            cell_text(cell) for cell in selfcheck.findall(".//m:c", NS)
        )
        for required in (
            "CASE-DEMO-006",
            "NOT_APPROVED",
            "CASE-DEMO-007",
            "VERSION_MISMATCH",
        ):
            if required not in selfcheck_text:
                fail(
                    f"99_Selfcheck lacks an explicit negative-path assertion for {required}",
                    failures,
                )

        # COUNTIFS 的 criteria 走通配符语义：标识符里含 * ? ~ 会让
        # Consistency_Flag 静默算错而不报错。见 03-rules/数据字段与枚举.md。
        shared = shared_strings(archive)
        identifier_columns = {
            "01_KB_Catalog": ["A"],
            "04_Frozen_Cases": ["A"],
            "05_Run_Results": ["A", "B", "C"],
            "06_Scoring": ["A", "B"],
        }
        for sheet_name, columns in identifier_columns.items():
            root = ET.fromstring(archive.read(paths[sheet_name]))
            for cell in root.findall(".//m:c", NS):
                reference = cell.attrib.get("r", "")
                match = re.match(r"([A-Z]+)(\d+)$", reference)
                if not match or match.group(1) not in columns or match.group(2) == "1":
                    continue
                value = cell_text(cell, shared)
                bad = [ch for ch in "*?~" if ch in value]
                if bad:
                    fail(
                        f"{sheet_name}!{reference} identifier {value!r} contains "
                        f"COUNTIFS wildcard character(s) {''.join(bad)!r}",
                        failures,
                    )

        lookups = ET.fromstring(archive.read(paths["08_Lookups"]))
        failure_types = {
            cell_text(cell).strip()
            for cell in lookups.findall(".//m:c", NS)
            if cell.attrib.get("r", "").startswith("G")
        }
        if "INCONSISTENT" in failure_types:
            fail(
                "08_Lookups.failure_type still contains INCONSISTENT; use Consistency_Flag instead",
                failures,
            )

    # 断言规则的「存在」，而不是它的措辞。此处曾用正则匹配中文散文，
    # 改一个近义词就会误红——一个会因改写而报警的检查，最终会被当噪音关掉。
    rules_path = repo / "03-rules" / "数据字段与枚举.md"
    rules_text = rules_path.read_text(encoding="utf-8")
    required_rule_anchors = {
        "no-nested-answer-delimiter": "acceptable-answer members must not contain an unescaped |||",
        "identifier-charset": "identifiers must not contain COUNTIFS wildcard characters",
    }
    for anchor, description in required_rule_anchors.items():
        if f"<!-- rule-anchor: {anchor} -->" not in rules_text:
            fail(
                f"Data-field rules no longer carry the '{anchor}' anchor ({description})",
                failures,
            )

    if not (repo / "tools" / "prepare_uat_workbook.py").is_file():
        fail("Deterministic workbook capacity preparer is missing", failures)

    if failures:
        print(f"FAIL: {len(failures)} regression check(s) failed")
        for item in failures:
            print(f"- {item}")
        return 1

    print("PASS: governed UAT workbook regression checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
