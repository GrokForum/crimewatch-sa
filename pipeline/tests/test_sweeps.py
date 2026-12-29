"""Tests for the daily-sweep catalog, page and site gate."""
import json
from pathlib import Path

import pytest

import build_site as bs
import site_gate as sg
import minor_guard
import sweeps


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("sweeps-site") / "site")


@pytest.fixture
def site_copy(site, tmp_path):
    import shutil
    dst = tmp_path / "site"
    shutil.copytree(site, dst)
    return dst


DISCLAIMER = (
    "We may link to an external site that itself publishes personal information. We do not control other sites. If a link on this site leads to personal information that should not be public, tell us at privacy@grokforum.site and we will review the link."
)


def test_committed_catalog_loads():
    catalog = sweeps.load()
    assert catalog["disclaimer"] == DISCLAIMER
    dates = [d["date"] for d in catalog["days"]]
    assert dates == sorted(dates, reverse=True)
    assert "2026-11-20" in dates and "2026-11-21" in dates
    for day in catalog["days"]:
        for item in day["items"]:
            assert item["sources"], item["id"]
            for h in item.get("handles") or []:
                assert h["role"] in sweeps.PUBLISHABLE_ROLES


def test_item_without_source_is_refused():
    catalog = sweeps.load()
    catalog["days"][0]["items"].append({
        "id": "no-source",
        "kind": "news",
        "title": "Untitled",
        "summary": "A farmer and his wife were attacked.",
        "sources": [],
    })
    fails = sweeps.validate(catalog)
    assert any("every fact needs a reference" in f for f in fails)


def test_private_handle_is_refused():
    catalog = sweeps.load()
    catalog["days"][0]["items"].append({
        "id": "private-handle",
        "kind": "news",
        "title": "A resident reports an incident",
        "summary": "A farmer and his wife were attacked.",
        "handles": [{"handle": "SomeNeighbour", "role": "private", "display": "@SomeNeighbour"}],
        "sources": [{"title": "SAPS", "url": "https://www.saps.gov.za/services/crimestats.php"}],
    })
    fails = sweeps.validate(catalog)
    assert any("not publishable" in f for f in fails)


def test_unlisted_x_handle_url_is_refused():
    catalog = sweeps.load()
    catalog["days"][0]["items"].append({
        "id": "bad-x",
        "kind": "x-pulse",
        "title": "Pulse",
        "summary": "An unlisted private account is not cited on our page.",
        "handles": [{"handle": "SAPoliceService", "role": "police", "display": "@SAPoliceService"}],
        "sources": [{"title": "unlisted", "url": "https://x.com/SomePrivateUser/status/1"}],
    })
    fails = sweeps.validate(catalog)
    assert any("not a publishable handle" in f for f in fails)


def test_disclaimer_typo_is_refused():
    catalog = sweeps.load()
    catalog["disclaimer"] = "We are not responsible for other people's posts."
    fails = sweeps.validate(catalog)
    assert any("disclaimer" in f for f in fails)


def test_email_in_catalog_is_refused():
    catalog = sweeps.load()
    catalog["days"][0]["summary"] = "Contact a***@example.com for more."
    # Use a real-looking pattern; popia EMAIL_RE will match example.com
    catalog["days"][0]["summary"] = "Write to victim@example.com for more."
    fails = sweeps.validate(catalog)
    assert any("email pattern" in f for f in fails)


def test_daily_sweeps_page_has_controls_and_disclaimer(site):
    html = (site / "daily-sweeps" / "index.html").read_text()
    assert 'id="sweep-day"' in html
    assert 'for="sweep-day"' in html
    assert 'id="sweep-handle"' in html
    assert "Search sweeps by handle" in html
    assert 'role="search"' in html
    assert 'aria-live="polite"' in html
    assert DISCLAIMER in html
    assert "a farmer and his wife" in html
    assert "Public figures such as politicians and officials, and official police and media accounts, can be named in their public role." in html
    assert "DRAFT" in html
    assert "noindex" in html
    assert "default-src 'none'" in html
    assert "script-src 'self'" in html
    assert 'src="/assets/sweeps.js"' in html
    assert 'src="/assets/sweeps-data.js"' in html
    assert 'id="sweep-results"' in html
    # Build-time editions are in the HTML (usable without JavaScript).
    assert "2026-11-21" in html
    assert "Worcester" in html
    assert "https://x.com/SAPoliceService/status/2124081562438303853" in html
    assert "@SAPoliceService" in html
    # No submitting form (CSP form-action 'none').
    assert "<form" not in html.lower()


