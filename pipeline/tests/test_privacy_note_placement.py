"""RFC-025: the daily-sweeps privacy paragraph is unchanged, smaller and
placed after the sweep content, directly above the footer."""
import hashlib
import re
import pytest

import build_site as bs

# SHA-256 of the paragraph's inner HTML before RFC-025.
PRIVACY_TEXT_SHA256 = "8dfa5c587f0973c6eb20d2f129099ec2e768426c93544f455b67bec5b5125b4b"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("privacy-note-site") / "site")


def test_privacy_paragraph_text_is_unchanged(site):
    found = []
    for path in sorted(site.rglob("*.html")):
        html = path.read_text(encoding="utf-8")
        for paragraph in re.findall(r"<p[^>]*>(On this page, names and general locations.*?)</p>", html, re.S):
            found.append((path.relative_to(site).as_posix(), paragraph))
    assert [name for name, _ in found] == ["daily-sweeps/index.html"]
    assert hashlib.sha256(found[0][1].encode("utf-8")).hexdigest() == PRIVACY_TEXT_SHA256


def test_privacy_paragraph_follows_content_directly_above_footer(site):
    html = (site / "daily-sweeps" / "index.html").read_text(encoding="utf-8")
    matches = list(re.finditer(r'<p class="privacy-note">.*?</p>', html, re.S))
    assert len(matches) == 1
    note = matches[0]
    assert "On this page, names and general locations" in note.group(0)
    start = html.index('<div id="sweep-results">')
    content_end = html.index("</noscript>", start)
    assert start < content_end < note.start()
    for article in re.finditer(r"</article>", html):
        assert article.end() <= note.start()
    # Last element of the main area, outside the results that filtering redraws.
    assert re.match(r"\s*</main>\s*<footer>", html[note.end():])
    assert "<details" not in html[content_end:note.start()]


def test_privacy_paragraph_uses_smaller_visible_style(site):
    css = (site / "assets" / "site.css").read_text(encoding="utf-8")
    rules = re.findall(r"\.privacy-note\s*\{([^}]*)\}", css)
    assert len(rules) == 1
    decls = dict(
        part.strip().split(":", 1) for part in rules[0].split(";") if part.strip()
    )
    body = re.search(r"(?:^|\n)body\{[^}]*font:(\d+(?:\.\d+)?)px", css)
    assert body
    size = re.fullmatch(r"(\d*\.?\d+)rem", decls["font-size"])
    assert size
    px = float(size.group(1)) * 16
    assert 12 <= px < float(body.group(1))
    for hidden in ("display", "visibility", "opacity", "position", "height", "max-height", "clip", "clip-path"):
        assert hidden not in decls
    html = (site / "daily-sweeps" / "index.html").read_text(encoding="utf-8")
    assert re.findall(r"<p[^>]*privacy-note[^>]*>", html) == ['<p class="privacy-note">']
