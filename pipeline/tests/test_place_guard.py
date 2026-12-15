"""RFC-020: sub-town place-name check for items about private people.

All place names in the fixtures are invented ("Sample", "Example", "Doornvlei").
"""
import copy
import json
from datetime import date

import pytest

import place_guard as pg
import popia_gate
import sweeps

TODAY = date(2026, 12, 9)
SENTENCE = "SAPS said her body was found near Sample Reservoir in Example Village on 20 January 2025."


def _item(**over):
    base = {
        "id": "2026-12-09-bloemfontein-femicide-sentence",
        "kind": "official",
        "title": "Man sentenced to 25 years for the murder of his girlfriend in Bloemfontein",
        "place": "Bloemfontein, Free State",
        "summary": "Free State police said a man was sentenced to 25 years for murder in Bloemfontein.",
        "label": "Alleged",
        "sources": [{"title": "SAPS statement", "url": "https://www.saps.gov.za/news/example.php"}],
    }
    base.update(over)
    return base


def _fails(item, allow=None):
    return pg.check_item("2026-12-09", item, allow or [])


def _entry(item, phrase, **over):
    entry = {
        "item": item,
        "phrase": phrase,
        "decision": "keep",
        "reviewer": "source reviewer",
        "date": "2026-12-09",
        "source_url": "https://www.saps.gov.za/news/example.php",
        "reason": "Public place named at town level in the cited official statement.",
    }
    entry.update(over)
    return entry


def _allow(item, phrase, **over):
    entries, errors = pg.validate_allowlist([_entry(item, phrase, **over)], TODAY)
    assert errors == []
    return entries


# --- the 9 December pattern (synthetic names) -------------------------------

def test_nine_december_sentence_pattern_fails_naming_item_field_and_phrase():
    fails = _fails(_item(summary=SENTENCE))
    text = "\n".join(fails)
    assert len(fails) == 2
    assert "2026-12-09/2026-12-09-bloemfontein-femicide-sentence" in text
    assert "field summary" in text
    assert '"Sample Reservoir"' in text and '"Example Village"' in text


def test_village_in_the_item_id_fails():
    fails = _fails(_item(id="2026-12-09-example-village-femicide-25-year-sentence"))
    assert len(fails) == 1
    assert "field id" in fails[0] and "example village" in fails[0]


def test_data_id_reservoir_slug_fails():
    assert any("field id" in f for f in _fails(_item(id="2026-12-09-sample-reservoir-body-found")))


def test_town_and_province_passes():
    assert _fails(_item(place="Qwaqwa, Free State", title="Man sentenced for murder in Qwaqwa")) == []
    assert pg.find_hits("Qwaqwa, Free State") == []
    assert pg.find_hits("a man was killed in Free State and North West and Western Cape") == []


def test_every_text_field_is_scanned():
    for field in ("title", "place", "summary"):
        fails = _fails(_item(**{field: "Sample Dam, Free State"}))
        assert any(f"field {field}" in f for f in fails), field
    item = _item()
    item["sources"][0]["title"] = "Report on Sample Reservoir murder"
    assert any("sources[0].title" in f for f in _fails(item))
    # source URLs are external links and are not our wording
    item = _item()
    item["sources"][0]["url"] = "https://example.org/news/sample-reservoir-murder"
    assert _fails(item) == []


# --- markers ----------------------------------------------------------------

@pytest.mark.parametrize("text,phrase", [
    ("found at Sample Reservoir", "Sample Reservoir"),
    ("living in Example Village", "Example Village"),
    ("EXAMPLE VILLAGE residents", "EXAMPLE VILLAGE"),
    ("in the village of Example", "village of Example"),
    ("body found in Sample Dam", "Sample Dam"),
    ("body found in the Sample River", "Sample River"),
    ("at Sample Kraal", "Sample Kraal"),
    ("at Doornvlei farm", "Doornvlei farm"),
    ("on farm Doornvlei", "farm Doornvlei"),
    ("on plaas Doornvlei", "plaas Doornvlei"),
    ("at Doornvlei plaas", "Doornvlei plaas"),
    ("at the Sample informal settlement", "Sample informal settlement"),
    ("shot at Ext 10", "Ext 10"),
    ("shot in Sample Extension 3", "Extension 3"),
    ("shot in Section 5", "Section 5"),
    ("at 12 Sample Street", "12 Sample Street"),
    ("at 7B Example Road", "7B Example Road"),
    ("at 4 Sample Avenue", "4 Sample Avenue"),
    ("at 4 Sample Drive", "4 Sample Drive"),
    ("at 4 Sample Lane", "4 Sample Lane"),
    ("at 4 Sample Crescent", "4 Sample Crescent"),
    ("found near Sample Primary School", "near Sample Primary School"),
    ("found near the Sample Church", "near the Sample Church"),
    ("found next to Sample Clinic", "next to Sample Clinic"),
    ("found near Mama's Spaza shop", "near Mama's Spaza shop"),
    ("found near Sample Tavern", "near Sample Tavern"),
    ("found near Sample Bridge", "near Sample Bridge"),
    ("found near Sample Mine", "near Sample Mine"),
    ("found near Sample Plantation", "near Sample Plantation"),
    ("found near Sample Hostel", "near Sample Hostel"),
    ("found close to Sample Shop", "close to Sample Shop"),
])
def test_markers_are_flagged(text, phrase):
    hits = pg.find_hits(text)
    assert [h.phrase for h in hits] == [phrase], text


