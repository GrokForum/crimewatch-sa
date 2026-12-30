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


def normalize(text):
    text = html.unescape(unicodedata.normalize("NFKC", text))
    text = re.sub(r"<[^>]+>", " ", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = text.replace("’", "'").casefold()
    return re.sub(r"[\s\-]+", " ", text)


def removed_phrases(text):
    normalized = normalize(text)
    return [phrase for phrase in REMOVED if normalize(phrase) in normalized]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("CW_INDEXABLE", raising=False)
        return bs.build(tmp_path_factory.mktemp("public-wording-site") / "site")


def test_generated_site_does_not_repeat_corrected_wording(site):
    failures = {}
    paths = [site / "data/geo-ref.lock.json", site / "method/index.html"]
    for path in paths:
        found = removed_phrases(path.read_text(encoding="utf-8"))
        if found:
            failures[path.relative_to(site).as_posix()] = len(found)
    assert not failures


@pytest.mark.parametrize("name", ["geo-ref.lock.json", "README.md", "pipeline/README.md"])
def test_documentation_does_not_repeat_corrected_wording(name):
    assert not removed_phrases((ROOT / name).read_text(encoding="utf-8"))


def test_factual_methodology_and_privacy_rules_remain(site):
    method = html.unescape((site / "method/index.html").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "AI research assistants" in method
    assert "Where a bot derived a number, the page says it is arithmetic from the official counts and shows the inputs." in method
    assert "AI-derived arithmetic from the official counts" in readme
    section = method.split("<h2>Privacy rules</h2>", 1)[1].split("</ol>", 1)[0]
    assert [html.unescape(x) for x in re.findall(r"<li>(.*?)</li>", section, re.S)] == content.PRIVACY_RULES
    assert len(content.PRIVACY_RULES) == 10


@pytest.mark.parametrize("phrase", REMOVED)
def test_corrected_phrase_detection_handles_text_variants(phrase):
    assert removed_phrases(phrase.upper().replace(" ", "\n  "))
    assert removed_phrases("<p>" + phrase.replace(" ", "<span> </span>") + "</p>")
    assert not removed_phrases("Agricultural workers and a heat wave were mentioned in the cited report.")
