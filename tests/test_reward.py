#!/usr/bin/env python3
"""赞赏入口回归（0.2.2）。

用户定稿的原则：只放关于页内、不自动弹/不悬浮/无红点；
入口保持紧凑中性卡片并沿用页面主色，不占满整行；弹窗以卡片翻转呈现；
弹窗仅码 + 两行说明 + 关闭，Esc/点遮罩可关；
图片缺失时整个入口不渲染（防 sparkkeeper 0.2.0-35 那种死按钮）。
文案不得出现「打赏/捐赠/赞助/必须」等施压字眼。

这些是静态契约测试，直接核对前端源文件，不依赖浏览器运行时。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "app" / "ui"


def _html() -> str:
    return (UI / "index.html").read_text(encoding="utf-8")


def _js() -> str:
    return (UI / "app.js").read_text(encoding="utf-8")


def _css() -> str:
    return (UI / "app.css").read_text(encoding="utf-8")


def _reward_html(html: str) -> str:
    """只取赞赏相关的两段 HTML，避免误判页面其他文案。"""
    chunks = []
    m = re.search(r'<div class="about-thanks".*?(?=\n\s*<div class="actions">)', html, re.S)
    if m:
        chunks.append(m.group(0))
    m = re.search(r'<div id="rewardModal".*?\n</div>\n\n<div id="dirPicker"', html, re.S)
    if m:
        chunks.append(m.group(0))
    return "\n".join(chunks)


class TestRewardEntry(unittest.TestCase):
    def test_01_entry_and_modal_present(self):
        h = _html()
        for token in ('id="aboutThanks"', 'id="rewardBtn"',
                      'id="rewardModal"', 'id="rewardImg"',
                      'id="rewardClose"'):
            self.assertIn(token, h, f"缺少赞赏入口元素 {token}")

    def test_02_entry_is_last_in_about_page(self):
        """入口位于关于卡片内、署名之后、操作按钮之前（最末位置）。"""
        h = _html()
        sign = h.index("很庆幸曾经遇见你")
        thanks = h.index('id="aboutThanks"')
        actions = h.index('class="actions"', sign)
        self.assertLess(sign, thanks, "入口必须在署名之后")
        self.assertLess(thanks, actions, "入口必须在检查更新等按钮之前")

    def test_03_copy_matches_approved_wording(self):
        frag = _reward_html(_html())
        self.assertIn("用得顺手的话，", frag)
        self.assertIn("请我喝杯咖啡", frag)
        self.assertIn("赞赏作者", frag)
        self.assertIn("纯粹心意，金额随意。赞赏不会解锁什么，也不影响任何功能与更新。", frag)
        self.assertIn("微信扫码", frag)

    def test_04_no_pressure_words(self):
        """不得出现施压字眼（用户定稿硬约束）。"""
        frag = _reward_html(_html())
        for word in ("打赏", "捐赠", "赞助", "必须"):
            self.assertNotIn(word, frag, f"赞赏文案出现施压字眼：{word}")

    def test_05_reward_image_packaged(self):
        """赞赏码随前端资源一起分发，且非空图。"""
        p = UI / "reward.png"
        self.assertTrue(p.is_file(), "reward.png 未放入 app/ui")
        data = p.read_bytes()
        self.assertGreater(len(data), 10_000, "reward.png 疑似空文件")
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n", "reward.png 不是 PNG")


class TestRewardBehavior(unittest.TestCase):
    def test_06_image_missing_hides_entry(self):
        """探测图失败时整个入口隐藏，不能留死按钮。"""
        js = _js()
        self.assertIn("probe.onerror", js)
        self.assertIn("wrap.hidden = true", js)
        self.assertIn("probe.onload", js)
        self.assertIn("wrap.hidden = false", js)

    def test_07_lazy_image_load(self):
        """点开弹窗才赋 img.src，不占首屏。"""
        js = _js()
        self.assertIn('img.src = "static/reward.png"', js)
        open_pos = js.index("const open =")
        src_pos = js.index('img.src = "static/reward.png"')
        self.assertLess(open_pos, src_pos)
        self.assertLess(src_pos, js.index("})();", open_pos))

    def test_08_esc_and_mask_close(self):
        js = _js()
        self.assertIn('e.key === "Escape"', js)
        self.assertIn("e.target === modal", js)

    def test_09_hidden_has_css_fallback(self):
        """图缺失时 [hidden] 必须真隐藏（sparkkeeper -35 踩过 display:flex 盖掉的坑）。"""
        css = _css()
        self.assertIn(".about-thanks[hidden]", css)
        self.assertIn("display: none !important", css)

    def test_10_entry_is_compact_and_theme_aligned(self):
        """入口保持紧凑，且配色沿用页面蓝灰主色，不能另起暖色体系。"""
        css = _css()
        block = re.search(r"\.about-thanks \{.*?\}", css, re.S)
        self.assertIsNotNone(block, "缺少 .about-thanks 样式")
        self.assertIn("width: fit-content", block.group(0))
        self.assertIn("background: var(--bg)", block.group(0))
        self.assertIn("border: 1px solid var(--line)", block.group(0))
        self.assertNotIn("--warn", block.group(0))
        self.assertIn("font-size: 13.5px", css)
        self.assertIn("color: var(--primary)", css)
        self.assertIn("background: var(--primary)", css)
        self.assertIn("查看赞赏码", _html())

    def test_11_modal_uses_flip_animation(self):
        """赞赏弹窗通过 3D 翻转呈现，且每次打开都强制重新播放。"""
        css = _css()
        js = _js()
        self.assertIn('class="modal reward-modal"', _html())
        self.assertIn("perspective: 1200px", css)
        self.assertIn(".reward-box.is-flipping", css)
        self.assertIn("@keyframes reward-flip-in", css)
        self.assertIn("rotateY(-110deg)", css)
        self.assertIn('box.classList.add("is-flipping")', js)
        self.assertIn("void box.offsetWidth", js)


if __name__ == "__main__":
    unittest.main()
