#!/usr/bin/env python3
"""Contract test for the shared PII guard (docs/data/pii-guard.js).

脱敏检测是页内 JS，用 Python 重写一份逻辑迟早与实现漂移，
因此本测试用 node 执行真实实现，Python 只负责组织用例与断言。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
GUARD = REPO / "docs" / "data" / "pii-guard.js"
REPLAY = REPO / "docs" / "AI客服对话回放剧场.html"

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
    # 滑窗实现的回归用例：长数字串曾几乎必然误报（60 位时 98%）
    ("60 位随机数字串", "客户：日志 " + "8" * 60, False),
    ("时间戳拼接", "客户：17546720001754672100175467220", False),
    ("长订单号 25 位", "客户：单号 2026080805123456789012345", False),
    ("卡号长度但前缀不符", "客户：编号 1222021234567894", False),
]


def run_node(script_body: str, *args: str) -> str:
    runner = f"const guard = require({json.dumps(str(GUARD))});\n" + script_body
    with tempfile.TemporaryDirectory() as temp_dir:
        script = Path(temp_dir) / "run.js"
        script.write_text(runner, encoding="utf-8")
        completed = subprocess.run(
            ["node", str(script), *args], capture_output=True, text=True, check=True
        )
    return completed.stdout


class PiiGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("node") is None:
            self.skipTest("node is required to execute the page's scanner")

    def test_scan_blocks_pii_and_passes_clean_text(self) -> None:
        out = run_node(
            "const cases = JSON.parse(process.argv[2]);\n"
            "console.log(JSON.stringify(cases.map(c => guard.scan(c) !== null)));\n",
            json.dumps([text for _, text, _ in CASES]),
        )
        blocked = json.loads(out)
        self.assertEqual(len(blocked), len(CASES))
        wrong = [
            f"{name}: 期望{'拦截' if expected else '放行'}，实际{'拦截' if actual else '放行'}"
            for (name, _, expected), actual in zip(CASES, blocked)
            if expected != actual
        ]
        self.assertFalse(wrong, "脱敏检测行为不符：\n" + "\n".join(wrong))

    def test_scan_has_no_catastrophic_backtracking(self) -> None:
        """无上界量词曾让 80KB 输入耗时 7.9 秒（足以冻结页面）。

        导入框与 spine.local.js 都接受任意内容，因此对抗形态必须有时间上界；
        1000ms 相对实测的个位数毫秒有足够余量，不会因 CI 抖动而假红。
        """
        budget_ms = 1000
        out = run_node(
            """
const N = 80000;
const shapes = {
  '纯字母': 'abcdefgh'.repeat(N / 8),
  '含@的长字母串': 'abcdefgh'.repeat(N / 8) + '@',
  '纯连续数字': '9'.repeat(N),
  '点分隔单数字': '9.'.repeat(N / 2),
  '空格分隔单数字': '9 '.repeat(N / 2),
};
const out = {};
for (const [name, s] of Object.entries(shapes)) {
  guard.scan(s.slice(0, 100));         // 预热，排除 JIT 冷启动
  const t0 = Date.now();
  guard.scan(s);
  out[name] = Date.now() - t0;
}
console.log(JSON.stringify(out));
"""
        )
        timings = json.loads(out)
        slow = {k: v for k, v in timings.items() if v > budget_ms}
        self.assertFalse(
            slow, f"脱敏检测在对抗输入上超出 {budget_ms}ms 预算：{slow}（全部：{timings}）"
        )

    def test_scan_deep_finds_pii_nested_in_a_spine_object(self) -> None:
        """spine.local.js 是文档引导用户填真实对话数据的地方，须逐字段扫描。"""
        out = run_node(
            """
const spine = {
  version: 'local · v1',
  journey: { stages: ['申请发送'], conv: [0.74] },
  sessions: [
    { id: 'S001', title: '正常会话', turns: [{ role: 'customer', text: '我想问下还款' }] },
    { id: 'S002', title: '含 PII', turns: [
      { role: 'ai', text: '请提供验证信息' },
      { role: 'customer', text: '我的卡号是 6222 0212 3456 7894' },
    ] },
  ],
};
console.log(JSON.stringify(guard.scanDeep(spine)));
"""
        )
        hit = json.loads(out)
        self.assertIsNotNone(hit, "嵌套在 sessions[].turns[].text 里的卡号未被检出")
        self.assertEqual(hit["kind"], "银行卡号")
        self.assertIn("sessions[1]", hit["path"])
        self.assertIn("turns[1]", hit["path"])

    def test_scan_deep_passes_a_clean_spine(self) -> None:
        out = run_node(
            "console.log(JSON.stringify(guard.scanDeep("
            "{sessions:[{turns:[{role:'customer',text:'我想问下还款要多久'}]}]}"
            ") === null));\n"
        )
        self.assertTrue(json.loads(out), "干净的数据脊柱不应触发告警")

    def test_replay_page_has_no_duplicate_implementation(self) -> None:
        """两份实现迟早漂移——回放剧场必须调用共享实现，而不是自带一份。"""
        text = REPLAY.read_text(encoding="utf-8")
        for leaked in ("function luhnOk", "function idCard18Ok"):
            self.assertNotIn(
                leaked, text, f"回放剧场重新内联了 {leaked}，应改用 window.PII_GUARD"
            )
        self.assertIn("window.PII_GUARD", text)

    def test_replay_page_fails_closed_without_the_guard(self) -> None:
        """守卫文件缺失时必须拒绝导入，而不是静默放行未经检测的内容。"""
        text = REPLAY.read_text(encoding="utf-8")
        self.assertIn("guardMissing", text)

    def test_every_page_loading_local_data_also_loads_the_guard(self) -> None:
        pages = sorted((REPO / "docs").glob("*.html"))
        missing = [
            p.name
            for p in pages
            if 'src="data/spine.local.js"' in p.read_text(encoding="utf-8")
            and 'src="data/pii-guard.js"' not in p.read_text(encoding="utf-8")
        ]
        self.assertFalse(
            missing, f"这些页面载入本地数据但没有加载脱敏守卫：{missing}"
        )


if __name__ == "__main__":
    unittest.main()