def test_markers_are_case_insensitive():
    assert pg.find_hits("found near SAMPLE RESERVOIR") and pg.find_hits("found NEAR Sample School")
    assert pg.find_hits("at Doornvlei FARM") and pg.find_hits("at Sample DAM")
    # all-lowercase wording has no capitals to tell a name from a word: any non-stop word counts
    assert pg.find_hits("body found at sample reservoir")


def test_plural_village_list_is_one_hit():
    hits = pg.find_hits("14 were rescued from Alpha, Beta, Gamma and Delta villages in the district.")
    assert [h.phrase for h in hits] == ["Alpha, Beta, Gamma and Delta villages"]


# --- false positives that must stay clean -----------------------------------

@pytest.mark.parametrize("text", [
    "Farm attack suspects appeared in court",
    "Another farm attack was reported in Limpopo",
    "AfriForum submits farm-attack report to the UN Special Rapporteur",
    "Police report two farm workers killed in the Free State",
    "Free State farm attack: three arrested",
    "Eastern Cape farm murders rose in the quarter",
    "North West farm murders and farm robberies",
    "South African farm attacks and Boer farm murders",
    "Farm Attack Suspect Arrested",
    "the farm owner and farm workers were attacked",
    "a village in Limpopo",
    "in a rural village near Thohoyandou",
    "the reservoir was drained",
    "a dam and a river in the province",
    "Bloemfontein SAPS opened a case",
    "Sample police station confirmed the arrest",
    "Orange Farm police opened a case",
    "SAPS Orange Farm opened a case",
    "Bloemfontein SAPS and Doornvlei police station",
    "Section 51 of the Criminal Law Act",
    "charged under section 18 of the Act",
    "On 7 December at 3pm police stopped a vehicle",
    "arrested 6 suspects on the road",
    "Port St. Johns police opened a case",
    "an extension of bail was refused",
    "an estimated street value of R94 million",
    "the M39 Road near Loate",
    "found near the school",
    "Six suspects aged 34 on the road",
])
def test_generic_wording_is_not_flagged(text):
    assert pg.find_hits(text) == [], text


@pytest.mark.parametrize("slug", [
    "2026-12-09-qwaqwa-femicide-25-year-sentence",
    "2026-12-01-farm-attack-report-un",
    "2026-12-01-arrests-farm-murders-north-west",
    "2026-12-01-free-state-farm-murders",
    "2026-12-05-section-51-of-the-act-court",
    "2026-12-05-shot-near-school",
])
def test_clean_slugs_pass(slug):
    assert pg.find_hits(slug, slug=True) == [], slug


def test_slug_markers_flag():
    for slug in ("2026-12-09-sample-village-murder", "2026-12-09-murder-doornvlei-farm",
                 "2026-12-09-shot-near-sample-school", "2026-12-09-murder-ext-10-bloemfontein",
                 "2026-12-09-murder-12-sample-street"):
        assert pg.find_hits(slug, slug=True), slug


def test_generic_farm_attack_wording_passes_in_a_private_victim_item():
    item = _item(
        title="Farm attack in Limpopo: two farm murders reported",
        summary="Police said a farmer was killed in a farm attack in Limpopo. Farm murders are counted by SAPS.",
        id="2026-12-09-limpopo-farm-attack-murder",
    )
    assert _fails(item) == []


def test_named_farm_in_a_private_victim_item_fails():
    item = _item(summary="Police said a farmer was killed on Doornvlei farm in Limpopo.")
    fails = _fails(item)
    assert len(fails) == 1 and '"Doornvlei farm"' in fails[0] and "field summary" in fails[0]
    assert _fails(_item(summary="A farmer was killed on farm Doornvlei.")) != []


def test_station_names_pass_in_a_private_victim_item():
    item = _item(summary="Bloemfontein SAPS and Sample police station said a man was shot dead.")
    assert _fails(item) == []


# --- who is checked ---------------------------------------------------------

def test_public_institution_only_item_is_not_flagged():
    item = _item(
        id="2026-12-09-sample-reservoir-maintenance",
        title="Municipality says Sample Reservoir will be refilled",
        summary="The municipality said maintenance at Sample Reservoir in Example Village ends on Friday.",
    )
    assert not pg.item_involves_private_person(item)
    assert _fails(item) == []
    # the same text becomes an error as soon as a private person is involved
    assert _fails(dict(item, summary=item["summary"] + " A body was found there."))


def test_day_summary_is_checked_when_the_day_involves_a_person():
    items = [_item()]
    assert pg.check_day_summary("2026-12-09", "A man was killed near Sample Reservoir.", items)
    assert pg.check_day_summary("2026-12-09", "Sample Reservoir will be refilled.", [_item(
        summary="Municipal notice.", title="Notice")]) == []


