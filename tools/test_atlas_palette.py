#!/usr/bin/env python3
"""Contract test for the atlas-style palette.

技能文档曾把「已通过色觉无障碍校验」写成一句话，而校验脚本并不在仓库里，
无法复跑——等于一条不可验证的声明。本测试把它变成可执行的断言：
调色板从 references/tokens.md 解析（单一事实来源），逐条重算 WCAG 对比度
与色觉模拟下的色差，并核对各页面没有偷偷用了别的值。
"""

from __future__ import annotations

import itertools
import math
import re
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
TOKENS = REPO / ".claude" / "skills" / "atlas-style" / "references" / "tokens.md"
PAGES = sorted((REPO / "docs").glob("*.html"))

BACKGROUNDS = ("--page", "--paper", "--panel")
DATA_COLORS = ("--blue", "--accent", "--ai")
TEXT_COLORS = ("--ink", "--ink-2", "--muted")

# --hairline 只用于装饰性分隔线，不承载信息；豁免在 tokens.md 中明文记录。
DOCUMENTED_EXCEPTIONS = ("--hairline",)

NON_TEXT_MIN = 3.0      # WCAG 2.1 SC 1.4.11 非文本对比
TEXT_MIN = 4.5          # WCAG 2.1 SC 1.4.3 正文对比（AA）
CVD_MIN_DELTA_E = 20.0  # 色觉模拟下两两可辨的下限

# Machado et al. (2009) severity-1.0 色觉模拟矩阵
CVD_MATRICES = {
    "protanopia": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deuteranopia": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "tritanopia": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: tuple[float, float, float]) -> float:
    r, g, b = (_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    la, lb = relative_luminance(hex_to_rgb(a)), relative_luminance(hex_to_rgb(b))
    high, low = max(la, lb), min(la, lb)
    return (high + 0.05) / (low + 0.05)


def simulate_cvd(rgb: tuple[float, float, float], matrix: list[list[float]]) -> tuple[float, ...]:
    return tuple(
        min(1.0, max(0.0, sum(matrix[i][j] * rgb[j] for j in range(3)))) for i in range(3)
    )


def rgb_to_lab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = (_linear(c) for c in rgb)
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = r * 0.2126 + g * 0.7152 + b * 0.0722
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e76(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def parse_palette(text: str) -> dict[str, str]:
    return {
        f"--{name}": value.lower()
        for name, value in re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", text)
    }


class AtlasPaletteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.palette = parse_palette(TOKENS.read_text(encoding="utf-8"))

    def test_tokens_file_declares_every_expected_colour(self) -> None:
        expected = set(BACKGROUNDS) | set(DATA_COLORS) | set(TEXT_COLORS) | set(DOCUMENTED_EXCEPTIONS)
        self.assertTrue(
            expected <= set(self.palette),
            f"tokens.md 缺少色板变量：{sorted(expected - set(self.palette))}",
        )

    def test_pages_do_not_drift_from_the_tokens_file(self) -> None:
        """技能和实现必须是同一份值——两处各自演进就等于没有规范。"""
        drift = []
        for page in PAGES:
            page_palette = parse_palette(page.read_text(encoding="utf-8"))
            if "--paper" not in page_palette:
                continue  # 非 atlas 风格页面
            for name, expected in self.palette.items():
                actual = page_palette.get(name)
                if actual is not None and actual != expected:
                    drift.append(f"{page.name}: {name} = {actual}，tokens.md 为 {expected}")
        self.assertFalse(drift, "页面色板与技能规范不一致：\n" + "\n".join(drift))

    def test_data_colours_meet_non_text_contrast(self) -> None:
        failures = []
        for name in DATA_COLORS:
            for background in BACKGROUNDS:
                ratio = contrast_ratio(self.palette[name], self.palette[background])
                if ratio < NON_TEXT_MIN:
                    failures.append(
                        f"{name} ({self.palette[name]}) 对 {background} 仅 {ratio:.2f}:1"
                        f"（需 ≥{NON_TEXT_MIN}）"
                    )
        self.assertFalse(failures, "数据色未达非文本对比要求：\n" + "\n".join(failures))

    def test_text_colours_meet_body_contrast(self) -> None:
        failures = []
        for name in TEXT_COLORS:
            for background in BACKGROUNDS:
                ratio = contrast_ratio(self.palette[name], self.palette[background])
                if ratio < TEXT_MIN:
                    failures.append(
                        f"{name} ({self.palette[name]}) 对 {background} 仅 {ratio:.2f}:1"
                        f"（需 ≥{TEXT_MIN}）"
                    )
        self.assertFalse(failures, "文字色未达正文对比要求：\n" + "\n".join(failures))

    def test_data_colours_stay_distinguishable_under_colour_vision_deficiency(self) -> None:
        worst = (math.inf, "")
        for label, matrix in CVD_MATRICES.items():
            for first, second in itertools.combinations(DATA_COLORS, 2):
                distance = delta_e76(
                    rgb_to_lab(simulate_cvd(hex_to_rgb(self.palette[first]), matrix)),
                    rgb_to_lab(simulate_cvd(hex_to_rgb(self.palette[second]), matrix)),
                )
                if distance < worst[0]:
                    worst = (distance, f"{label} 下的 {first}/{second}")
        self.assertGreaterEqual(
            worst[0],
            CVD_MIN_DELTA_E,
            f"最差色对 {worst[1]} 的 ΔE76 仅 {worst[0]:.1f}，低于 {CVD_MIN_DELTA_E}",
        )

    def test_the_hairline_exception_is_documented_rather_than_silent(self) -> None:
        """豁免必须写下来。没写下来的豁免，下一个人只会当成疏忽或照抄。"""
        text = TOKENS.read_text(encoding="utf-8")
        for name in DOCUMENTED_EXCEPTIONS:
            self.assertIn(
                name, text.split("无障碍检查清单")[-1],
                f"{name} 未达标却未在无障碍检查清单中说明豁免理由",
            )


if __name__ == "__main__":
    unittest.main()
