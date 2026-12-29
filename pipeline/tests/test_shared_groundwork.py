"""Wave 2 shared groundwork: geography pin, SAPS-to-MDB crosswalk, sitemap.xml, llms.txt, manifest and guardrails (RFC-023)."""
import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import build_site as bs
import saps_mdb_crosswalk as X
import shared_groundwork as G
import site_gate

ROOT = Path(__file__).resolve().parents[2]
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
STATUS_LINE = "Status: DRAFT (not indexed; robots.txt Disallow: /; noindex, nofollow)"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("wave2") / "site"
    bs.build(out, indexable=False)
    return out


# ---------------------------------------------------------------- geo pin
def test_geo_lock_pins_tag_commit_and_vintage():
    lock = json.loads((ROOT / "geo-ref.lock.json").read_text(encoding="utf-8"))
    assert lock["tag"] == "geo-v1.0.0"
    assert lock["commit_sha"] == "5174759ec5e18638d671f523521a4ebffddc5503"
    assert re.fullmatch(r"[0-9a-f]{40}", lock["commit_sha"])
    assert lock["mdb_vintage"] == "2021"
    assert lock["province_codes"] == ["EC", "FS", "GP", "KZN", "LP", "MP", "NC", "NW", "WC"]


def test_vendored_geo_files_match_lock_pins():
    lock = X.verify_pinned_files()
    for meta in lock["files"].values():
        data = (ROOT / meta["vendored_path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == meta["sha256"]


def test_tampered_vendored_file_fails_closed(tmp_path):
    for rel in ("geo-ref.lock.json", "data/geo/sa_geo_municipalities.json", "data/geo/sa_geo_saps_crosswalk.schema.json"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    p = tmp_path / "data/geo/sa_geo_municipalities.json"
    p.write_bytes(p.read_bytes() + b" ")
    with pytest.raises(X.CrosswalkError):
        X.verify_pinned_files(tmp_path)


def test_municipality_table_is_2021_slice():
    rows = X.load_municipalities()
    assert len(rows) == 257
    assert sum(1 for r in rows if r["category"] == "A") == 8
    assert {r["mdb_vintage"] for r in rows} == {"2021"}


# ---------------------------------------------------------------- crosswalk
@pytest.fixture(scope="module")
def crosswalk():
    return json.loads((ROOT / "data/sa_geo_saps_crosswalk.json").read_text(encoding="utf-8"))


def test_crosswalk_is_committed_and_current(crosswalk):
    rows, errors = X.check_all()
    assert errors == []
    assert X.render(rows) == (ROOT / "data/sa_geo_saps_crosswalk.json").read_text(encoding="utf-8")


def test_crosswalk_validates_against_pinned_schema(crosswalk):
    schema = json.loads((ROOT / "data/geo/sa_geo_saps_crosswalk.schema.json").read_text(encoding="utf-8"))
    assert X.validate_schema(crosswalk, schema) == []
    assert X.semantic_errors(crosswalk, X.load_municipalities()) == []


def test_schema_check_catches_violations(crosswalk):
    schema = json.loads((ROOT / "data/geo/sa_geo_saps_crosswalk.schema.json").read_text(encoding="utf-8"))
    bad = json.loads(json.dumps(crosswalk[:1]))
    bad[0]["province_code"] = "GT"
    assert X.validate_schema(bad, schema)
    bad = json.loads(json.dumps(crosswalk[:1]))
    bad[0]["extra"] = 1
    assert X.validate_schema(bad, schema)
    bad = json.loads(json.dumps(crosswalk[:1]))
    bad[0]["mapping_method"] = "guessed"
    assert X.validate_schema(bad, schema)
    bad = json.loads(json.dumps(crosswalk[:1]))
    del bad[0]["source_id"]
    assert X.validate_schema(bad, schema)


def test_crosswalk_covers_every_station_once(crosswalk):
    import csv
    with (ROOT / "data/stations_q2_2026_27_layers.csv").open(newline="", encoding="utf-8") as fh:
        stations = list(csv.DictReader(fh))
    assert len(stations) == 1174
    assert len(crosswalk) == 1174
    expected = {X.station_key(s["province"], s["station"]) for s in stations}
    assert {r["saps_station_code"] for r in crosswalk} == expected
    assert {r["saps_station_name"] for r in crosswalk} == {s["station"] for s in stations}


def test_crosswalk_province_codes_are_canonical(crosswalk):
    assert {r["province_code"] for r in crosswalk} <= set(X.PROVINCE_ENUM)
    assert len({r["province_code"] for r in crosswalk}) == 9


def test_crosswalk_mapping_is_conservative(crosswalk):
    munis = {m["mdb_code"]: m for m in X.load_municipalities()}
    mapped = [r for r in crosswalk if r["primary_mdb_code"] is not None]
    unmapped = [r for r in crosswalk if r["primary_mdb_code"] is None]
    assert len(mapped) + len(unmapped) == 1174
    assert len(mapped) == 320 and len(unmapped) == 854
    for r in mapped:
        assert r["mapping_method"] == "reviewed_name_match"
        assert munis[r["primary_mdb_code"]]["category"] in ("A", "B")
        assert munis[r["primary_mdb_code"]]["province_code"] == r["province_code"]
    for r in unmapped:
        assert r["mapping_method"] == "unmapped"
    for r in crosswalk:
        assert r["primary_share"] is None
        assert r["secondary_mdb_codes"] == []
        assert r["mdb_vintage"] == "2021"
    metros = set(X.METRO_DISTRICTS.values())
    assert sum(1 for r in mapped if r["primary_mdb_code"] in metros) == 284


def test_known_ambiguous_name_matches_stay_unmapped(crosswalk):
    by_key = {r["saps_station_code"]: r for r in crosswalk}
    # Kopanong station is in the Mangaung SAPS district but Kopanong LM is in Xhariep: metro rule applies.
    assert by_key["fs-kopanong"]["primary_mdb_code"] == "MAN"
    # Siyathemba station is in John Taolo Gaetsewe, Siyathemba LM is in Pixley ka Seme.
    assert by_key["nc-siyathemba"]["primary_mdb_code"] is None
    # Richmond(C) in the Northern Cape is not KZN Richmond.
    richmond = [r for r in crosswalk if r["saps_station_name"] == "Richmond(C)"]
    assert richmond and all(r["primary_mdb_code"] is None for r in richmond)
    # Ports of entry are never mapped.
    for key in ("gp-or-tambo-intern-airp", "kzn-int-airp-king-shaka", "kzn-maydon-wharf"):
        assert by_key[key]["primary_mdb_code"] is None


def test_metro_districts_map_to_their_metro(crosswalk):
    stations = {(s["province"], s["station"]): s["district"] for s in X.load_stations()}
    names = {s["station"]: s for s in X.load_stations()}
    for r in crosswalk:
        s = names[r["saps_station_name"]]
        d = (s["province"], s["district"])
        if d in X.METRO_DISTRICTS:
            assert r["primary_mdb_code"] == X.METRO_DISTRICTS[d]
    assert stations


# ---------------------------------------------------------------- sitemap
def test_sitemap_lists_public_pages_only(site):
    tree = ET.parse(site / "sitemap.xml")
    root = tree.getroot()
    assert root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"
    locs = [u.find("sm:loc", NS).text for u in root.findall("sm:url", NS)]
    assert locs[0] == "https://crimewatch.grokforum.site/"
    for path in ("/heat-map/", "/high-profile/", "/media-gap/", "/daily-sweeps/", "/method/"):
        assert "https://crimewatch.grokforum.site" + path in locs
    assert not any("404" in l or "/changes/" in l or "/data/" in l or "/assets/" in l for l in locs)
    html_pages = [p for p in site.rglob("*.html") if p.name != "404.html"]
    assert len(locs) == len(html_pages)
    for u in root.findall("sm:url", NS):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", u.find("sm:lastmod", NS).text)


def test_sitemap_is_deterministic(site, tmp_path):
    bs.build(tmp_path / "again", indexable=False)
    assert (tmp_path / "again" / "sitemap.xml").read_bytes() == (site / "sitemap.xml").read_bytes()


# ---------------------------------------------------------------- llms.txt
def test_llms_txt_required_lines(site):
    text = (site / "llms.txt").read_text(encoding="utf-8")
    assert text.startswith("# CrimeWatch SA\n")
    assert STATUS_LINE in text
    assert "Software: AGPL-3.0. Data and text: CC BY-SA 4.0." in text
    assert "Contact: privacy@grokforum.site" in text
    for url in ("https://crimewatch.grokforum.site/method/", "https://crimewatch.grokforum.site/sitemap.xml",
                "https://crimewatch.grokforum.site/manifest.json",
                "https://crimewatch.grokforum.site/data/sa_geo_saps_crosswalk.json"):
        assert url in text
    assert "indexed)" not in text.replace("not indexed", "")


def test_llms_txt_has_no_dead_internal_links(site):
    text = (site / "llms.txt").read_text(encoding="utf-8")
    for url in re.findall(r"\((https://crimewatch\.grokforum\.site[^)]*)\)", text):
        rel = url[len("https://crimewatch.grokforum.site/"):]
        target = site / rel
        assert target.is_file() or (target / "index.html").is_file(), url
    if not (site / "privacy" / "index.html").is_file():
        assert "https://crimewatch.grokforum.site/privacy/" not in text


def test_llms_txt_only_privacy_email(site):
    text = (site / "llms.txt").read_text(encoding="utf-8")
    assert set(re.findall(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", text)) == {"privacy@grokforum.site"}


# ---------------------------------------------------------------- manifest
def test_manifest_has_catalogue_keys(site):
    m = json.loads((site / "manifest.json").read_text(encoding="utf-8"))
    assert m["site_id"] == "crimewatch"
    assert m["indexable"] is False
    assert m["cadence_days"] == 1
    assert m["methodology_url"] == "https://crimewatch.grokforum.site/method/"
    assert re.match(r"\d{4}-\d{2}-\d{2}T", m["data_as_of"])
    assert m["geo_key"]["tag"] == "geo-v1.0.0"
    assert m["geo_key"]["commit_sha"] == "5174759ec5e18638d671f523521a4ebffddc5503"
    assert m["geo_key"]["mdb_vintage"] == "2021"
    assert m["datasets"][0]["stations"] == 1174
    # existing build keys are kept
    for key in ("figures_as_of", "last_updated", "data_refreshed_sast", "data_cadence", "files"):
        assert key in m
    for rel in ("sitemap.xml", "llms.txt", "data/sa_geo_saps_crosswalk.json", "data/geo-ref.lock.json"):
        assert m["files"][rel] == hashlib.sha256((site / rel).read_bytes()).hexdigest()


def test_site_serves_crosswalk_and_lock(site):
    assert (site / "data/sa_geo_saps_crosswalk.json").read_bytes() == (ROOT / "data/sa_geo_saps_crosswalk.json").read_bytes()
    assert (site / "data/geo-ref.lock.json").read_bytes() == (ROOT / "geo-ref.lock.json").read_bytes()


# ---------------------------------------------------------------- guardrails
def test_indexing_guardrails_stay_on(site):
    assert (site / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"
    for p in site.rglob("*.html"):
        html = p.read_text(encoding="utf-8")
        assert '<meta name="robots" content="noindex, nofollow">' in html, p
        assert 'class="draft"' in html and "DRAFT" in html, p


def test_site_gate_passes_with_groundwork_files(site):
    assert site_gate.check_site(site) == []


def test_changes_directory_is_kept_in_repo():
    assert (ROOT / "changes").is_dir()
    assert list((ROOT / "changes").glob("RFC-*.md"))
    assert (ROOT / "changes" / "RFC-023.md").is_file()


def test_shared_privacy_rules_published_verbatim(site):
    import html as html_lib
    html = html_lib.unescape((site / "privacy" / "index.html").read_text(encoding="utf-8"))
    import site_content as C
    assert len(C.PRIVACY_RULES) == 10
    for rule in C.PRIVACY_RULES:
        assert rule in html
    assert "Corrections and removal requests go to privacy@grokforum.site." in html


def test_only_privacy_email_in_site(site):
    for p in site.rglob("*"):
        if p.is_file():
            found = set(a.lower() for a in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", p.read_text(encoding="utf-8")))
            assert found <= {"privacy@grokforum.site"}, p