# --- bare place names: no marker word (Reviewer A, critic and independent reviews) ---

def _towns():
    return pg.default_towns()


def _bare(text):
    return [h.phrase for h in pg._bare_text_hits(text, _towns())]


def test_town_list_is_loaded_with_sources_and_reasons():
    towns = _towns()
    assert towns.errors == []
    assert towns.size > 1000
    doc = json.loads((pg.ROOT / "data" / "place_towns.json").read_text(encoding="utf-8"))
    assert set(doc["places"]) <= set(doc["sources"])
    for src in doc["sources"].values():
        assert src["url"] and src["fetched"]
    assert all(pg.reason_problem(m["reason"]) is None for m in doc["manual"])
    for name in ("Qwaqwa", "Bloemfontein", "Free State", "Johannesburg", "Phuthaditjhaba"):
        assert pg.squash(name) in towns.keys, name


def test_missing_or_broken_town_list_fails_closed(tmp_path):
    missing = pg.load_towns(tmp_path / "none.json")
    assert missing.errors
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps({"places": {"x": ["Alpha"]}, "sources": {}, "manual": [{"name": "Beta"}]}))
    assert len(pg.load_towns(bad).errors) == 2


@pytest.mark.parametrize("text,phrase", [
    ("found in Sampleville, Qwaqwa", "Sampleville"),
    ("found near Sampleville", "Sampleville"),
    ("found outside Sampleville", "Sampleville"),
    ("found at Sampleville", "Sampleville"),
    ("taken from Sampleville", "Sampleville"),
    ("between Sampleville and Qwaqwa", "Sampleville"),
    ("in the Sampleville area", "Sampleville"),
    ("Sampleville residents said", "Sampleville"),
    ("residents of Sampleville said", "Sampleville"),
    ("found in Soweto and Sampleville on Monday", "Sampleville"),
    ("found in Sampleville’s main road", "Sampleville"),
    ("found in Sample-ville", "Sample-ville"),
    ("found in Sample_ville", "Sample_ville"),
    ("found in SAMPLEVILLE", "SAMPLEVILLE"),
])
def test_bare_place_names_are_flagged(text, phrase):
    assert _bare(text) == [phrase], text


@pytest.mark.parametrize("text", [
    "found in Qwaqwa, Free State",
    "found in Bloemfontein",
    "found in Pretoria, Gauteng, on Monday",
    "found in Kuils River, Cape Town",
    "found near Johannesburg",
    "the man appeared in the Bloemfontein Regional Court",
    "the man appeared in Bloemfontein Regional Court on Monday",
    "the man appeared at the Pretoria High Court",
    "Bloemfontein SAPS said a man was found",
    "found in Pretoria, Judge Strydom said",
    "found in Mthatha, Sipho Dlamini, 34, was arrested",
    "Siphiwe Dlamini was found in Qwaqwa",
    "found in Qwaqwa in January",
    "the Hawks said it arrived from Brazil",
    "Interpol said the man fled from SAPS custody",
    "charged under Article 1 of the Convention",
    "in South Africa and in Free State",
    "Muslim community leaders said",
])
def test_known_places_courts_stations_names_and_organisations_pass(text):
    assert _bare(text) == [], text


def test_place_field_every_component_is_checked():
    towns = _towns()
    hits = pg._bare_place_field_hits("Sampleville, Qwaqwa", towns)
    assert [h.phrase for h in hits] == ["Sampleville"]
    assert pg._bare_place_field_hits("Qwaqwa, Free State", towns) == []
    assert pg._bare_place_field_hits("Bloemfontein Regional Court, Free State", towns) == []
    assert [h.phrase for h in pg._bare_place_field_hits("Sampleville and Soweto, Gauteng", towns)] == ["Sampleville"]
    assert pg._bare_place_field_hits("Ngaka Modiri Molema and Bojanala Platinum districts, North West", towns) == []


def test_bare_name_in_summary_and_place_fails_naming_field_and_phrase():
    item = _item(place="Sampleville, Qwaqwa", summary="Police said a man was found dead in Sampleville, Qwaqwa.")
    fails = _fails(item)
    assert any("field place" in f and '"Sampleville"' in f for f in fails)
    assert any("field summary" in f and '"Sampleville"' in f for f in fails)


def test_qwaqwa_free_state_passes_in_every_field():
    item = _item(place="Qwaqwa, Free State", title="Man sentenced for the murder of his girlfriend in Qwaqwa",
                 summary="Free State police said a man was sentenced for murder in Qwaqwa.",
                 id="2026-12-09-qwaqwa-femicide-25-year-sentence")
    assert _fails(item) == []


def test_bloemfontein_regional_court_passes_in_a_private_victim_item():
    item = _item(summary="The man appeared in the Bloemfontein Regional Court for murder.")
    assert _fails(item) == []


def test_slug_with_a_bare_village_fails_even_when_the_text_is_clean():
    item = _item(id="2026-12-09-sampleville-femicide-25-year-sentence")
    fails = _fails(item)
    assert len(fails) == 1 and "field id" in fails[0] and '"sampleville"' in fails[0]


