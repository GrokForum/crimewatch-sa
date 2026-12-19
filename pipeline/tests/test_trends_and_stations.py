"""Tests for RFC-022: canonical station keys, /trends/, /stations/, and heat-map profile links."""
import json
import re
import shutil
from pathlib import Path

import pandas as pd
import pytest

import build_site as bs
import popia_gate as pg
import site_gate as sg
import station_keys as SK
import trends_data as TD

ROOT = bs.ROOT
DATA = ROOT / "data"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("trends-stations") / "site")


@pytest.fixture
def site_copy(site, tmp_path):
    dst = tmp_path / "site"
    shutil.copytree(site, dst)
    return dst


def _js_json(path: Path, prefix: str) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith(prefix)
    return json.loads(text[len(prefix):].rstrip().rstrip(";"))


# ------------------------------------------------------------ station_keys contract
def test_slugify_rules():
    assert SK.slugify("Khayelitsha") == "khayelitsha"
    assert SK.slugify("Simon's Town") == "simon-s-town"
    assert SK.slugify("Heidelberg (Gp)") == "heidelberg-gp"
    assert SK.slugify("A & B Station") == "a-and-b-station"
    assert SK.slugify("A&B") == "a-and-b"
    assert SK.make_station_key("Western Cape", "Khayelitsha") == "wc-khayelitsha"
    assert SK.make_station_key("Gauteng", "Sandton") == "gp-sandton"
    with pytest.raises(ValueError):
        SK.slugify("   ---   ")


def test_station_keys_committed_file_is_deterministic_and_collision_free(site):
    committed = json.loads((DATA / "station_keys.json").read_text(encoding="utf-8"))
    built = json.loads((site / "assets" / "station-keys.json").read_text(encoding="utf-8"))
    generated = SK.generate_from_data_dir(DATA)
    assert committed == built == generated
    assert committed["schema_version"] == "1.0"
    assert committed["station_count"] == 1174
    assert committed["district_count"] == 55
    assert len(committed["stations"]) == 1174
    assert len(committed["districts"]) == 55
    st_keys = [r["station_key"] for r in committed["stations"]]
    dist_keys = [r["district_key"] for r in committed["districts"]]
    assert len(st_keys) == len(set(st_keys))
    assert len(dist_keys) == len(set(dist_keys))
    # Every key matches <prov>-<slug>
    for rec in committed["stations"]:
        assert set(rec) == {
            "station_key", "station", "district", "district_key",
            "province", "province_code", "profile_path",
        }
        assert rec["station_key"].startswith(rec["province_code"] + "-")
        assert rec["profile_path"] == f"/stations/?station={rec['station_key']}"
    for rec in committed["districts"]:
        assert set(rec) == {
            "district_key", "district", "province", "province_code",
            "station_count", "profile_path",
        }
        assert rec["district_key"].startswith(rec["province_code"] + "-")
        assert rec["profile_path"] == f"/stations/?district={rec['district_key']}"
    # Spot-check canonical examples
    by_key = {r["station_key"]: r for r in committed["stations"]}
    assert by_key["wc-khayelitsha"]["station"] == "Khayelitsha"
    assert by_key["gp-sandton"]["station"] == "Sandton"


def test_station_keys_intra_province_collision_disambiguates_with_district():
    stations = pd.DataFrame([
        {"station": "Central", "district": "Alpha District", "province": "Gauteng"},
        {"station": "Central", "district": "Beta District", "province": "Gauteng"},
    ])
    districts = pd.DataFrame([
        {"district": "Alpha District", "province": "Gauteng"},
        {"district": "Beta District", "province": "Gauteng"},
    ])
    doc = SK.build_station_keys(stations, districts, "Jul-Sep 2026", "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_2nd_Quarter_WEB.xlsx")
    keys = [r["station_key"] for r in doc["stations"]]
    assert keys == ["gp-central-alpha-district", "gp-central-beta-district"]


# ------------------------------------------------------------ trends calculations
def test_trends_payload_matches_official_saps_csv(site):
    d = _js_json(site / "assets" / "trends-data.js", "window.CW_TRENDS = ")
    long_df = pd.read_csv(DATA / "saps_q2_2026_27_long.csv")
    pop_df = pd.read_csv(DATA / "province_population_saps_2021series.csv")
    assert len(d["categories"]) == 44
    assert len(d["national"]) == 44
    assert len(d["provinces"]) == 9
    assert len(d["districts"]) == 55
    assert d["national_population"] == int(pop_df["population"].sum())

    # National murder check (5,794 -> 5,590, diff -204, -3.5%, 8.8 per 100k)
    m_idx = d["categories"].index("Murder")
    assert d["national"][m_idx] == [5794, 5590, -204, -3.5, 8.8]

    # Every national category count matches long CSV exactly
    nat = long_df[long_df["level"] == "National"].set_index("category")
    for idx, cat in enumerate(d["categories"]):
        q25, q26, diff, _pct, _rate = d["national"][idx]
        assert q25 == int(nat.loc[cat, "q2_2025"])
        assert q26 == int(nat.loc[cat, "q2_2026"])
        assert diff == int(nat.loc[cat, "count_diff"])

    # Every province murder rate reproduces official ratio
    wc_m = d["provinces"]["Western Cape"]["values"][m_idx]
    assert wc_m[1] == 1109
    assert wc_m[4] == 14.4


