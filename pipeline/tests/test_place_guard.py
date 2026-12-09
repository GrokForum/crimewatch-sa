"""RFC-020: sub-town place-name check for items about private people.

All place names in the fixtures are invented ("Sample", "Example", "Doornvlei").
"""
import copy
import json

import pytest

import place_guard as pg
import popia_gate
import sweeps

SENTENCE = "SAPS said her body was found near Sample Reservoir in Example Village on 20 January 2025."


def _item(**over):
    base = {
        "id": "2026-12-09-sampletown-femicide-sentence",
        "kind": "official",
        "title": "Man sentenced to 25 years for the murder of his girlfriend in Sampletown",
        "place": "Sampletown, Free State",
        "summary": "Free State police said a man was sentenced to 25 years for murder in Sampletown.",
        "label": "Alleged",
        "sources": [{"title": "SAPS statement", "url": "https://www.saps.gov.za/news/example.php"}],
    }
    base.update(over)
    return base


def _fails(item, allow=None):
    return pg.check_item("2026-12-09", item, allow or [])


def _allow(item, phrase, reason="Public place named at town level in the cited statement."):
    entries, errors = pg.validate_allowlist([{"item": item, "phrase": phrase, "reason": reason}])
    assert errors == []
    return entries


# --- the 9 December pattern (synthetic names) -------------------------------

def test_nine_december_sentence_pattern_fails_naming_item_field_and_phrase():
    fails = _fails(_item(summary=SENTENCE))
    text = "\n".join(fails)
    assert len(fails) == 2
    assert "2026-12-09/2026-12-09-sampletown-femicide-sentence" in text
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
    "Sampletown SAPS and Doornvlei police station",
    "Section 51 of the Criminal Law Act",
    "charged under section 18 of the Act",
    "On 7 December at Main Road police stopped a vehicle",
    "arrested 6 suspects on Church Road",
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
                 "2026-12-09-shot-near-sample-school", "2026-12-09-murder-ext-10-sampletown",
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


# --- allowlist --------------------------------------------------------------

def test_allowlisted_phrase_with_reason_passes():
    item = _item(summary="Police said a man was shot dead at Sample Dam.")
    assert _fails(item)
    assert _fails(item, _allow(item["id"], "Sample Dam")) == []


def test_allowlist_clears_only_that_item_and_that_phrase():
    item = _item(summary="Police said a man was shot dead at Sample Dam and Example Village.")
    fails = _fails(item, _allow(item["id"], "Sample Dam"))
    assert len(fails) == 1 and "Example Village" in fails[0]
    other = _item(id="2026-12-09-other", summary="A man was shot dead at Sample Dam.")
    assert _fails(other, _allow(item["id"], "Sample Dam"))


def test_allowlist_covers_id_and_text_for_the_same_place():
    item = _item(id="2026-12-02-orange-farm-missing", place="Orange Farm, Gauteng",
                 title="Police open 51 missing persons cases", summary="Police opened cases.")
    assert len(_fails(item)) == 2
    assert _fails(item, _allow(item["id"], "Orange Farm")) == []


@pytest.mark.parametrize("entry", [
    {"item": "x", "phrase": "Sample Dam"},
    {"item": "x", "phrase": "Sample Dam", "reason": ""},
    {"item": "x", "phrase": "Sample Dam", "reason": "ok"},
    {"item": "x", "phrase": "Sample Dam", "reason": "   "},
    {"item": "*", "phrase": "Sample Dam", "reason": "Public place named at town level."},
    {"item": "", "phrase": "Sample Dam", "reason": "Public place named at town level."},
    {"item": "x", "phrase": "", "reason": "Public place named at town level."},
    {"item": "x", "phrase": "Sample Dam", "reason": "Public place named at town level.", "extra": 1},
    "not an object",
])
def test_allowlist_entry_without_a_real_reason_fails(entry):
    good, errors = pg.validate_allowlist([entry])
    assert good == [] and errors


def test_allowlist_file_errors_fail_closed(tmp_path):
    bad = tmp_path / "place_allowlist.json"
    bad.write_text("{not json")
    assert pg.load_allowlist(bad)[1]
    bad.write_text(json.dumps({"entries": "nope"}))
    assert pg.load_allowlist(bad)[1]
    bad.write_text(json.dumps({"entries": [{"item": "x", "phrase": "Sample Dam"}]}))
    entries, errors = pg.load_allowlist(bad)
    assert entries == [] and any("reason" in e for e in errors)
    assert pg.load_allowlist(tmp_path / "missing.json") == ([], [])


def test_stale_allowlist_entries_are_reported():
    catalog = {"days": [{"date": "2026-12-09", "summary": "x", "items": [_item()]}]}
    stale = _allow("2026-12-09-sampletown-femicide-sentence", "Sample Dam")
    assert any("clears nothing" in f for f in pg.check_catalog(catalog, stale, report_unused=True))
    unknown = _allow("no-such-item", "Sample Dam")
    assert any("not in the catalog" in f for f in pg.check_catalog(catalog, unknown, report_unused=True))
    assert pg.check_catalog(catalog, [], report_unused=True) == []


# --- wiring and live data ---------------------------------------------------

def test_sweeps_validate_refuses_a_village_in_the_item_id_and_text():
    catalog = sweeps.load()
    base = copy.deepcopy(catalog["days"][0]["items"][0])
    bad = dict(base, id="2026-12-09-example-village-murder", title="Man sentenced for murder",
               summary="A man was sentenced for murder. " + SENTENCE)
    catalog["days"][0]["items"].append(bad)
    fails = sweeps.validate(catalog)
    assert any("place_guard" in f and "field id" in f for f in fails)
    assert any("place_guard" in f and "Sample Reservoir" in f for f in fails)


def test_committed_catalog_passes_the_place_check_with_the_committed_allowlist():
    catalog = json.loads((pg.ROOT / "data" / "sweeps.json").read_text(encoding="utf-8"))
    allow, errors = pg.load_allowlist()
    assert errors == []
    assert pg.check_catalog(catalog, allow, report_unused=True) == []
    # and the committed allowlist is what clears the legitimate or reviewed hits
    raw = pg.check_catalog(catalog, [])
    assert raw and len(allow) == len({(e["item"], e["phrase"]) for e in allow})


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
    assert "place_guard 2026-12-09/2026-12-09-sampletown-femicide-sentence" in out
    # a reasoned allowlist entry for both phrases clears it; a stale one does not
    (data / "place_allowlist.json").write_text(json.dumps({"entries": [
        {"item": _item()["id"], "phrase": "Sample Reservoir", "reason": "Test fixture public place cleared."},
        {"item": _item()["id"], "phrase": "Example Village", "reason": "Test fixture public place cleared."},
    ]}))
    assert popia_gate.main(["popia", str(data)]) == 0
    (data / "place_allowlist.json").write_text(json.dumps({"entries": [
        {"item": _item()["id"], "phrase": "Sample Reservoir", "reason": "Test fixture public place cleared."},
        {"item": _item()["id"], "phrase": "Example Village", "reason": "Test fixture public place cleared."},
        {"item": _item()["id"], "phrase": "Nowhere Dam", "reason": "Test fixture stale entry here."},
    ]}))
    assert popia_gate.main(["popia", str(data)]) == 1


def test_popia_gate_default_run_passes_on_committed_data():
    assert popia_gate.check_sweep_places() == []
    assert popia_gate.main(["popia", str(pg.ROOT / "data")]) == 0