def test_slug_matching_a_flagged_text_name_is_flagged_with_hyphens_and_underscores():
    for slug in ("2026-12-09-sample-ville-murder", "2026-12-09-sample_ville-murder",
                 "2026-12-09-sampleville-murder"):
        item = _item(id=slug, title="Man killed in Sampleville", summary="Police said a man was killed in Sampleville.")
        assert any("field id" in f for f in _fails(item)), slug


def test_allowlist_matches_hyphen_underscore_and_possessive_variants():
    for variant in ("Sample-ville", "sample_ville", "Sampleville's", "SAMPLEVILLE"):
        assert pg.squash(variant) == pg.squash("Sampleville")
    item = _item(id="2026-12-09-sample-ville-murder", title="Man killed in Sample-ville",
                 summary="Police said a man was killed in Sampleville’s main area.")
    assert _fails(item)
    assert _fails(item, _allow(item["id"], "Sampleville")) == []


def test_possessive_and_hyphen_variants_of_markers():
    assert [h.phrase for h in pg.find_hits("found at Example-Village")] == ["Example Village"]
    assert pg.find_hits("found at Sample_Reservoir")
    assert pg.find_hits("found at Example Village’s gate")


def test_bare_name_in_the_day_summary_fails_and_needs_its_own_entry():
    items = [_item()]
    fails = pg.check_day_summary("2026-12-09", "A man was found dead in Sampleville.", items)
    assert len(fails) == 1 and "day summary" in fails[0] and '"Sampleville"' in fails[0]
    item_entry = _allow(items[0]["id"], "Sampleville")
    assert pg.check_day_summary("2026-12-09", "A man was found dead in Sampleville.", items, item_entry)
    day_entry = _allow("day:2026-12-09", "Sampleville")
    assert pg.check_day_summary("2026-12-09", "A man was found dead in Sampleville.", items, day_entry) == []


# --- regression: the pre-fix 9 December item (invented names) -----------------------

CLEAN_ID = "2026-12-09-qwaqwa-femicide-25-year-sentence"
CLEAN_TITLE = "Man sentenced to 25 years for the murder of his girlfriend in Qwaqwa"
CLEAN_PLACE = "Qwaqwa, Free State"
CLEAN_SUMMARY = ("Free State police said a man was sentenced to 25 years' direct imprisonment for the "
                 "murder of his girlfriend in Qwaqwa.")
CLEAN_DAY = "Free State police said a man was sentenced to 25 years for the murder of his girlfriend in Qwaqwa."


def _prefix_item(**over):
    item = _item()
    item.update(id=CLEAN_ID, title=CLEAN_TITLE, place=CLEAN_PLACE, summary=CLEAN_SUMMARY)
    item.update(over)
    return item


def _prefix_fails(item, day_summary=CLEAN_DAY):
    catalog = {"days": [{"date": "2026-12-09", "summary": day_summary, "items": [item]}]}
    return pg.check_catalog(catalog, [])


def test_prefix_item_clean_version_passes():
    assert _prefix_fails(_prefix_item()) == []


@pytest.mark.parametrize("field,over,day,needle", [
    ("summary (bare village)", {"summary": "Free State police said a man was sentenced for the murder of his "
                                          "girlfriend in Sampleville."}, CLEAN_DAY, "field summary"),
    ("place (bare village)", {"place": "Sampleville, Qwaqwa"}, CLEAN_DAY, "field place"),
    ("id slug", {"id": "2026-12-09-sampleville-femicide-25-year-sentence"}, CLEAN_DAY, "field id"),
    ("reservoir sentence", {"summary": CLEAN_SUMMARY + " " + SENTENCE}, CLEAN_DAY, "Sample Reservoir"),
    ("day summary", {}, "Free State police said a man was sentenced for the murder of his girlfriend in "
                        "Sampleville, Qwaqwa.", "day summary"),
])
def test_prefix_item_each_field_alone_fails(field, over, day, needle):
    fails = _prefix_fails(_prefix_item(**over), day)
    assert fails, field
    assert any(needle in f for f in fails), (field, fails)


# --- reviewer gaps: extensions, streets, venues, zones, person wording -----------------

@pytest.mark.parametrize("text", [
    "shot at Sample Ext. 5", "shot at ext. 5", "shot at Ext 5", "shot at Ext. 12B", "shot in Extension 3",
    "shot in Sample Extension", "shot in Sample Ext", "shot in Sample Extn 4", "shot in Sample ext.",
])
def test_extension_variants_are_flagged(text):
    assert pg.find_hits(text), text


@pytest.mark.parametrize("text", [
    "an extension of bail was refused", "the extension of the deadline", "Extension of time granted",
    "an ext is a phone number",
])
def test_generic_extension_wording_passes(text):
    assert pg.find_hits(text) == [], text


@pytest.mark.parametrize("text", [
    "shot at Sample Street", "shot on Sample Road", "shot on Sample Avenue", "shot on Sample Drive",
    "shot on Sample Lane", "shot on Sample Crescent", "shot on Voortrekker Rd", "shot on Sample Ave",
])
def test_street_names_without_a_house_number_are_flagged(text):
    assert pg.find_hits(text), text


