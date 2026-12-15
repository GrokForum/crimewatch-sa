"""RFC-021: accused private people and junior police officers get initials or a
description, public figures keep the 10 December exemption, and source link
text falls back to the outlet and a date.

The accused-person check here is a test-level regression check over the wording
we publish. It is not a pipeline gate: no pipeline code detects an accused
person's name (that remains editorial review plus the automated checks that do
exist), and these tests do not change any gate.
"""
import html as htmllib
import re

import pytest

import build_site as bs
import redaction_guard
import sweeps


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("accused-notice-site") / "site")


# ------------------------------------------------------------------ notice
ACCUSED_SENTENCE = (
    'Everyone who is accused, arrested or granted bail is shown only by initials or a description, '
    'for example "a man, 34", and never by full name, unless they are a public figure such as a '
    'politician or an official; copied source headlines that name an accused politician or official '
    'stay as published, while junior police officers are not public figures and stay initials or '
    'description only.'
)
PUBLIC_FIGURE_SENTENCE = (
    "Public figures such as politicians and officials, and official police and media accounts, "
    "can be named in their public role."
)
LINK_SENTENCE = (
    "Where an item is about a private person, an accused person, a child or a child who has died, "
    "our link text is the outlet and a date only, and the link itself stays."
)
CHECKS_SENTENCE = (
    "These rules are applied through editorial review and independent privacy review, with "
    "automated checks for children's details, addresses, family members and places."
)


def test_notice_and_method_page_state_the_accused_rule(site):
    daily = htmllib.unescape((site / "daily-sweeps" / "index.html").read_text())
    method = htmllib.unescape((site / "method" / "index.html").read_text())
    for text in (daily, method):
        assert ACCUSED_SENTENCE in text
        assert "A charge, an arrest or bail is what was alleged or ordered, not proof of guilt." in text
        assert "People convicted by a court may be named, unless naming them could identify a child victim." in text
        assert "Child victims, including children who have died, are never named" in text
        assert "Source links are always kept and never dropped." in text
        assert LINK_SENTENCE in text
        assert CHECKS_SENTENCE in text
        # The 10 December public-figure exemption stays.
        assert PUBLIC_FIGURE_SENTENCE in text
        assert "can be named unless accused" not in text
        assert "including politicians, officials and police officers" not in text
    # Both method-page bullets on public figures and officials carry the same sentence.
    assert method.count(PUBLIC_FIGURE_SENTENCE) == 2


# ------------------------------------------------------------------ accused people
# Junior police ranks are not public figures. Politicians and officials are.
JUNIOR_ROLE = (
    r"(?:constable|lance\s+sergeant|sergeant|warrant\s+officer|police\s+officer|"
    r"police\s+constable|reservist)"
)
PUBLIC_ROLE = (
    r"(?:deputy\s+minister|minister|mayor|councillor|premier|mec|mp|mpl|"
    r"official|commissioner|director|brigadier|major-general|lieutenant-general|general)"
)
ACCUSED = re.compile(
    r"(?i)\b(?:was|were|is|are|been|being|who)\b[^.]{0,40}\b(?:arrested|charged|accused|remanded|suspected|granted bail)\b"
    r"|\b(?:accused|charged|arrested|remanded|suspected)\b"
)
NAMED_JUNIOR = re.compile(rf"\b(?i:{JUNIOR_ROLE})\s+(?P<name>(?:[A-Z][a-z’'\-]+\s+){{0,2}}[A-Z][a-z’'\-]+)")
NAMED_PUBLIC = re.compile(rf"\b(?i:{PUBLIC_ROLE}),?\s+(?P<name>(?:[A-Z][a-z’'\-]+\s+){{0,2}}[A-Z][a-z’'\-]+)")


def _named_before_accusation(rx: re.Pattern, text: str) -> bool:
    """True when a role word matched by rx is followed by a personal name that
    is the subject of an arrest, charge, accusation or bail in the same
    sentence (initials or a description pass). A named person who only reports
    or comments on an arrest is not flagged."""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for m in rx.finditer(sentence):
            words = m.group("name").split()
            if not any(redaction_guard._looks_like_person_name(w) for w in words):
                continue
            if ACCUSED.search(sentence[m.end():m.end() + 90]):
                return True
    return False


def names_accused_junior_officer(text: str) -> bool:
    return _named_before_accusation(NAMED_JUNIOR, text)


def names_accused_public_figure(text: str) -> bool:
    return _named_before_accusation(NAMED_PUBLIC, text)


@pytest.mark.parametrize("text", [
    "Sergeant Thabo Example was arrested on a charge of corruption.",
    "Constable Jane Example, who is accused of fraud, appeared in court.",
    "A police officer, Warrant Officer Example, was granted bail of R10,000.",
])
def test_full_name_of_an_accused_junior_police_officer_is_detected(text):
    assert names_accused_junior_officer(text)


