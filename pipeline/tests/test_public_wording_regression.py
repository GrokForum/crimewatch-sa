"""Previously corrected wording stays out of the generated site and documentation."""
import base64
import html
import re
import unicodedata
from pathlib import Path

import pytest

import build_site as bs
import site_content as content

ROOT = Path(__file__).resolve().parents[2]

# Encoded so this test does not itself republish the corrected wording.
REMOVED = [
    base64.b64decode(value).decode()
    for value in [
        'd2F2ZSAyIHNoYXJlZCBncm91bmR3b3Jr',
        'c291cmNlIHJldmlld2Vycw==',
        'aW5kZXBlbmRlbnQgY3JpdGlj',
        'ZXh0ZXJuYWwgYXVkaXRvcg==',
        'YWR2aXNvcnkgYW5kIGRvZXNuJ3QgYmxvY2sgcHVibGlzaGluZw==',
        'bm90IG1lcmdlZCB3aXRob3V0IGluZGVwZW5kZW50IHByaXZhY3kgcmV2aWV3',
    ]
]


TAG = re.compile(r"<!--.*?-->|</?[A-Za-z][^>]*>|<![^>]*>", re.S)
INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em",
    "font", "i", "kbd", "mark", "q", "s", "samp", "small", "span", "strong",
    "sub", "sup", "time", "u", "var", "wbr",
}


def remove_invisible(text):
    return "".join(
        c for c in text
        if unicodedata.category(c) != "Cf" and c not in "\u034f\u180e"
    )


def normalize(text, tags="space"):
    text = remove_invisible(unicodedata.normalize("NFKC", text))
    while True:
        decoded = remove_invisible(html.unescape(unicodedata.normalize("NFKC", text)))
        if decoded == text:
            break
        text = decoded

    def replacement(match):
        tag = match.group(0)
        if tags == "remove":
            return ""
        if tags == "inline":
            name = re.match(r"</?([A-Za-z][\w:-]*)", tag)
            if name and (name.group(1).casefold() in INLINE_TAGS):
                return ""
            if tag.startswith("<!--"):
                return ""
        return " "

    text = TAG.sub(replacement, text)
    text = remove_invisible(text).replace("’", "'").casefold()
    return re.sub(r"[\s\-]+", " ", text).strip()


def removed_phrases(text):
    variants = [normalize(text, mode) for mode in ("space", "inline", "remove")]
    return [
        phrase for phrase in REMOVED
        if any(normalize(phrase) in variant for variant in variants)
    ]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("CW_INDEXABLE", raising=False)
        return bs.build(tmp_path_factory.mktemp("public-wording-site") / "site")


BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico",
    ".woff", ".woff2", ".ttf", ".otf",
}


def scan_generated_files(root):
    failures = {}
    checked = set()
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            if path.suffix.lower() in BINARY_SUFFIXES:
                continue
            raise
        checked.add(relative)
        found = removed_phrases(text)
        if found:
            failures[relative] = len(found)
    return checked, failures


def test_generated_site_does_not_repeat_corrected_wording(site):
    checked, failures = scan_generated_files(site)
    expected = {
        path.relative_to(site).as_posix()
        for path in Path(site).rglob("*")
        if path.is_file() and path.suffix.lower() not in BINARY_SUFFIXES
    }
    assert {"data/geo-ref.lock.json", "method/index.html", "index.html"} <= checked
    assert expected <= checked
    assert not failures


def test_scan_detects_wording_in_other_generated_text_files(tmp_path):
    names = ["other/index.html", "data/other.json", "assets/other.js",
             "assets/other.css", "other.txt", "other.xml", "OTHER.MD"]
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        phrase = REMOVED[1]
        path.write_text(phrase[:8] + "<span></span>" + phrase[8:], encoding="utf-8")
    checked, failures = scan_generated_files(tmp_path)
    assert checked == set(names)
    assert set(failures) == set(names)


@pytest.mark.parametrize("name", ["geo-ref.lock.json", "README.md", "pipeline/README.md"])
def test_documentation_does_not_repeat_corrected_wording(name):
    assert not removed_phrases((ROOT / name).read_text(encoding="utf-8"))


def test_factual_methodology_and_privacy_rules_remain(site):
    method = html.unescape((site / "method/index.html").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "AI research assistants" in method
    assert "Where a bot derived a number, the page says it is arithmetic from the official counts and shows the inputs." in method
    assert "AI-derived arithmetic from the official counts" in readme
    assert '<a href="/privacy/">' in method.split("<h2>Privacy rules and visitors</h2>", 1)[1].split("<h2>", 1)[0]
    privacy = html.unescape((site / "privacy/index.html").read_text(encoding="utf-8"))
    section = privacy.split('<section id="shared-privacy">', 1)[1].split("<h3>Privacy rules for watch sites</h3>", 1)[1].split("</ol>", 1)[0]
    assert [html.unescape(x) for x in re.findall(r"<li>(.*?)</li>", section, re.S)] == content.PRIVACY_RULES
    assert len(content.PRIVACY_RULES) == 10


@pytest.mark.parametrize("phrase", REMOVED)
def test_corrected_phrase_detection_handles_text_variants(phrase):
    assert removed_phrases(phrase.upper().replace(" ", "\n  "))
    assert removed_phrases("<p>" + phrase.replace(" ", "<span> </span>") + "</p>")
    assert not removed_phrases("Agricultural workers and a heat wave were mentioned in the cited report.")


@pytest.mark.parametrize("index", range(len(REMOVED)))
def test_corrected_phrase_detection_handles_split_inline_tags(index):
    phrase = REMOVED[index]
    for i in range(1, len(phrase)):
        if phrase[i - 1] == " " or phrase[i] == " ":
            continue
        split = phrase[:i] + "<span></span>" + phrase[i:]
        assert normalize(phrase) in [normalize(p) for p in removed_phrases(split)]
    split = phrase[:2] + '<SPAN class="x">' + phrase[2] + "</SPAN>" + phrase[3:]
    encoded = "".join("&#" + str(ord(c)) + ";" for c in phrase[:3])
    variant = encoded + "\u200b" + phrase[3:5] + "&lt;em&gt;&lt;/em&gt;" + phrase[5:]
    assert removed_phrases(split.upper())
    assert removed_phrases(variant.upper().replace(" ", "\n  "))
    assert removed_phrases("<p>Before</p><p>" + phrase.replace(" ", "</p><p>") + "</p>")


def test_remaining_method_wording_is_allowed(site):
    allowed = [
        "AI research assistants working under a human owner draft the figures and the code.",
        "Every figure links to its source, and its fact label indicates what the cited evidence supports.",
        "Content that names a private person is not published without an independent privacy check.",
        "Where a bot derived a number, the page says it is arithmetic from the official counts and shows the inputs.",
    ]
    for text in allowed + list(content.METHOD_RULES) + list(content.CHECKS_TEXT):
        assert not removed_phrases(text)
    assert not removed_phrases((Path(site) / "method/index.html").read_text(encoding="utf-8"))