ALL_PAGES = [
    "index.html",
    "heat-map/index.html",
    "trends/index.html",
    "stations/index.html",
    "high-profile/index.html",
    "media-gap/index.html",
    "daily-sweeps/index.html",
    "method/index.html",
    "privacy/index.html",
    "404.html",
]


def test_disclaimer_is_on_every_page(site):
    for rel in ALL_PAGES:
        text = (site / rel).read_text()
        assert DISCLAIMER in text, rel


def test_method_page_states_t704u_rule(site):
    text = (site / "method" / "index.html").read_text()
    assert "a farmer and his wife" in text
    assert DISCLAIMER in text
    assert "Public figures such as politicians and officials, and official police and media accounts, can be named in their public role." in text
    assert "Every fact has a reference" in text


def test_sweeps_data_payload_and_gate(site):
    text = (site / "assets" / "sweeps-data.js").read_text()
    assert text.startswith("window.CW_SWEEPS = ")
    data = json.loads(text[len("window.CW_SWEEPS = "):].rstrip().rstrip(";"))
    assert data["disclaimer"] == DISCLAIMER
    assert data["days"][0]["date"] >= data["days"][-1]["date"]
    fails = sg.check_site(site)
    assert fails == []


def test_home_and_nav_link_to_daily_sweeps(site):
    home = (site / "index.html").read_text()
    assert 'href="/daily-sweeps/"' in home
    assert 'aria-current="page"' in (site / "daily-sweeps" / "index.html").read_text()

def test_empty_days_use_lean_summary():
    catalog = sweeps.load()
    empty = [d for d in catalog["days"] if not d["items"]]
    assert empty, "fixture should include lean days"
    for day in empty:
        assert day["summary"] == sweeps.LEAN_EMPTY_SUMMARY, day["date"]


def test_empty_day_unsourced_summary_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if not day["items"]:
            day["summary"] = "A serious incident in a named town was reported, with no fetched source."
            date = day["date"]
            break
    else:
        raise AssertionError("no empty day in fixture")
    fails = sweeps.validate(catalog)
    assert any("generic lean summary" in f and date in f for f in fails), fails


def test_process_wording_in_item_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " This was not recorded in the notes."
            ident = day["items"][0]["id"]
            break
    else:
        raise AssertionError("no sourced day in fixture")
    fails = sweeps.validate(catalog)
    assert any("operational wording" in f and ident in f for f in fails), fails


def test_gate_flags_missing_disclaimer_on_sweeps_page(site_copy):
    path = site_copy / "daily-sweeps" / "index.html"
    path.write_text(path.read_text().replace(DISCLAIMER, "Disclaimer removed."))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("disclaimer" in f and "daily-sweeps" in f for f in fails), fails


def test_gate_flags_missing_disclaimer_on_any_html_page(site_copy):
    path = site_copy / "404.html"
    path.write_text(path.read_text().replace(DISCLAIMER, "Disclaimer removed."))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("disclaimer" in f and "404.html" in f for f in fails), fails


def test_gate_flags_missing_disclaimer_in_sweeps_data(site_copy):
    path = site_copy / "assets" / "sweeps-data.js"
    path.write_text(path.read_text().replace(DISCLAIMER, "Disclaimer removed."))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("disclaimer" in f and "sweeps-data" in f for f in fails), fails

def test_committed_catalog_has_no_minor_exact_ages():
    catalog = sweeps.load()
    for day in catalog["days"]:
        assert not sweeps.has_minor_age(day.get("summary") or ""), day["date"]
        assert not minor_guard.has_person_grade(day.get("summary") or ""), day["date"]
        for item in day["items"]:
            for part in (item.get("title"), item.get("place"), item.get("summary")):
                assert not sweeps.has_minor_age(part or ""), (item["id"], part)
                assert not minor_guard.has_person_grade(part or ""), (item["id"], part)
            for src in item.get("sources") or []:
                title = src.get("title") or ""
                assert not sweeps.has_minor_age(title), item["id"]
                assert not minor_guard.has_person_grade(title), item["id"]