@pytest.mark.parametrize("text", [
    "A police sergeant, 41, was arrested on a charge of corruption.",
    "A constable, T.E., who is accused of fraud, appeared in court.",
    "A junior police officer was granted bail of R10,000.",
])
def test_junior_officer_initials_or_a_description_pass(text):
    assert not names_accused_junior_officer(text)


@pytest.mark.parametrize("text", [
    "Councillor Jane Example, who is accused of fraud, appeared in court.",
    "Minister Example was granted bail of R10,000.",
    "A former provincial official, John Example, was arrested on corruption charges.",
])
def test_an_accused_politician_or_official_may_be_named(text):
    # Public figures keep the 10 December exemption, so a full name is allowed
    # and is not treated as a junior-officer breach.
    assert names_accused_public_figure(text)
    assert not names_accused_junior_officer(text)


def test_a_named_official_who_only_comments_on_an_arrest_is_not_flagged():
    text = "The Acting National Commissioner, Lieutenant General Example Person, referred to the arrest of a person of interest."
    assert not names_accused_junior_officer(text)
    assert not names_accused_public_figure(text)


def test_published_items_show_no_accused_junior_officer_by_name():
    catalog = sweeps.load()
    bad = []
    for day in catalog["days"]:
        for item in day["items"]:
            text = " ".join([item["title"], item["summary"]])
            if names_accused_junior_officer(text):
                bad.append(item["id"])
    assert bad == []


# ------------------------------------------------------------------ link text
ITEM_ABOUT_AN_ACCUSED = {
    "title": "High court grants bail to an accused businessman",
    "place": "Pretoria, Gauteng",
    "summary": "A man was granted bail on a charge of fraud.",
}
ITEM_STATS = {"title": "Quarterly figures", "place": "South Africa", "summary": "Murder count per 100,000."}
NEUTRAL_STATS = {"title": "Quarterly release", "place": "South Africa", "summary": "The release was published."}


def test_link_text_is_outlet_and_url_date_when_the_url_names_someone():
    src = {"title": "TimesLIVE", "url": "https://www.timeslive.co.za/news/2026-12-03-high-court-dismisses-jane-example-bail-appeal/"}
    text = sweeps.source_link_text(ITEM_ABOUT_AN_ACCUSED, src, "2026-12-04")
    assert text == "TimesLIVE, 3 December 2026"
    assert "example" not in text.lower()


def test_link_text_falls_back_to_the_edition_date_and_drops_a_headline():
    src = {"title": "High Court dismisses Jane Example's second bail appeal", "url": "https://www.timeslive.co.za/news/x"}
    text = sweeps.source_link_text(ITEM_ABOUT_AN_ACCUSED, src, "2026-12-04")
    assert text == "timeslive.co.za, 4 December 2026 edition"
    assert "Example" not in text


def test_link_text_keeps_the_outlet_when_the_title_carries_a_date_and_a_name():
    src = {"title": "News24, 19 Nov 2026, quoting a named spokesperson", "url": "https://www.news24.com/x-20261119-1144"}
    assert sweeps.source_link_text(ITEM_ABOUT_AN_ACCUSED, src, "2026-11-20") == "News24, 19 November 2026"


def test_link_text_is_unchanged_for_an_item_with_no_person_in_it():
    src = {"title": "SAPS", "url": "https://www.saps.gov.za/x"}
    assert sweeps.source_link_text(NEUTRAL_STATS, src, "2026-12-04") == "SAPS"


def test_built_page_masks_link_text_but_keeps_every_link(site):
    catalog = sweeps.load()
    page = (site / "daily-sweeps" / "index.html").read_text()
    stamp = re.compile(r"^.+, \d{1,2} [A-Z][a-z]+ 20\d\d( edition)?$")
    articles = {}
    for m in re.finditer(r'<article class="sweep-item" data-id="([^"]+)">(.*?)</article>', page, re.S):
        articles[m.group(1)] = m.group(2)
    masked = 0
    for day in catalog["days"]:
        for item in day["items"]:
            body = articles[item["id"]]
            for src in item["sources"]:
                anchor = re.search(
                    r'<a href="' + re.escape(htmllib.escape(src["url"])) + r'" rel="noopener noreferrer">(.*?)</a>', body)
                assert anchor, ("source link dropped", item["id"])
                shown = htmllib.unescape(anchor.group(1))
                if sweeps.masks_link_text(item):
                    masked += 1
                    assert stamp.match(shown), (item["id"], shown)
                else:
                    assert shown == src["title"], (item["id"], shown)
    assert masked > 0


def test_payload_titles_match_the_page_link_text():
    catalog = sweeps.load()
    pay = sweeps.payload(catalog)
    for day, pday in zip(catalog["days"], pay["days"]):
        for item, pitem in zip(day["items"], pday["items"]):
            for src, psrc in zip(item["sources"], pitem["sources"]):
                assert psrc["url"] == src["url"]
                assert psrc["title"] == sweeps.source_link_text(item, src, day["date"])
