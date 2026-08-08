#!/usr/bin/env python3
"""Contract test for the conversation-replay PII import guard.

回放剧场是可分发的单文件 HTML，脱敏检测不能拆成外部 .js 文件，
因此本测试按 BEGIN/END 标记从 HTML 中提取该函数，交给 node 执行真实断言，
避免用 Python 重写一份逻辑而与页面实现漂移。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


PAGE = Path(__file__).resolve().parents[1] / "docs" / "AI客服对话回放剧场.html"
BEGIN = "// ── 脱敏检测 ─ BEGIN"
END = "// ── 脱敏检测 ─ END"

# (说明, 输入文本, 是否应当拦截)
CASES = [
    ("裸手机号", "客户：我手机号 13812345678", True),
    ("手机号空格分组", "客户：我手机号 138 1234 5678", True),
    ("手机号横线分组", "客户：138-1234-5678", True),
    ("+86 前缀", "客户：+86 138 1234 5678", True),
    ("18 位身份证", "客户：证件号 310101199001011234", True),
    ("15 位一代身份证", "客户：旧证号 310101800101001", True),
    ("裸银行卡号", "客户：卡号 6222021234567894", True),
    ("卡号四位分组", "客户：卡号 6222 0212 3456 7894", True),
    ("邮箱", "客户：发我邮箱 zhangwei@example.com", True),
    ("JSON 载荷内的手机号", '[{"role":"customer","text":"我的号码 138 1234 5678"}]', True),
    ("订单号（非 PII）", "客户：我的订单号是 20260808051234567", False),
    ("金额与日期", "客户：2026 年 08 月 08 日扣了 1200 元，共 3 期", False),
    ("已脱敏文本", "客户：我手机号 138****5678，卡号尾号 7894", False),
    ("空输入", "", False),
]


def extract_scanner() -> str:
    text = PAGE.read_text(encoding="utf-8")
    start = text.index(BEGIN)
    end = text.index(END)
    return text[start:end]


class PiiScanTest(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("node") is None:
            self.skipTest("node is required to execute the page's scanner")

    def test_scanner_blocks_pii_and_passes_clean_text(self) -> None:
        runner = (
            extract_scanner()
            + "\nconst cases = JSON.parse(process.argv[2]);\n"
            + "console.log(JSON.stringify(cases.map(c => piiScan(c) !== null)));\n"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            script = Path(temp_dir) / "scan.js"
            script.write_text(runner, encoding="utf-8")
            completed = subprocess.run(
                ["node", str(script), json.dumps([text for _, text, _ in CASES])],
                capture_output=True,
                text=True,
                check=True,
            )
        blocked = json.loads(completed.stdout)
        self.assertEqual(len(blocked), len(CASES))

        wrong = [
            f"{name}: 期望{'拦截' if expected else '放行'}，实际{'拦截' if actual else '放行'}"
            for (name, _, expected), actual in zip(CASES, blocked)
            if expected != actual
        ]
        self.assertFalse(wrong, "脱敏检测行为不符：\n" + "\n".join(wrong))

    def test_page_still_exposes_the_marked_scanner_block(self) -> None:
        text = PAGE.read_text(encoding="utf-8")
        self.assertIn(BEGIN, text)
        self.assertIn(END, text)
        scanner = extract_scanner()
        for required in ("function piiScan", "luhnOk", "idCard18Ok"):
            self.assertIn(required, scanner)
        self.assertRegex(
            text,
            r"piiScan\(raw\)[\s\S]{0,400}?pii\.kind",
            "导入按钮未使用 piiScan 的结构化返回值",
        )


if __name__ == "__main__":
    unittest.main()