@pytest.mark.parametrize("text", [
    "an estimated street value of R94 million", "shot on the M39 Road", "shot on the N1 road",
    "found in Port St Johns", "a street vendor was shot", "on the road",
])
def test_generic_street_wording_passes(text):
    assert pg.find_hits(text) == [], text


@pytest.mark.parametrize("text", [
    "shot at Sample Tavern", "shot in Sample Tavern", "shot at Sample Shebeen", "found at Sample Spaza",
    "found at Sample Primary School", "taken to Sample Clinic", "found at the Sample Church",
    "found inside Sample Hostel", "found from Sample Mine",
])
def test_venues_after_at_in_and_to_are_flagged(text):
    assert pg.find_hits(text), text


@pytest.mark.parametrize("text", [
    "shot at a tavern", "found in a school", "taken to the clinic", "shot at the shop", "in school",
])
def test_unnamed_venues_pass(text):
    assert pg.find_hits(text) == [], text


@pytest.mark.parametrize("text", [
    "shot in Zone 3", "shot in Section A", "shot in Block C", "shot in Ward 12", "shot in Phase 2",
    "shot in Sample Section 5", "shot in Zone 3, Sample",
])
def test_zone_section_block_ward_are_flagged(text):
    assert pg.find_hits(text), text


@pytest.mark.parametrize("text", [
    "charged under Section A of the Act", "section 51 of the Act", "Phase 2 of the plan was approved",
    "a block of flats", "the ward was closed",
])
def test_statute_and_generic_zone_wording_passes(text):
    assert pg.find_hits(text) == [], text


@pytest.mark.parametrize("text", [
    "a woman was found", "a man was found", "a learner was found", "child last seen on Monday",
    "an initiate died", "toddler drowned", "remains found", "a corpse was found", "she was strangled",
    "the body was dumped", "the family of the late Mr X", "a girl went missing", "a boy was taken",
    "the minor was rescued", "a pensioner was robbed",
])
def test_person_wording_triggers_the_check(text):
    assert pg.is_person_item(text), text
    assert pg.item_involves_private_person(_item(title="Notice", summary=text))


@pytest.mark.parametrize("text", [
    "The municipality said the reservoir will be refilled.", "The water utility announced a tariff change.",
    "No headline quarterly figure changed.",
])
def test_institution_wording_does_not_trigger_the_check(text):
    assert not pg.is_person_item(text), text


def test_person_wording_trigger_catches_a_leak_that_the_old_wording_missed():
    item = _item(title="Remains found", summary="Remains were found near Sample Reservoir.", id="2026-12-09-remains")
    assert _fails(item)


# --- allowlist ----------------------------------------------------------------------

def test_allowlisted_phrase_with_reason_passes():
    item = _item(summary="Police said a man was shot dead at Sample Dam.")
    assert _fails(item)
    assert _fails(item, _allow(item["id"], "Sample Dam")) == []


def test_allowlist_matching_is_exact_and_normalised():
    item = _item(summary="Police said a man was shot dead at Sample Dam and Example Village.")
    assert len(_fails(item, _allow(item["id"], "Sample Dam"))) == 1
    assert len(_fails(item, _allow(item["id"], "sample-dam"))) == 1
    assert len(_fails(item, _allow(item["id"], "SAMPLE_DAM"))) == 1
    # a part of the phrase, or a longer phrase, does not clear it
    for phrase in ("Sample", "Dam Example", "Sample Dam and Example"):
        assert len(_fails(item, _allow(item["id"], phrase))) == 2, phrase


def test_allowlist_clears_only_that_item():
    item = _item(summary="Police said a man was shot dead at Sample Dam.")
    other = _item(id="2026-12-09-other", summary="A man was shot dead at Sample Dam.")
    assert _fails(other, _allow(item["id"], "Sample Dam"))


def test_allowlist_covers_id_and_text_for_the_same_place():
    item = _item(id="2026-12-02-orange-farm-missing", place="Orange Farm, Gauteng",
                 title="Police open 51 missing persons cases", summary="Police opened cases.")
    assert len(_fails(item)) == 2
    assert _fails(item, _allow(item["id"], "Orange Farm")) == []


def test_item_entry_does_not_clear_the_day_summary():
    item = _item(summary="Police said a man was shot dead at Sample Dam.")
    day = "A man was shot dead at Sample Dam."
    assert pg.check_day_summary("2026-12-09", day, [item], _allow(item["id"], "Sample Dam"))
    assert pg.check_day_summary("2026-12-09", day, [item], _allow("day:2026-12-09", "Sample Dam")) == []
    # and a day entry does not clear the item
    assert _fails(item, _allow("day:2026-12-09", "Sample Dam"))


@pytest.mark.parametrize("phrase", [
    "farm", "Farm", "village", "reservoir", "dam", "river", "kraal", "plaas", "informal settlement",
    "street", "road", "school", "tavern", "ext", "extension", "section", "zone", "area", "town",
])
def test_allowlist_entry_that_is_a_single_marker_word_is_banned(phrase):
    good, errors = pg.validate_allowlist([_entry("x", phrase)], TODAY)
    assert good == [] and errors and "single marker word" in errors[0]