def test_minor_exact_age_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " A 17-year-old boy was wounded."
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("exact age of a person under 18" in f and ident in f for f in fails), fails


def test_worded_minor_age_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " A two-year-old girl was wounded."
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("exact age of a person under 18" in f and ident in f for f in fails), fails


@pytest.mark.parametrize("phrase", [
    "age 12",
    "12 y/o",
    "12 y.o.",
    "a 24-month-old infant",
    "aged 24 months",
    "215 months old",
])
def test_additional_minor_age_forms_are_refused(phrase):
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += f" A person ({phrase}) was wounded."
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("exact age of a person under 18" in f and ident in f for f in fails), (phrase, fails)


@pytest.mark.parametrize("phrase", [
    "age 18",
    "18 y/o",
    "18 y.o.",
    "216 months old",
])
def test_adult_age_forms_are_allowed(phrase):
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += f" A person ({phrase}) was arrested."
            break
    assert sweeps.validate(catalog) == [], phrase


def test_adult_exact_age_is_allowed():
    catalog = sweeps.load()
    # The committed Botshabelo item keeps an adult age; 18+ must pass.
    blob = " ".join(
        item["summary"]
        for day in catalog["days"]
        for item in day["items"]
    )
    assert "48-year-old" in blob or "21-year-old" in blob
    assert sweeps.validate(catalog) == []
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " An 18-year-old man was arrested."
            break
    assert sweeps.validate(catalog) == []


def test_publisher_url_slug_age_is_not_our_wording():
    catalog = sweeps.load()
    # A fetched source URL may itself contain an age in the slug.
    assert any(
        "2-year-old" in (src.get("url") or "")
        for day in catalog["days"]
        for item in day["items"]
        for src in item.get("sources") or []
    )
    assert sweeps.validate(catalog) == []


@pytest.mark.parametrize("phrase", [
    "noted on the Hub",
    "an operational note was filed",
    "see the Hub",
    "see the notes",
    "an internal draft",
    "a private draft page",
])
def test_process_phrase_variants_are_refused(phrase):
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += f" ({phrase}.)"
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("operational wording" in f and ident in f for f in fails), (phrase, fails)


def test_internal_affairs_wording_is_allowed():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " An internal affairs inquiry followed."
            break
    assert sweeps.validate(catalog) == []


def test_sourced_day_summary_cannot_add_unsourced_place():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["summary"] += " A tavern shooting in Atlantis was also reported."
            date = day["date"]
            break
    else:
        raise AssertionError("no sourced day in fixture")
    fails = sweeps.validate(catalog)
    assert any("unsourced incident detail" in f and date in f for f in fails), fails


def test_sourced_day_summary_cannot_add_lowercase_unsourced_place():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["summary"] += " a tavern shooting in atlantis was also reported."
            date = day["date"]
            break
    else:
        raise AssertionError("no sourced day in fixture")
    fails = sweeps.validate(catalog)
    assert any("unsourced incident detail" in f and date in f for f in fails), fails


def test_protected_source_flag_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["sources"][0]["protected"] = True
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("protected-post links are refused" in f and ident in f for f in fails), fails


