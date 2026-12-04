"""Focused unit tests for the CTA/FAQ section renderers.

Target: ``backend/src/services/landing_page_renderers/cta_faq.py``
(``CtaFaqMixin``). Covers the layout-variant branches — ``render_cta``
default / split / banner / floating and ``render_faq`` default / two-column /
side-by-side (plus the empty-items early return) — which the broader
``test_landing_page_renderers.py`` suite does not exercise.

Closes the Low-risk coverage gap recorded in
``code-quality-fixes-2026-12-03`` task 25.
"""

import os
import sys

import pytest

# Add src to path (mirrors test_landing_page_renderers.py)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from services.landing_page_renderers.cta_faq import CtaFaqMixin


class _Renderer(CtaFaqMixin):
    """Minimal host exposing the mixin's ``color_primary`` (used by the floating CTA)."""

    color_primary = "#2D5F8A"


@pytest.fixture
def renderer() -> _Renderer:
    return _Renderer()


class TestRenderCtaLayouts:
    """``render_cta`` layout branches."""

    def test_default_layout(self, renderer):
        """Default layout renders title + subtitle + button inside ``section.cta``."""
        html = renderer.render_cta(
            {
                "title": "Ready?",
                "subtitle": "Join now",
                "button_text": "Go",
                "button_url": "/go",
            },
            "",
        )
        assert '<section class="cta">' in html
        assert "<h2>Ready?</h2>" in html
        assert "<p>Join now</p>" in html
        assert '<a href="/go" class="btn">Go</a>' in html

    def test_default_layout_omits_empty_subtitle_and_button(self, renderer):
        """A missing subtitle/button renders neither an empty <p> nor a button."""
        html = renderer.render_cta({"title": "Only"}, "")
        assert "<p></p>" not in html
        assert 'class="btn"' not in html

    def test_split_layout_flex_row(self, renderer):
        """Split layout is a flex row with a min-width text column."""
        html = renderer.render_cta(
            {"title": "T", "subtitle": "S", "button_text": "B"}, "split"
        )
        assert "display:flex" in html
        assert "justify-content:space-between" in html
        assert "flex:1;min-width:280px" in html
        assert "<h2>T</h2>" in html
        assert "<p>S</p>" in html

    def test_banner_layout(self, renderer):
        """Banner layout is a thin strip with the subtitle in an opacity span."""
        html = renderer.render_cta(
            {"title": "T", "subtitle": "S", "button_text": "B"}, "banner"
        )
        assert "padding:1rem 1.5rem" in html
        assert '<span style="font-weight:600;">T</span>' in html
        assert '<span style="opacity:0.9;">S</span>' in html

    def test_floating_layout_uses_color_primary(self, renderer):
        """Floating layout is a fixed bottom bar tinted by the host's color_primary."""
        html = renderer.render_cta({"title": "T", "button_text": "B"}, "floating")
        assert 'class="cta-floating"' in html
        assert "position:fixed" in html
        assert "background:#2D5F8A" in html  # from _Renderer.color_primary

    def test_escapes_user_content(self, renderer):
        """CTA HTML-escapes user content (no raw <script>)."""
        html = renderer.render_cta({"title": "<script>alert(1)</script>"}, "")
        assert "<script>" not in html
        assert "&lt;script&gt;" in html


class TestRenderFaqLayouts:
    """``render_faq`` layout branches."""

    ITEMS = [
        {"question": "Q1?", "answer": "A1."},
        {"question": "Q2?", "answer": "A2."},
    ]

    def test_empty_items_returns_empty_string(self, renderer):
        """No items (empty list OR absent key) short-circuits to ''."""
        assert renderer.render_faq({"title": "FAQ", "items": []}, "") == ""
        assert renderer.render_faq({"title": "FAQ"}, "") == ""

    def test_default_layout_details_summary(self, renderer):
        """Default layout renders one details/summary per item."""
        html = renderer.render_faq({"title": "FAQ", "items": self.ITEMS}, "")
        assert "<h2>FAQ</h2>" in html
        assert html.count('<details class="faq-item">') == 2
        assert "<summary>Q1?</summary>" in html
        assert "<p>A1.</p>" in html

    def test_no_title_omits_heading(self, renderer):
        """An empty title omits the <h2>."""
        html = renderer.render_faq({"items": self.ITEMS}, "")
        assert "<h2>" not in html

    def test_two_column_layout_inline_grid(self, renderer):
        """Two-column layout forces a 2-column grid via inline style."""
        html = renderer.render_faq({"title": "FAQ", "items": self.ITEMS}, "two-column")
        assert "display:grid;grid-template-columns:repeat(2,1fr)" in html
        assert '<details class="faq-item">' in html

    def test_side_by_side_layout_question_answer_pair(self, renderer):
        """Side-by-side layout pairs each question (left) with its answer (right)."""
        html = renderer.render_faq(
            {"title": "FAQ", "items": self.ITEMS}, "side-by-side"
        )
        assert "grid-template-columns:1fr 2fr" in html
        assert '<div style="font-weight:600;">Q1?</div>' in html
        assert '<div style="color:#555;">A1.</div>' in html
        # This layout uses div pairs, not <details>
        assert "<details" not in html

    def test_escapes_question_and_answer(self, renderer):
        """FAQ HTML-escapes both the question and the answer."""
        html = renderer.render_faq(
            {"title": "", "items": [{"question": "<b>q</b>", "answer": "<i>a</i>"}]}, ""
        )
        assert "<b>" not in html and "<i>" not in html
        assert "&lt;b&gt;" in html and "&lt;i&gt;" in html