@pytest.mark.parametrize("missing", ["item", "phrase", "decision", "reviewer", "date", "source_url", "reason"])
def test_allowlist_entry_with_a_missing_field_fails(missing):
    entry = _entry("x", "Sample Dam")
    del entry[missing]
    good, errors = pg.validate_allowlist([entry], TODAY)
    assert good == [] and errors and missing in errors[0]


@pytest.mark.parametrize("over,needle", [
    ({"decision": "maybe"}, "decision"),
    ({"reviewer": "Helper Bot"}, "reviewer"),
    ({"reviewer": "someone"}, "reviewer"),
    ({"date": "9 Dec 2026"}, "date"),
    ({"date": "2027-01-01"}, "date"),
    ({"source_url": "not a link"}, "source_url"),
    ({"item": "2026-*"}, "wildcards"),
    ({"extra": 1}, "unknown keys"),
    ({"legacy": "yes"}, "legacy"),
    ({"legacy": True}, "expires"),
    ({"decision": "redact-pending"}, "expires"),
    ({"expires": "2026-12-30"}, "only for legacy"),
    ({"legacy": True, "expires": "soon"}, "expires"),
])
def test_allowlist_entry_with_a_bad_field_fails(over, needle):
    entry = _entry("x", "Sample Dam")
    entry.update(over)
    good, errors = pg.validate_allowlist([entry], TODAY)
    assert good == [] and errors and needle in errors[0], errors


def test_valid_role_words_are_accepted():
    for role in ("source reviewer", "critic reviewer", "independent reviewer", "privacy reviewers", "owner"):
        good, errors = pg.validate_allowlist([_entry("x", "Sample Dam", reviewer=role)], TODAY)
        assert errors == [] and good, role


def test_legacy_entry_needs_a_future_expiry_and_an_expired_one_fails():
    item = _item(summary="Police said a man was shot dead at Sample Dam.")
    ok = _entry(item["id"], "Sample Dam", legacy=True, decision="redact-pending", expires="2026-12-23")
    good, errors = pg.validate_allowlist([ok], TODAY)
    assert errors == [] and len(good) == 1
    good, errors = pg.validate_allowlist([ok], date(2026, 12, 24))
    assert good == [] and "expired" in errors[0]
    good, errors = pg.validate_allowlist([ok], date(2026, 12, 23))
    assert errors == []
    assert _fails(item, good) == []
    # an expired entry no longer clears the hit, so the gate fails again
    expired, _ = pg.validate_allowlist([ok], date(2027, 1, 1))
    assert _fails(item, expired)


@pytest.mark.parametrize("reason", [
    "", "   ", "ok", "fine", "xkcd qwrty plmnb zxcvb", "asdf asdf asdf asdf", "lorem ipsum dolor sit amet",
    "this is fine and ok to keep", "bbbbbbbbbbbbbbbbbbbbbbb ccccccccccccccc dddddddddddddd eeeeeeeeee",
    "n/a n/a n/a n/a", "public",
])
def test_allowlist_reason_that_is_filler_or_gibberish_fails(reason):
    good, errors = pg.validate_allowlist([_entry("x", "Sample Dam", reason=reason)], TODAY)
    assert good == [] and errors and "reason" in errors[0], reason


def test_allowlist_reason_that_gives_a_decision_basis_passes():
    for reason in (
        "Public place named at town level in the cited statement.",
        "The cited court report names the dam; no victim home or family is given.",
    ):
        assert pg.reason_problem(reason) is None, reason


def test_allowlist_file_errors_fail_closed(tmp_path):
    bad = tmp_path / "place_allowlist.json"
    bad.write_text("{not json")
    assert pg.load_allowlist(bad)[1]
    bad.write_text(json.dumps({"entries": "nope"}))
    assert pg.load_allowlist(bad)[1]
    bad.write_text(json.dumps({"entries": [{"item": "x", "phrase": "Sample Dam"}]}))
    entries, errors = pg.load_allowlist(bad, TODAY)
    assert entries == [] and any("reason" in e for e in errors)
    assert pg.load_allowlist(tmp_path / "missing.json") == ([], [])


def test_stale_unknown_and_foreign_source_entries_are_reported():
    item = _item()
    catalog = {"days": [{"date": "2026-12-09", "summary": "x", "items": [item]}]}
    stale = _allow(item["id"], "Sample Dam")
    assert any("clears nothing" in f for f in pg.check_catalog(catalog, stale, report_unused=True))
    unknown = _allow("no-such-item", "Sample Dam")
    assert any("not in the catalog" in f for f in pg.check_catalog(catalog, unknown, report_unused=True))
    assert pg.check_catalog(catalog, [], report_unused=True) == []
    dirty = dict(item, summary="Police said a man was shot dead at Sample Dam.")
    catalog = {"days": [{"date": "2026-12-09", "summary": "x", "items": [dirty]}]}
    ok = _allow(dirty["id"], "Sample Dam")
    assert pg.check_catalog(catalog, ok, report_unused=True) == []
    foreign = _allow(dirty["id"], "Sample Dam", source_url="https://example.org/other")
    assert any("not one of that item's cited sources" in f
               for f in pg.check_catalog(catalog, foreign, report_unused=True))