def test_protected_handle_status_url_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            item = day["items"][0]
            item["handles"] = [{
                "handle": "News24",
                "role": "media",
                "display": "@News24",
                "protected": True,
            }]
            item["sources"] = [{
                "title": "a protected post",
                "url": "https://x.com/News24/status/1",
            }]
            ident = item["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("protected-post links are refused" in f and ident in f for f in fails), fails


def test_known_protected_handle_status_url_is_refused():
    catalog = sweeps.load()
    handle = next(iter(sweeps.KNOWN_PROTECTED_HANDLES))
    for day in catalog["days"]:
        if day["items"]:
            item = day["items"][0]
            item["handles"] = [{
                "handle": handle,
                "role": "media",
                "display": f"@{handle}",
            }]
            item["sources"] = [{
                "title": "a protected post",
                "url": f"https://x.com/{handle}/status/1",
            }]
            ident = item["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("protected-post links are refused" in f and ident in f for f in fails), fails


@pytest.mark.parametrize("phrase", [
    "child (15)",
    "teen (15)",
    "the child, 7,",
    "eighteen-month-old",
    "two hundred and fifteen months old",
    "a 10-week-old baby",
    "seven days old",
])
def test_catalog_refuses_bare_and_worded_minor_ages(phrase):
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += f" A person ({phrase}) was wounded."
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("exact age of a person under 18" in f and ident in f for f in fails), (phrase, fails)


def test_day_summary_minor_age_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        day["summary"] += " A child (15) was also reported."
        date = day["date"]
        break
    fails = sweeps.validate(catalog)
    assert any("exact age of a person under 18" in f and date in f for f in fails), fails


def test_grade_tied_to_person_is_refused():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " A Grade 12 learner was arrested."
            ident = day["items"][0]["id"]
            break
    fails = sweeps.validate(catalog)
    assert any("school grade tied to a person" in f and ident in f for f in fails), fails


def test_community_hub_is_allowed():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " A community hub opened nearby."
            break
    assert sweeps.validate(catalog) == []


def test_the_community_hub_is_allowed():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " The community hub issued a statement."
            break
    assert sweeps.validate(catalog) == []


def test_sentence_length_is_allowed():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " He was sentenced to 7 years in prison."
            break
    assert sweeps.validate(catalog) == []


def test_known_protected_handles_come_from_repo_evidence():
    # Grow KNOWN_PROTECTED_HANDLES only from evidence already in the repo.
    rfc = (sweeps.ROOT / "changes" / "RFC-005.md").read_text()
    assert sweeps.KNOWN_PROTECTED_HANDLES == frozenset({"wicks_jeff"})
    for handle in sweeps.KNOWN_PROTECTED_HANDLES:
        assert handle in rfc or f"@{handle}" in rfc


@pytest.mark.parametrize("phrase", [
    "remain in custody",
    "is in hospital",
    "is in court",
    "in connection with",
    "in which",
])
def test_day_summary_in_custody_and_similar_are_allowed(phrase):
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["summary"] += f" the suspect {phrase} the official notice."
            break
    else:
        raise AssertionError("no sourced day in fixture")
    assert sweeps.validate(catalog) == [], phrase


def test_the_hub_of_the_community_is_allowed():
    catalog = sweeps.load()
    for day in catalog["days"]:
        if day["items"]:
            day["items"][0]["summary"] += " It was the hub of the community."
            break
    assert sweeps.validate(catalog) == []


def test_community_hub_separator_variants_are_allowed():
    for sep in (" ", "-", "\u2013", "\u00a0", "."):
        catalog = sweeps.load()
        for day in catalog["days"]:
            if day["items"]:
                day["items"][0]["summary"] += f" A community{sep}hub opened nearby."
                break
        else:
            raise AssertionError("no sourced day in fixture")
        assert sweeps.validate(catalog) == [], ascii(sep)


def test_backfilled_sweep_days_have_cited_items():
    catalog = sweeps.load()
    by_date = {d["date"]: d for d in catalog["days"]}
    expected = {
        "2026-11-21": {"2026-11-21-van-rooyens-gate": "Alleged"},
        "2026-11-23": {"2026-11-23-khayelitsha": "Established"},
        "2026-11-25": {
            "2026-11-25-senior-police-official": "Alleged",
            "2026-11-25-esikhawini-lab": "Established",
        },
        "2026-11-26": {
            "2026-11-26-mkhwanazi-hawks": "Established",
            "2026-11-26-inanda-shootout": "Established",
        },
        "2026-11-27": {"2026-11-27-detectives-committee": "Established"},
        "2026-11-28": {
            "2026-11-28-cabinet-q2": "Proven",
            "2026-11-28-kieswetter-commission": "Alleged",
        },
        "2026-11-29": {
            "2026-11-29-hawks-head": "Proven",
            "2026-11-29-hawks-bribe": "Alleged",
        },
    }
    for date, wanted in expected.items():
        assert date in by_date, date
        got = {item["id"]: item for item in by_date[date]["items"]}
        missing = set(wanted) - set(got)
        assert not missing, (date, missing)
        for ident, label in wanted.items():
            assert got[ident]["sources"], ident
            assert got[ident]["label"] == label, (ident, got[ident]["label"])
    for date in ("2026-11-22", "2026-11-24", "2026-11-30"):
        assert by_date[date]["items"] == []
        assert by_date[date]["summary"] == sweeps.LEAN_EMPTY_SUMMARY