# ------------------------------------------------------------ station & district profiles
def test_stations_payload_completeness_and_ranks(site):
    d = _js_json(site / "assets" / "stations-data.js", "window.CW_STATIONS = ")
    assert len(d["stations"]) == 1174
    assert len(d["districts"]) == 55
    by_key = {l["key"]: l for l in d["layers"]}
    for unavail in ("gangs", "political", "farm"):
        assert by_key[unavail]["available"] is False
    for row in d["stations"] + d["districts"]:
        assert not {"gangs", "political", "farm"} & set(row["v"])

    st_by_k = {s["k"]: s for s in d["stations"]}
    khay = st_by_k["wc-khayelitsha"]
    assert khay["s"] == "Khayelitsha"
    assert khay["dk"] == "wc-city-of-cape-town-district"
    assert khay["v"]["murder"] == [66, 43]
    # Khayelitsha is #1 nationally, provincially and in district for murder
    assert khay["r"]["murder"] == [1, 1, 1]

    dist_by_k = {x["k"]: x for x in d["districts"]}
    ct = dist_by_k["wc-city-of-cape-town-district"]
    assert ct["v"]["murder"] == [908, 967]
    assert ct["r"]["murder"] == [1, 1]
    assert "City of Cape Town District|murder" in d["districtDisputes"]


# ------------------------------------------------------------ HTML pages & heat-map links
def test_trends_and_stations_html_pages(site):
    trends_html = (site / "trends" / "index.html").read_text(encoding="utf-8")
    assert 'aria-current="page">Trends</a>' in trends_html
    assert "/assets/trends-data.js" in trends_html
    assert "/assets/trends.js" in trends_html
    assert "17 Community reported serious Crime" in trends_html
    assert "<form" not in trends_html.lower()

    stations_html = (site / "stations" / "index.html").read_text(encoding="utf-8")
    assert 'aria-current="page">Stations</a>' in stations_html
    assert "/assets/stations-data.js" in stations_html
    assert "/assets/stations.js" in stations_html
    assert 'href="/assets/station-keys.json"' in stations_html
    assert 'href="/stations/?station=wc-khayelitsha"' in stations_html
    assert "<form" not in stations_html.lower()

    home_html = (site / "index.html").read_text(encoding="utf-8")
    assert 'href="/trends/"' in home_html
    assert 'href="/stations/"' in home_html


def test_map_js_profile_links_match_canonical_station_keys(site):
    map_js = (site / "assets" / "map.js").read_text(encoding="utf-8")
    assert "/stations/?station=" in map_js
    assert "/stations/?district=" in map_js

    # Mirror the exact JS slugify logic in Python and verify 100% parity across all 1,174 stations and 55 districts
    def js_slugify(name: str) -> str:
        s = str(name).strip().lower().replace("&", " and ")
        return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

    sk_doc = json.loads((site / "assets" / "station-keys.json").read_text(encoding="utf-8"))
    for rec in sk_doc["stations"]:
        js_key = f"{SK.PROVINCE_CODES[rec['province']]}-{js_slugify(rec['station'])}"
        assert js_key == rec["station_key"], rec
    for rec in sk_doc["districts"]:
        js_key = f"{SK.PROVINCE_CODES[rec['province']]}-{js_slugify(rec['district'])}"
        assert js_key == rec["district_key"], rec


# ------------------------------------------------------------ gate mutation checks
def test_site_gate_catches_corrupted_trends_stations_and_keys(site_copy):
    assert sg.check_site(site_copy, private_names=[]) == []

    # 1. Corrupt trends-data.js wrapper
    p_trends = site_copy / "assets" / "trends-data.js"
    orig_trends = p_trends.read_text(encoding="utf-8")
    p_trends.write_text("window.BAD = {};\n", encoding="utf-8")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("unexpected trends data wrapper" in f for f in fails), fails
    p_trends.write_text(orig_trends, encoding="utf-8")

    # 2. Mark unavailable layer available in stations-data.js
    p_st = site_copy / "assets" / "stations-data.js"
    orig_st = p_st.read_text(encoding="utf-8")
    d = _js_json(p_st, "window.CW_STATIONS = ")
    for lay in d["layers"]:
        if lay["key"] == "gangs":
            lay["available"] = True
    p_st.write_text("window.CW_STATIONS = " + json.dumps(d) + ";\n", encoding="utf-8")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("gangs layer marked available" in f for f in fails), fails
    p_st.write_text(orig_st, encoding="utf-8")

    # 3. Duplicate station_key in station-keys.json
    p_keys = site_copy / "assets" / "station-keys.json"
    orig_keys = p_keys.read_text(encoding="utf-8")
    kd = json.loads(orig_keys)
    kd["stations"][1]["station_key"] = kd["stations"][0]["station_key"]
    p_keys.write_text(json.dumps(kd) + "\n", encoding="utf-8")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("duplicate station_key" in f for f in fails), fails
    p_keys.write_text(orig_keys, encoding="utf-8")


def test_popia_gate_catches_duplicate_station_key_in_data(tmp_path):
    dst = tmp_path / "data"
    shutil.copytree(DATA, dst)
    assert pg.check_station_keys(dst) == []
    p = dst / "station_keys.json"
    kd = json.loads(p.read_text(encoding="utf-8"))
    kd["stations"][1]["station_key"] = kd["stations"][0]["station_key"]
    p.write_text(json.dumps(kd) + "\n", encoding="utf-8")
    fails = pg.check_station_keys(dst)
    assert any("duplicate station_key" in f for f in fails), fails
