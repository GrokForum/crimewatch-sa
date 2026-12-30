"""RFC-012: fresh non-daily pages, freshness stamps, method fingerprint,
quarterly SAPS check and the journalism privacy rule."""
import copy
import json
import re
import shutil
from datetime import date

import pytest

import build_site as bs
import fresh_pages as F
import minor_guard
import redaction_guard as rg
import site_content as C
import site_gate as sg
import sweeps
import verify_workbook as vw

ROOT = bs.ROOT
HP = json.loads((ROOT / "data" / "high_profile.json").read_text(encoding="utf-8"))
MG = json.loads((ROOT / "data" / "media_gap.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
CITATIONS = sweeps.citation_urls(sweeps.load())
# Row counts of the static lists migrated out of site_content.py (no silent drop).
MIGRATED_SECTIONS = {
    "murder": ("Murder", 4),
    "rape-sexual-offences": ("Rape and sexual offences", 6),
    "gbv": ("Gender-based violence", 4),
    "kidnapping": ("Kidnapping", 2),
    "gang-violence-wc": ("Gang violence (Western Cape)", 4),
    "farm-rural": ("Farm and rural violence", 7),
    "political-killings": ("Political killings", 3),
    "wildlife": ("Rhino and other wildlife crime", 4),
}
NEW_ENTRIES = {
    "farm-afriforum-un-submission-2026-11": "farm-rural",
    "gang-operation-prosper-2026-12": "gang-violence-wc",
    "kidnapping-orange-farm-initiation-2026-12": "kidnapping",
    "kidnapping-north-west-initiation-2026-12": "kidnapping",
}
NON_DAILY = ["index.html", "heat-map/index.html", "trends/index.html", "stations/index.html",
             "high-profile/index.html", "media-gap/index.html", "method/index.html"]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("fresh") / "site")


@pytest.fixture
def site_copy(site, tmp_path):
    dst = tmp_path / "site"
    shutil.copytree(site, dst)
    return dst


def hp_fails(doc, today=None):
    return F.validate_high_profile(doc, reviewed_urls=CITATIONS, today=today)


def mg_fails(doc, today=None):
    return F.validate_media_gap(doc, reviewed_urls=CITATIONS, today=today)


def first_entry(doc):
    return doc["sections"][0]["entries"][0]


def first_row(doc):
    return doc["observations"][0]["rows"][0]


def write(tmp_path, name, doc):
    p = tmp_path / name
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return p


# ------------------------------------------------------------ data files load
def test_committed_page_data_is_valid_and_dated():
    assert hp_fails(HP) == []
    assert mg_fails(MG) == []
    for doc in (HP, MG):
        assert doc["version"] == 1
        assert doc["last_checked"] == "2026-12-03"
        assert doc["last_updated"] == "2026-12-03"
    assert F.load_high_profile()["sections"]
    assert F.load_media_gap()["observations"]


def test_migrated_high_profile_rows_are_all_present():
    by_id = {s["id"]: s for s in HP["sections"]}
    assert list(by_id)[: len(MIGRATED_SECTIONS)] == list(MIGRATED_SECTIONS)
    for sid, (typ, n) in MIGRATED_SECTIONS.items():
        assert by_id[sid]["type"] == typ
        ids = {e["id"] for e in by_id[sid]["entries"]}
        for k in range(1, n + 1):
            assert f"{sid}-{k:02d}" in ids, (sid, k)
    out = HP["outcomes"]
    assert [r["crime"] for r in out["rows"]] == ["Murder", "Sexual offences", "Contact crime"]
    assert [s["id"] for s in out["sources"]] == ["saps_ar_brief", "saps_ar", "npa_ar", "nw6904"]


def test_migrated_media_gap_rows_are_all_present():
    nov = [o for o in MG["observations"] if o["period_label"] == "17–20 November 2026"]
    assert len(nov) == 1, "the 17–20 November sample stays as a dated window"
    assert [r["crime_type"] for r in nov[0]["rows"]] == [
        "Common assault and assault GBH", "Rape and sexual offences", "Murder", "Kidnapping",
        "Cash-in-transit robbery", "Farm and rural murders", "Attempted murder"]
    assert [r["driver"] for r in nov[0]["rows"]] == [
        "omission", "omission", "framing", "none fired", "framing", "framing", "omission"]
    fe = MG["factual_errors"]
    assert fe["official"]["label"] == "Proven"
    assert len(fe["items"]) == 3


def test_stale_developments_are_folded_in():
    where = {e["id"]: s["id"] for s in HP["sections"] for e in s["entries"]}
    for ident, sid in NEW_ENTRIES.items():
        assert where.get(ident) == sid, ident
    entries = {e["id"]: e for s in HP["sections"] for e in s["entries"]}
    assert "51 missing persons cases" in entries["kidnapping-orange-farm-initiation-2026-12"]["text"]
    assert "not confirmed abductions" in entries["kidnapping-orange-farm-initiation-2026-12"]["text"]
    assert "21 children" in entries["kidnapping-north-west-initiation-2026-12"]["text"]
    assert "15.4%" in entries["gang-operation-prosper-2026-12"]["text"]
    assert "UN Special Rapporteur on torture" in entries["farm-afriforum-un-submission-2026-11"]["text"]
    for ident in NEW_ENTRIES:
        for src in entries[ident]["sources"]:
            assert "id" in src or src["url"] in CITATIONS, src


def test_media_gap_windows_newest_first_and_dated():
    obs = F.load_media_gap()["observations"]
    ends = [o["period_end"] for o in obs]
    assert ends == sorted(ends, reverse=True)
    assert obs[0]["period_label"] == "30 November – 3 December 2026"


# ------------------------------------------------------------ malformed / missing
def test_missing_or_malformed_files_fail_closed(tmp_path):
    with pytest.raises(F.FreshError, match="not found"):
        F.load_high_profile(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(F.FreshError, match="not valid JSON"):
        F.load_media_gap(bad)
    with pytest.raises(F.FreshError, match="not valid JSON"):
        F.load_high_profile(bad)


def test_build_fails_closed_on_malformed_page_data(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(F, "HIGH_PROFILE_PATH", bad)
    with pytest.raises(F.FreshError):
        bs.build(tmp_path / "site")
    assert bs.main(["build_site.py", str(tmp_path / "site2")]) == 1


def test_gate_fails_closed_on_missing_page_data(site, tmp_path, monkeypatch):
    monkeypatch.setattr(F, "MEDIA_GAP_PATH", tmp_path / "missing.json")
    fails = sg.check_site(site, private_names=[])
    assert any("page data" in f and "not found" in f for f in fails), fails


@pytest.mark.parametrize("field", ["last_checked", "last_updated"])
def test_missing_freshness_date_fails(field):
    for doc, check in ((HP, hp_fails), (MG, mg_fails)):
        d = copy.deepcopy(doc)
        del d[field]
        assert check(d), field
        d = copy.deepcopy(doc)
        d[field] = "3 December 2026"
        assert any(field in f for f in check(d))
        d[field] = "2026-02-30"
        assert any(field in f for f in check(d))


def test_inverted_freshness_dates_fail():
    for doc, check in ((HP, hp_fails), (MG, mg_fails)):
        d = copy.deepcopy(doc)
        d["last_checked"], d["last_updated"] = "2026-12-01", "2026-12-03"
        assert any("inverted" in f for f in check(d))


def test_last_checked_may_move_forward_alone():
    d = copy.deepcopy(HP)
    d["last_checked"] = "2026-12-04"
    assert hp_fails(d, today=date(2026, 12, 4)) == []
    assert F.stamp_checked_updated(d) == (
        "Last checked 4 December 2026 (SAST). Last updated 3 December 2026 (SAST).")


def test_future_last_checked_and_last_updated_fail():
    today = date(2026, 12, 3)
    for doc, check in ((HP, hp_fails), (MG, mg_fails)):
        d = copy.deepcopy(doc)
        d["last_checked"] = "2026-12-04"
        assert any("future" in f and "last_checked" in f for f in check(d, today=today)), check
        d = copy.deepcopy(doc)
        d["last_checked"] = "2026-12-05"
        d["last_updated"] = "2026-12-05"
        fails = check(d, today=today)
        assert any("future" in f and "last_checked" in f for f in fails)
        assert any("future" in f and "last_updated" in f for f in fails)
        assert check(doc, today=today) == []


def test_future_quarterly_last_checked_fails():
    today = date(2026, 12, 3)
    m = copy.deepcopy(MANIFEST)
    m["quarterly_release_check"]["last_checked"] = "2026-12-04"
    assert any("future" in f and "last_checked" in f for f in F.validate_quarterly_check(m, "Jul–Sep 2026", today=today))
    assert F.validate_quarterly_check(m, "Jul–Sep 2026", today=date(2026, 12, 4)) == []


def test_future_method_last_reviewed_fails(monkeypatch):
    monkeypatch.setattr(C, "METHOD_RULES", list(C.METHOD_RULES) + ["A reviewed new rule."])
    monkeypatch.setattr(C, "METHOD_LAST_REVIEWED", "2026-12-04")
    monkeypatch.setattr(C, "METHOD_FINGERPRINT", F.method_fingerprint())
    fails = F.method_fails(today=date(2026, 12, 3))
    assert any("METHOD_LAST_REVIEWED" in f and "future" in f for f in fails)
    assert F.method_fails(today=date(2026, 12, 4)) == []


def test_unknown_keys_and_versions_fail():
    d = copy.deepcopy(HP)
    d["extra"] = 1
    assert any("schema" in f for f in hp_fails(d))
    d = copy.deepcopy(MG)
    d["version"] = 2
    assert any("version" in f for f in mg_fails(d))
    d = copy.deepcopy(HP)
    first_entry(d)["note"] = "x"
    assert any("schema" in f for f in hp_fails(d))


def test_duplicate_or_bad_ids_fail():
    d = copy.deepcopy(HP)
    d["sections"][0]["entries"][1]["id"] = first_entry(d)["id"]
    assert any("duplicate id" in f for f in hp_fails(d))
    d = copy.deepcopy(MG)
    first_row(d)["id"] = "Has Spaces"
    assert any("slug" in f for f in mg_fails(d))


# ------------------------------------------------------------ labels and sources
@pytest.mark.parametrize("label", ["True", "Likely", "", None, "proven"])
def test_label_other_than_the_five_fails(label):
    d = copy.deepcopy(HP)
    first_entry(d)["label"] = label
    assert any("fact label" in f for f in hp_fails(d))
    d = copy.deepcopy(MG)
    first_row(d)["label"] = label
    assert any("fact label" in f for f in mg_fails(d))
    d = copy.deepcopy(MG)
    d["factual_errors"]["official"]["label"] = label
    assert any("fact label" in f for f in mg_fails(d))


def test_unknown_driver_fails():
    d = copy.deepcopy(MG)
    first_row(d)["driver"] = "sensationalism"
    assert any("driver" in f for f in mg_fails(d))


@pytest.mark.parametrize("url,msg", [
    ("http://www.sanews.gov.za/south-africa/operation-prosper-makes-progress", "https"),
    ("ftp://www.sanews.gov.za/x", "https"),
    ("https://example.com/story", "reviewed list"),
    ("https://www.capetimes.co.za/news/x", "reviewed list"),
    ("https://x.com/SomeoneElse/status/1", "reviewed daily-sweep citation"),
])
def test_source_off_https_or_reviewed_hosts_fails(url, msg):
    d = copy.deepcopy(HP)
    first_entry(d)["sources"] = [{"title": "T", "url": url}]
    assert any(msg in f for f in hp_fails(d)), url
    d = copy.deepcopy(MG)
    first_row(d)["sources"] = [{"title": "T", "url": url}]
    assert any(msg in f for f in mg_fails(d)), url


def test_unknown_source_id_and_empty_sources_fail():
    d = copy.deepcopy(HP)
    first_entry(d)["sources"] = [{"id": "not_a_source"}]
    assert any("unknown source id" in f for f in hp_fails(d))
    d = copy.deepcopy(HP)
    first_entry(d)["sources"] = []
    assert any("needs a reference" in f for f in hp_fails(d))
    d = copy.deepcopy(MG)
    d["factual_errors"]["items"][0]["sources"] = [{"id": "saps_q2", "url": "https://www.saps.gov.za/"}]
    assert any("only its id" in f for f in mg_fails(d))


def test_gate_fails_on_unreviewed_host_in_page_data(site, tmp_path, monkeypatch):
    d = copy.deepcopy(HP)
    first_entry(d)["sources"] = [{"title": "T", "url": "https://example.com/story"}]
    monkeypatch.setattr(F, "HIGH_PROFILE_PATH", write(tmp_path, "hp.json", d))
    fails = sg.check_site(site, private_names=[])
    assert any("reviewed list" in f for f in fails), fails


def test_observation_window_rules():
    d = copy.deepcopy(MG)
    d["observations"][0]["period_end"] = "2026-12-31"
    assert any("after last_checked" in f for f in mg_fails(d))
    d = copy.deepcopy(MG)
    d["observations"][0]["period_start"] = "2026-11-25"
    assert any("after period_end" in f for f in mg_fails(d))
    d = copy.deepcopy(MG)
    d["observations"][1]["period_start"] = d["observations"][0]["period_start"]
    d["observations"][1]["period_end"] = d["observations"][0]["period_end"]
    assert any("same window" in f for f in mg_fails(d))


# ------------------------------------------------------------ method fingerprint
def test_method_fingerprint_matches_committed_text():
    assert F.method_fails() == []
    assert C.METHOD_LAST_REVIEWED == "2026-12-30"
    assert C.METHOD_FINGERPRINT == F.method_fingerprint()


@pytest.mark.parametrize("attr", ["METHOD_RULES", "METHOD_POPIA", "CHECKS_TEXT", "GAPS_OPEN"])
def test_method_text_change_without_review_fails(attr, monkeypatch):
    monkeypatch.setattr(C, attr, list(getattr(C, attr)) + ["A quietly added sentence."])
    assert any("fingerprint mismatch" in f for f in F.method_fails())


def test_sources_change_without_review_fails(monkeypatch, site):
    changed = dict(C.SOURCES)
    changed["new_outlet"] = ("New outlet", "https://www.example.org/", "News")
    monkeypatch.setattr(C, "SOURCES", changed)
    assert any("fingerprint mismatch" in f for f in F.method_fails())
    assert any("fingerprint mismatch" in f for f in sg.check_site(site, private_names=[]))


def test_reworded_source_title_without_review_fails(monkeypatch):
    changed = dict(C.SOURCES)
    t, u, k = changed["saps_q2"]
    changed["saps_q2"] = (t + " (edited)", u, k)
    monkeypatch.setattr(C, "SOURCES", changed)
    assert F.method_fails()


def test_last_reviewed_bump_without_fingerprint_fails(monkeypatch):
    monkeypatch.setattr(C, "METHOD_LAST_REVIEWED", "2026-12-04")
    assert any("fingerprint mismatch" in f for f in F.method_fails(today=date(2026, 12, 4)))


@pytest.mark.parametrize("value", [None, "", "3 Dec 2026", "2026-13-01"])
def test_missing_or_malformed_last_reviewed_fails(value, monkeypatch):
    monkeypatch.setattr(C, "METHOD_LAST_REVIEWED", value)
    assert any("METHOD_LAST_REVIEWED" in f for f in F.method_fails())


def test_missing_fingerprint_fails(monkeypatch):
    monkeypatch.setattr(C, "METHOD_FINGERPRINT", "")
    assert any("malformed" in f for f in F.method_fails())


def test_dated_and_fingerprinted_method_change_passes(monkeypatch):
    monkeypatch.setattr(C, "METHOD_RULES", list(C.METHOD_RULES) + ["A reviewed new rule."])
    monkeypatch.setattr(C, "METHOD_LAST_REVIEWED", "2026-12-04")
    monkeypatch.setattr(C, "METHOD_FINGERPRINT", F.method_fingerprint())
    assert F.method_fails(today=date(2026, 12, 4)) == []


def test_build_fails_closed_on_method_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "GAPS_OPEN", list(C.GAPS_OPEN) + ["New gap."])
    with pytest.raises(F.FreshError, match="fingerprint"):
        bs.build(tmp_path / "site")


# ------------------------------------------------------------ quarterly SAPS check
def test_quarterly_check_recorded_and_pin_unchanged():
    q = MANIFEST["quarterly_release_check"]
    assert q["last_checked"] == "2026-12-03"
    assert q["workbook_url"] == MANIFEST["workbook"]["url"]
    assert q["pinned_period"] == bs.figures_as_of_text() == "Jul–Sep 2026"
    assert q["newer_quarter_seen"] is None
    assert MANIFEST["workbook"]["sha256"] == "a1c7a3ae60fd09d59bd6b298a3a6e8237b001f9feadd9fb2815cef763bb0e061"
    assert F.validate_quarterly_check(MANIFEST, bs.figures_as_of_text()) == []


def test_quarterly_check_cannot_retarget_the_pin(tmp_path):
    m = copy.deepcopy(MANIFEST)
    m["quarterly_release_check"]["workbook_url"] = (
        "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_3rd_Quarter_WEB.xlsx")
    assert any("retargets the pin" in f for f in F.validate_quarterly_check(m, "Jul–Sep 2026"))
    m = copy.deepcopy(MANIFEST)
    m["quarterly_release_check"]["pinned_period"] = "Oct–Dec 2026"
    assert any("pinned_period" in f for f in F.validate_quarterly_check(m, "Jul–Sep 2026"))
    for bad in (None, "", "yesterday"):
        m = copy.deepcopy(MANIFEST)
        m["quarterly_release_check"]["last_checked"] = bad
        assert any("last_checked" in f for f in F.validate_quarterly_check(m, "Jul–Sep 2026"))
    m = copy.deepcopy(MANIFEST)
    del m["quarterly_release_check"]
    assert F.validate_quarterly_check(m, "Jul–Sep 2026")
    with pytest.raises(F.FreshError):
        F.load_quarterly_check("Jul–Sep 2026", write(tmp_path, "m.json", m))


def test_new_quarter_recorded_only_as_last_checked_does_not_retarget(site, tmp_path, monkeypatch):
    """Each official layer is consistent, and a newer quarter is recorded only as a check."""
    monkeypatch.setattr(F, "current_sast_date", lambda: date(2026, 12, 30))
    m = copy.deepcopy(MANIFEST)
    m["quarterly_release_check"]["last_checked"] = "2026-12-04"
    m["quarterly_release_check"]["newer_quarter_seen"] = "Q3 2026/27 (Oct–Dec 2026) listed by SAPS"
    path = write(tmp_path, "manifest.json", m)
    q = F.load_quarterly_check(bs.figures_as_of_text(), path)
    assert "dedicated reviewed change updates the pin" in F.stamp_quarterly(q)
    # The pin, the figures period and the map source stay on the pinned quarter.
    assert vw.load_manifest(path)["workbook"] == MANIFEST["workbook"]
    monkeypatch.setattr(F, "MANIFEST_PATH", path)
    out = bs.build(tmp_path / "site")
    data = json.loads((out / "assets" / "map-data.js").read_text()[len("window.CW_DATA = "):].rstrip().rstrip(";"))
    assert data["source"] == MANIFEST["workbook"]["url"]
    assert data["figures_as_of"] == "Jul–Sep 2026"
    assert "SAPS quarterly release last checked 4 December 2026 (SAST)." in (out / "index.html").read_text()
    assert sg.check_site(out, private_names=[]) == []


# ------------------------------------------------------------ stamps on the built pages
def test_every_non_daily_page_has_its_stamp(site):
    stamps = {
        "index.html": "SAPS quarterly release last checked 3 December 2026 (SAST).",
        "heat-map/index.html": "SAPS quarterly release last checked 3 December 2026 (SAST).",
        "trends/index.html": "SAPS quarterly release last checked 3 December 2026 (SAST).",
        "stations/index.html": "SAPS quarterly release last checked 3 December 2026 (SAST).",
        "high-profile/index.html": "Last checked 3 December 2026 (SAST). Last updated 3 December 2026 (SAST).",
        "media-gap/index.html": "Last checked 3 December 2026 (SAST). Last updated 3 December 2026 (SAST).",
        "method/index.html": "Last reviewed 30 December 2026 (SAST).",
    }
    for rel, stamp in stamps.items():
        assert f'<p class="freshness">{stamp}</p>' in (site / rel).read_text(), rel
    assert 'class="freshness"' not in (site / "daily-sweeps" / "index.html").read_text()


def test_high_profile_and_media_gap_carry_the_freshness_note(site):
    note = F.freshness_note_markup()
    assert 'href="/daily-sweeps/"' in note
    assert "Daily sweeps" in note
    assert "SAPS figures on this page update each quarter, when SAPS publishes them." in note
    assert "Crimes reported in the media are collected every weekday in" in note
    for rel in ("high-profile/index.html", "media-gap/index.html"):
        text = (site / rel).read_text()
        assert note in text, rel
        # The note sits under the date stamp, not inside it.
        stamp_at = text.index('<p class="freshness">')
        note_at = text.index(note)
        assert stamp_at < note_at
    for rel in ("index.html", "heat-map/index.html", "method/index.html", "daily-sweeps/index.html"):
        assert 'class="freshness-note"' not in (site / rel).read_text(), rel


def test_gate_fails_when_the_freshness_note_is_missing(site_copy):
    p = site_copy / "high-profile" / "index.html"
    p.write_text(p.read_text().replace(F.freshness_note_markup(), ""))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("high-profile/index.html" in f and "freshness note" in f for f in fails), fails


def test_stamps_are_additional_to_the_banner(site):
    for rel in NON_DAILY:
        text = (site / rel).read_text()
        assert "Figures as of Jul–Sep 2026." in text, rel


@pytest.mark.parametrize("rel", NON_DAILY)
def test_gate_fails_when_a_stamp_is_missing(site_copy, rel):
    p = site_copy / rel
    p.write_text(re.sub(r'<p class="freshness">[^<]*</p>', "", p.read_text()))
    fails = sg.check_site(site_copy, private_names=[])
    assert any(rel in f and "freshness stamp" in f for f in fails), fails


def test_gate_fails_when_a_stamp_disagrees_with_the_data(site_copy):
    p = site_copy / "high-profile" / "index.html"
    p.write_text(p.read_text().replace("Last checked 3 December 2026", "Last checked 9 December 2026"))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("does not match the recorded dates" in f for f in fails), fails


def test_gate_fails_when_a_migrated_row_is_dropped_from_the_page(site_copy):
    p = site_copy / "high-profile" / "index.html"
    text = p.read_text()
    p.write_text(re.sub(r'<li data-id="farm-rural-05">.*?</li>', "", text, flags=re.S))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("farm-rural-05" in f for f in fails), fails


def test_built_pages_carry_migrated_and_new_rows(site):
    hp = (site / "high-profile" / "index.html").read_text()
    for s in HP["sections"]:
        for ent in s["entries"]:
            assert f'data-id="{ent["id"]}"' in hp
    assert "5,590 murders recorded by SAPS in Jul–Sep 2026" in hp
    mg = (site / "media-gap" / "index.html").read_text()
    assert "17–20 November 2026 (closed window, kept as a dated record)" in mg
    assert "30 November – 3 December 2026 (most recent window)" in mg
    assert "1,600 fewer murders" in mg


# ------------------------------------------------------------ privacy rule wording
OLD_BANNER = "Private victims and suspects appear only as totals."
NEW_BANNER = ("Names and general locations already published by a cited outlet may appear with the "
              "source link and a fact label; children, home addresses and family members stay "
              "redacted, and organised-crime figures are not named.")


def test_banner_aligned_with_method_page(site):
    for rel in NON_DAILY + ["daily-sweeps/index.html", "404.html"]:
        text = (site / rel).read_text()
        assert OLD_BANNER not in text, rel
        assert NEW_BANNER in text, rel


def test_method_and_daily_pages_state_journalism_rule(site):
    method = (site / "method" / "index.html").read_text()
    assert "including people accused, arrested or granted bail" not in method
    assert "shown only by initials or a description" in method
    assert "children, home addresses and family members" in method
    assert "Organised-crime figures are not named." in method
    assert "not published without an independent privacy check" in method
    assert "appear only as totals" not in method
    daily = (site / "daily-sweeps" / "index.html").read_text()
    assert "including people accused, arrested or granted bail" not in daily
    assert "shown only by initials or a description" in daily
    assert "Children, home addresses and family members stay redacted" in daily
    assert "our link text is the outlet and a date only" in daily


# ------------------------------------------------------------ redaction guard
NAMES_CHILD = ["The boy, Sipho, was found safe.", "Police found the girl named Lerato.",
               "A learner (Thabo) was rescued.", "the boy sipho", "a girl, T. Nkosi",
               "BOY SIPHO", "Child Thabo was found safe.", "Learner Lerato was rescued."]
HOME_ADDRESS = ["The victim lived at 12 Example Street.", "Police searched 45 Long Road, Belhar.",
                "The suspect resides at no. 7 in the complex.", "The house on erf 1234 was searched.",
                "Police searched 12 Example Str, Belhar.", "Unit 4, Willow Complex",
                "They lived at Unit 4, Willow Cplx."]
NAMES_FAMILY = ["The accused's wife, Jane, attended court.", "Minister Example's son was arrested.",
                "The daughter of Councillor Smith was named.", "His brother Peter testified."]
NAMES_ORG = ["Alleged gang boss Ralph Example appeared in court.",
             "Ralph Example, an alleged gang boss, was released.",
             "Police said kingpin Example was arrested.", "The drug lord, Example, fled."]
ALLOWED = [
    "A farmer and his wife were attacked.",
    "The accused, Julius Example, was granted R10,000 bail by the High Court.",
    "21 children were rescued and seven people arrested.",
    "Police opened 51 missing persons cases involving both children and adults.",
    "Two farm workers were found dead in the Klerkskraal policing area.",
    "An off-duty constable confronted a person allegedly trying to rob his cousin, and was shot.",
    "Police said an alleged gang boss was arrested; he is not named here.",
    "Contact crime against children: 47,581 (+1.1%).",
    "The family of a victim attended court.",
    "Incidental private people stay redacted: children, home addresses and family members.",
    "21 children taken to illegal initiation schools had been rescued.",
    "Police reported a mass shooting in Example Street, Sampleville.",
    "186 FCS units with a 27% vehicle shortage.",
    "Contact crime against children rose.",
    "A boy died in hospital.",
    "The girl remains in hospital.",
    "Recorded murders of children fell.",
    "Kidnappings of children dropped.",
    "The number of children increased.",
    "Assaults against children decreased.",
    "The boy survived.",
    "The girl recovered.",
    "A boy escaped.",
    "The girl fled.",
    "The boy returned.",
    "A girl sustained injuries.",
    "The boy suffered serious injuries.",
    "The girl stayed in hospital.",
    "A boy lived with relatives.",
    "The girl attended school.",
    "The boy appeared in court.",
    "A girl testified.",
    "The boy needed treatment.",
    "The girl received treatment.",
    "The boy went to hospital.",
    "The girl left the scene.",
    "A boy came forward.",
    "The girl became a witness.",
    "The boy remained in hospital.",
]


@pytest.mark.parametrize("text", NAMES_CHILD)
def test_guard_refuses_named_child(text):
    assert rg.names_child(text)
    assert rg.scan_redactions("x", text)


@pytest.mark.parametrize("text", HOME_ADDRESS)
def test_guard_refuses_home_address(text):
    assert rg.gives_home_address(text)


@pytest.mark.parametrize("text", NAMES_FAMILY)
def test_guard_refuses_named_family(text):
    assert rg.names_family(text)


@pytest.mark.parametrize("text", NAMES_ORG)
def test_guard_refuses_named_organised_crime_figure(text):
    assert rg.names_organised_crime_figure(text)


@pytest.mark.parametrize("text", ALLOWED)
def test_guard_allows_journalism_rule_wording(text):
    assert rg.scan_redactions("x", text) == []


@pytest.mark.parametrize("text", NAMES_CHILD + HOME_ADDRESS + NAMES_FAMILY + NAMES_ORG)
def test_page_data_refuses_redaction_breaches(text):
    d = copy.deepcopy(HP)
    first_entry(d)["text"] = text
    assert any("redact" in f for f in hp_fails(d)), text
    d = copy.deepcopy(MG)
    first_row(d)["emphasis"] = text
    assert any("redact" in f for f in mg_fails(d)), text


@pytest.mark.parametrize("text", NAMES_CHILD + HOME_ADDRESS + NAMES_FAMILY + NAMES_ORG)
def test_daily_sweeps_refuse_redaction_breaches(text):
    catalog = json.loads((ROOT / "data" / "sweeps.json").read_text(encoding="utf-8"))
    day = next(d for d in catalog["days"] if d["items"])
    day["items"][0]["summary"] = text
    assert any("redact" in f for f in sweeps.validate(catalog)), text


def test_committed_text_passes_the_redaction_guard():
    catalog = json.loads((ROOT / "data" / "sweeps.json").read_text(encoding="utf-8"))
    assert sweeps.validate(catalog) == []
    assert hp_fails(HP) == [] and mg_fails(MG) == []


# ------------------------------------------------------------ minor_guard over page data
@pytest.mark.parametrize("text", [
    "A 14-year-old boy was among those rescued.",
    "The learner, aged 15, was taken to hospital.",
    "A grade 7 learner was abducted.",
])
def test_minor_guard_runs_over_page_data(text):
    assert minor_guard.scan_our_wording("x", text)
    d = copy.deepcopy(HP)
    first_entry(d)["text"] = text
    assert any("under 18" in f or "school grade" in f for f in hp_fails(d)), text
    d = copy.deepcopy(MG)
    d["factual_errors"]["items"][0]["text"] = text
    assert any("under 18" in f or "school grade" in f for f in mg_fails(d)), text


def test_minor_guard_and_patterns_on_all_committed_display_text():
    for doc in (HP, MG):
        def walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "url":
                        continue
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
            elif isinstance(node, str):
                assert minor_guard.scan_our_wording("x", node) == [], node
        walk(doc)


@pytest.mark.parametrize("text,msg", [
    ("Call 0821234567 for details.", "phone"),
    ("ID 8001015009087 was used.", "identity-number"),
    ("Write to someone@example.com.", "email"),
    ("See the internal tracker.", "operational wording"),
])
def test_page_data_refuses_personal_information_patterns(text, msg):
    d = copy.deepcopy(HP)
    first_entry(d)["text"] = text
    assert any(msg in f for f in hp_fails(d)), text


# ------------------------------------------------------------ licence scope
def test_licence_scope_lists_the_new_page_data():
    text = (ROOT / "LICENSE-DATA").read_text(encoding="utf-8")
    scope = text.split("## Scope by path", 1)[1].split("##", 1)[0]
    assert "`data/high_profile.json`" in scope
    assert "`data/media_gap.json`" in scope