# --- wiring and live data ---------------------------------------------------

def _raw_catalog():
    return json.loads((pg.ROOT / "data" / "sweeps.json").read_text(encoding="utf-8"))


def test_sweeps_validate_refuses_a_village_in_the_item_id_and_text():
    catalog = _raw_catalog()
    base = copy.deepcopy(catalog["days"][0]["items"][0])
    bad = dict(base, id="2026-12-09-example-village-murder", title="Man sentenced for murder",
               summary="A man was sentenced for murder. " + SENTENCE)
    catalog["days"][0]["items"].append(bad)
    fails = [f for f in sweeps.validate(catalog) if "example-village-murder" in f]
    assert any("place_guard" in f and "field id" in f for f in fails)
    assert any("place_guard" in f and "Sample Reservoir" in f for f in fails)


def test_sweeps_validate_refuses_a_bare_village_in_place_and_summary():
    catalog = _raw_catalog()
    base = copy.deepcopy(catalog["days"][0]["items"][0])
    bad = dict(base, id="2026-12-09-bare-village-murder", place="Sampleville, Qwaqwa",
               title="Man sentenced for murder",
               summary="A man was sentenced for murder in Sampleville, Qwaqwa.")
    catalog["days"][0]["items"].append(bad)
    fails = [f for f in sweeps.validate(catalog) if "bare-village-murder" in f]
    assert any("field place" in f for f in fails) and any("field summary" in f for f in fails)


def test_committed_catalog_passes_the_place_check_with_the_committed_allowlist():
    """Needs the wording changes in the separate redaction pull request to be on main first."""
    catalog = _raw_catalog()
    allow, errors = pg.load_allowlist()
    assert errors == []
    assert pg.check_catalog(catalog, allow, report_unused=True) == []
    raw = pg.check_catalog(catalog, [])
    assert raw and len(allow) == len({(e["item"], e["key"]) for e in allow})


def test_committed_allowlist_is_valid_and_every_entry_is_reviewable():
    allow, errors = pg.load_allowlist()
    assert errors == []
    assert len(allow) >= 5
    for entry in allow:
        assert entry["decision"] in pg.DECISIONS
        assert entry["source_url"].startswith("https://")
        if entry.get("legacy") or entry["decision"] == "redact-pending":
            assert entry["expires"] > entry["date"]
    dropped = {"2026-12-01-high-court-bail", "2026-12-02-nw-initiation-rescues"}
    assert not dropped & {e["item"] for e in allow}


