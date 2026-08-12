#!/usr/bin/env python3
"""Structural checks for the repository's one-page UAT workflow overview."""

from __future__ import annotations

import unittest
from html.parser import HTMLParser
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "docs" / "UAT-workflow-overview.html"
PORTAL = REPO / "docs" / "index.html"


class OverviewParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.duplicate_ids: set[str] = set()
        self.links: list[str] = []
        self.step_indexes: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        element_id = attributes.get("id")
        if element_id:
            if element_id in self.ids:
                self.duplicate_ids.add(element_id)
            self.ids.add(element_id)
        if tag == "a" and attributes.get("href"):
            self.links.append(attributes["href"] or "")
        if tag == "button" and attributes.get("data-step") is not None:
            self.step_indexes.append(attributes["data-step"] or "")


class WorkflowOverviewTest(unittest.TestCase):
    def test_overview_has_six_unique_interactive_stages(self) -> None:
        parser = OverviewParser()
        parser.feed(PAGE.read_text(encoding="utf-8"))
        self.assertFalse(parser.duplicate_ids)
        self.assertEqual(parser.step_indexes, ["0", "1", "2", "3", "4", "5"])
        self.assertIn("index.html", parser.links)

    def test_portal_links_to_the_overview(self) -> None:
        portal = PORTAL.read_text(encoding="utf-8")
        self.assertIn('href="UAT-workflow-overview.html"', portal)
        self.assertIn("AI 客服 UAT：从问题篮到上线灯塔", portal)

    def test_overview_keeps_the_executable_demo_facts_visible(self) -> None:
        page = PAGE.read_text(encoding="utf-8")
        for fact in (
            "张问题卡出发",
            "张留在门外",
            "张真的去问客服",
            "个问题被抓住",
            "灯塔亮红灯",
            "python3 tools/uat_demo.py",
        ):
            self.assertIn(fact, page)


if __name__ == "__main__":
    unittest.main()
