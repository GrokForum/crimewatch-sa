"""The method page publishes the ten shared watch-site privacy rules verbatim
as a numbered list under "Privacy rules" (owner GO 15 Dec 2026).

The expected text is kept here, word for word, so the test does not depend on
any file outside the repository.
"""
import html as htmllib
import re

import build_site as bs
import site_content as C

TEN_RULES = [
    "Politicians, officials and very public figures are named in their public role, with sources, even when they're accused or caught up in a scandal over public funds. The same rule applies on every site.",
    "People convicted by a court may be named.",
    "Private people who are accused, arrested or out on bail get initials or a description, like \"a man, 34\". Junior police officers count as private people here.",
    "Children are never named and their school is never given, whether they're a victim, a witness or accused, living or dead. We only link the article.",
    "Dead adults may be named the way the source names them.",
    "Places stay at town or police-station level, with no suburb, village, street, farm name or mall.",
    "Private people are never doxxed. That means no home address, phone, email, ID number, account details or family members.",
    "Source links are always kept and never dropped. If a link's address or headline breaks these rules, only our link text changes, to the outlet and date.",
    "Claims stay marked Alleged until they're proven or a court rules, and every fact has a source.",
    "Anything naming a private person gets a privacy review before it's published. Corrections and removal requests go to privacy@grokforum.site.",
]


def test_privacy_rules_constant_matches_the_ten_rules():
    assert C.PRIVACY_RULES == TEN_RULES


def test_privacy_page_lists_all_ten_privacy_rules_verbatim(tmp_path):
    site = bs.build(tmp_path / "site")
    page = (site / "privacy" / "index.html").read_text()
    m = re.search(r'<section id="shared-privacy">.*?<ol>(.*?)</ol>', page, re.S)
    assert m, "privacy page has no numbered shared privacy rules list"
    got = [htmllib.unescape(x) for x in re.findall(r"<li>(.*?)</li>", m.group(1), re.S)]
    assert got == TEN_RULES