def test_popia_gate_main_runs_the_place_check(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    for src in (pg.ROOT / "data").glob("*.csv"):
        (data / src.name).write_bytes(src.read_bytes())
    (data / "manifest.json").write_bytes((pg.ROOT / "data" / "manifest.json").read_bytes())
    catalog = {"version": 1, "days": [{"date": "2026-12-09", "summary": "s", "items": [
        _item(summary=SENTENCE)]}]}
    (data / "sweeps.json").write_text(json.dumps(catalog))
    assert popia_gate.main(["popia", str(data)]) == 1
    out = capsys.readouterr().out
    assert "place_guard 2026-12-09/2026-12-09-bloemfontein-femicide-sentence" in out
    entries = [_entry(_item()["id"], "Sample Reservoir"), _entry(_item()["id"], "Example Village")]
    (data / "place_allowlist.json").write_text(json.dumps({"entries": entries}))
    assert popia_gate.main(["popia", str(data)]) == 0
    stale = entries + [_entry(_item()["id"], "Nowhere Dam")]
    (data / "place_allowlist.json").write_text(json.dumps({"entries": stale}))
    assert popia_gate.main(["popia", str(data)]) == 1
    (data / "place_allowlist.json").write_text(json.dumps({"entries": [dict(e, reason="ok") for e in entries]}))
    assert popia_gate.main(["popia", str(data)]) == 1


def test_popia_gate_does_not_scan_the_station_data_for_place_names():
    """Station, district and province names are the allowed list, not text to check."""
    towns = _towns()
    stations = (pg.ROOT / "data" / "stations_q2_2026_27_layers.csv").read_text(encoding="utf-8")
    assert stations and towns.size > 1000
    assert popia_gate.check_tree(pg.ROOT / "data") == []


def test_popia_gate_default_run_passes_on_committed_data():
    """Needs the wording changes in the separate redaction pull request to be on main first."""
    assert popia_gate.check_sweep_places() == []
    assert popia_gate.main(["popia", str(pg.ROOT / "data")]) == 0


# --- headline subject: "<Name> woman" (round 3) -------------------------------

@pytest.mark.parametrize("text", [
    "Sampleville woman found dead",
    "Sampleville man sentenced to 25 years",
    "Sampleville child last seen on Monday",
    "Sampleville boy drowns in a dam",
    "Sampleville girl reported missing",
    "Sampleville teen stabbed",
    "Sampleville toddler drowned",
    "Sampleville learner missing",
    "Sampleville pensioner robbed",
    "Sampleville mother and her son killed",
    "Police arrest Sampleville father over murder",
    "Sampleville's woman found dead",
])
def test_headline_subject_with_a_village_before_a_person_word_fails(text):
    item = _item(title=text, summary="Police said a person was found dead.")
    assert any("Sampleville" in f for f in _fails(item)), text


@pytest.mark.parametrize("text", [
    "Qwaqwa man sentenced to 25 years",
    "Bloemfontein woman found dead",
    "Free State woman found dead",
    "Local woman found dead",
    "Young man killed",
    "Police said a man was killed",
    "A woman was found dead in Qwaqwa",
])
def test_headline_subject_with_a_town_or_no_name_passes(text):
    item = _item(title=text, summary="Police said a person was found dead in Qwaqwa.")
    assert not any(pg.HEADLINE_KIND in f for f in _fails(item)), text


def test_headline_subject_in_the_summary_fails():
    item = _item(summary="Police said a Sampleville woman was found dead.")
    assert any(pg.HEADLINE_KIND in f and "Sampleville" in f for f in _fails(item))


def test_headline_subject_in_the_day_summary_fails():
    items = [_item()]
    fails = pg.check_day_summary("2026-12-09", "Police said a Sampleville woman was found dead.", items, [])
    assert any(pg.HEADLINE_KIND in f and "Sampleville" in f for f in fails)
    clean = pg.check_day_summary("2026-12-09", "Police said a Qwaqwa man was found dead.", items, [])
    assert not any(pg.HEADLINE_KIND in f for f in clean)


@pytest.mark.parametrize("slug", [
    "2026-12-09-sampleville-woman-found-dead",
    "2026-12-09-sampleville-man-sentenced",
    "2026-12-09-sampleville-child-missing",
])
def test_headline_subject_in_the_id_slug_fails(slug):
    item = _item(id=slug)
    assert any("field id" in f and "sampleville" in f for f in _fails(item)), slug


def test_headline_subject_in_the_id_slug_passes_for_a_town():
    item = _item(id="2026-12-09-qwaqwa-man-sentenced")
    assert not any(pg.HEADLINE_KIND in f for f in _fails(item))


def test_committed_town_list_has_only_the_documented_keys():
    doc = json.loads((pg.ROOT / "data" / "place_towns.json").read_text(encoding="utf-8"))
    assert set(doc) <= {"version", "note", "sources", "places", "manual"}


# --- headline subject: villager, suspect, family -------------------------------

@pytest.mark.parametrize("text", [
    "Sampleville villager killed in an attack",
    "Sampleville villagers displaced after floods",
    "Sampleville suspect arrested",
    "Sampleville suspects appear in court",
    "Sampleville family mourns a murdered son",
    "Sampleville families await news",
])
def test_headline_subject_villager_suspect_family_fails(text):
    item = _item(title=text, summary="Police said a person was found dead.")
    assert any("Sampleville" in f for f in _fails(item)), text


@pytest.mark.parametrize("text", [
    "Qwaqwa villager killed in an attack",
    "Bloemfontein suspect arrested",
    "Free State family mourns",
])
def test_headline_subject_villager_suspect_family_passes_for_a_town(text):
    item = _item(title=text, summary="Police said a person was found dead in Qwaqwa.")
    assert not any(pg.HEADLINE_KIND in f for f in _fails(item)), text


@pytest.mark.parametrize("slug", [
    "2026-12-09-sampleville-villager-killed",
    "2026-12-09-sampleville-suspect-arrested",
    "2026-12-09-sampleville-family-mourns",
])
def test_headline_subject_villager_suspect_family_in_id_slug_fails(slug):
    assert any("field id" in f and "sampleville" in f for f in _fails(_item(id=slug))), slug


def test_family_of_the_late_still_counts_as_person_wording():
    assert pg.is_person_item("Police spoke to the family of the late Mr X")


# --- villager wording (round 6) -------------------------------------------------

def test_villager_only_item_with_a_sub_town_place_is_flagged():
    item = {"id": "2026-12-09-sampleville-rescue", "kind": "news",
            "title": "Villagers rescued from a school",
            "place": "Sampleville, Qwaqwa",
            "summary": "Villagers said the school was closed.",
            "sources": []}
    assert pg.item_involves_private_person(item)
    assert any("Sampleville" in f for f in _fails(item))


def test_villager_wording_does_not_flag_a_town_level_place():
    item = {"id": "2026-12-09-qwaqwa-rescue", "kind": "news",
            "title": "Villagers rescued from a school",
            "place": "Qwaqwa, Free State",
            "summary": "Villagers said the school in Qwaqwa was closed.",
            "sources": []}
    assert pg.item_involves_private_person(item)
    assert _fails(item) == []


def test_villager_word_is_matched_as_a_whole_word():
    assert pg.is_person_item("villagers said")
    assert pg.is_person_item("a villager said")
    assert not pg.is_person_item("village life")
