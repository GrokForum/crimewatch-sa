"""Tests for the static site generator and the site POPIA/hygiene gate."""
import json
import re
import shutil
from pathlib import Path

import pandas as pd
import pytest

import build_site as bs
import site_content as C
import site_gate as sg

ROOT = bs.ROOT
PAGES = ["index.html", "heat-map/index.html", "trends/index.html", "stations/index.html",
         "high-profile/index.html", "media-gap/index.html", "daily-sweeps/index.html", "method/index.html", "privacy/index.html"]
# Official SAPS Q2 2026/27 ratios per 100,000 (PDF slides 21 and 43): murder, rape.
OFFICIAL_RATIOS = {
    "Eastern Cape": (16.2, 23.3), "Free State": (6.6, 20.9), "Gauteng": (8.1, 10.1),
    "KwaZulu-Natal": (9.0, 16.8), "Limpopo": (2.6, 16.7), "Mpumalanga": (4.8, 14.3),
    "North West": (5.1, 17.1), "Northern Cape": (6.0, 21.0), "Western Cape": (14.4, 15.1),
}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("site") / "site")


@pytest.fixture
def site_copy(site, tmp_path):
    dst = tmp_path / "site"
    shutil.copytree(site, dst)
    return dst


def map_data(site):
    text = (site / "assets" / "map-data.js").read_text()
    return json.loads(text[len("window.CW_DATA = "):].rstrip().rstrip(";"))


def test_pages_exist(site):
    for rel in PAGES + ["404.html", "robots.txt", "_config.yml", "assets/site.css", "assets/map.js", "assets/map-data.js", "assets/trends.js", "assets/trends-data.js", "assets/stations.js", "assets/stations-data.js", "assets/station-keys.json", "assets/sweeps.js", "assets/sweeps-data.js", "assets/health-line.js", "manifest.json"]:
        assert (site / rel).is_file(), rel
    cfg = (site / "_config.yml").read_text(encoding="utf-8")
    assert "README.md" in cfg and "changes/" in cfg and "STATUS.md" in cfg


def test_build_is_deterministic(tmp_path, monkeypatch):
    monkeypatch.setenv("CW_BUILD_DATE", "2026-11-28")
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    site = bs.build(tmp_path / "once")
    other = bs.build(tmp_path / "again")
    for path in sorted(site.rglob("*")):
        if path.is_file():
            rel = path.relative_to(site)
            assert path.read_bytes() == (other / rel).read_bytes(), rel


def test_gate_passes_on_generated_site(site):
    assert sg.check_site(site, private_names=[]) == []


def test_every_page_is_draft_noindex(site):
    for rel in PAGES:
        html = (site / rel).read_text()
        assert '<meta name="robots" content="noindex, nofollow">' in html
        assert "<strong>DRAFT.</strong>" in html
    assert "Disallow: /" in (site / "robots.txt").read_text()


def test_menu_has_required_layers(site):
    html = (site / "heat-map" / "index.html").read_text()
    for key in ["gbv_sexual_offences", "gbv_rape", "kidnapping", "murder", "attempted_murder", "all_17_serious"]:
        assert f'value="{key}"' in html
    for key in ["gangs", "political", "farm"]:
        assert re.search(rf'value="{key}"[^>]*>[^<]*no station-level SAPS data', html), key


def test_gang_political_farm_are_unavailable_not_zero(site):
    d = map_data(site)
    by_key = {l["key"]: l for l in d["layers"]}
    for key in ["gangs", "political", "farm"]:
        assert by_key[key]["available"] is False
    for row in d["stations"] + d["districts"]:
        assert not {"gangs", "political", "farm"} & set(row["v"])
    for info in d["provinces"].values():
        assert not {"gangs", "political", "farm"} & set(info["values"])


def test_levels_are_province_district_station_only(site):
    d = map_data(site)
    assert len(d["provinces"]) == 9
    assert len(d["districts"]) == 55
    assert len(d["stations"]) == 1174
    assert set(d["stations"][0]) == {"s", "d", "p", "v"}


def test_station_values_match_layers_csv(site):
    d = map_data(site)
    st = pd.read_csv(ROOT / "data" / "stations_q2_2026_27_layers.csv")
    assert sum(r["v"]["murder"][0] for r in d["stations"]) == int(st["murder"].sum())
    assert sum(r["v"]["kidnapping"][0] for r in d["stations"]) == int(st["kidnapping"].sum()) == 4934


def test_province_rates_reproduce_official_ratios(site):
    d = map_data(site)
    for prov, (murder, rape) in OFFICIAL_RATIOS.items():
        assert d["provinces"][prov]["values"]["murder"][2] == murder, prov
        assert d["provinces"][prov]["values"]["gbv_rape"][2] == rape, prov


def test_district_disputes_shipped(site):
    d = map_data(site)
    assert d["districtDisputes"]["City of Cape Town District|murder"] == [908, 912]


def test_all_external_links_are_on_the_source_register(site):
    import sweeps
    allowed = {u for _t, u, _k in C.SOURCES.values()} | sweeps.citation_urls(sweeps.load())
    privacy_links = {
        "https://inforegulator.org.za/",
        "https://www.goatcounter.com/",
        "https://www.goatcounter.com/help/privacy",
        "https://www.goatcounter.com/help/pixel",
    }
    for rel in PAGES:
        page_allowed = allowed | privacy_links if rel == "privacy/index.html" else allowed
        for href in re.findall(r'href="(https?://[^"]+)"', (site / rel).read_text()):
            assert href.replace("&amp;", "&") in page_allowed, (rel, href)


def test_one_in_nine_is_disputed_and_sadhs_established(site):
    text = (site / "high-profile" / "index.html").read_text()
    assert re.search(r'data-label="Disputed">Disputed</span>[^<]*1 in 9', text)
    assert re.search(r'data-label="Established">Established</span>[^<]*1998', text)


def test_excluded_material_absent(site):
    blob = "".join(p.read_text() for p in site.rglob("*") if p.is_file())
    assert "87 incidents" not in blob
    assert "26 " + "farm murders" not in blob
    for host in ["iol.co.za/news/crime-and-courts/farm", "netwerk24", "maroelamedia"]:
        assert host not in blob


def test_unknown_label_or_source_fails_build(monkeypatch):
    with pytest.raises(bs.ContentError):
        bs.label_tag("Likely")
    with pytest.raises(bs.ContentError):
        bs.src_links(["not-a-source"])
    with pytest.raises(bs.ContentError):
        bs.src_links([])


# ---- failing fixtures for the site gate
def _inject(site, rel, text):
    p = site / rel
    p.write_text(p.read_text().replace("</main>", text + "</main>"))


@pytest.mark.parametrize("snippet, expect", [
    ("<p>contact someone@example.org</p>", "email pattern"),
    ("<p>call 082 555 1234</p>", "phone pattern"),
    ("<p>ID 8001015009087</p>", "identity-number pattern"),
    ("<p>see /work" + "space/crimewatch</p>", "local file-system path"),
    ('<p><a href="https://example.com/x">x</a></p>', "not on the reviewed source register"),
    ('<p><a href="/nope/">x</a></p>', "broken or non-internal link"),
    ('<span data-label="Likely">Likely</span>', "fact label not allowed"),
    ("<script>alert(1)</script>", "inline script"),
    ('<p onclick="x()">x</p>', "inline event handler"),
    ("<p>87 farm-attack incidents in the register</p>", "excluded incident aggregate"),
])
def test_gate_failing_fixtures(site_copy, snippet, expect):
    _inject(site_copy, "method/index.html", snippet)
    fails = sg.check_site(site_copy, private_names=[])
    assert any(expect in f for f in fails), fails


def test_gate_flags_internal_names_by_hash(site_copy):
    import hashlib
    _inject(site_copy, "index.html", "<p>Zebrafinch drafted this</p>")
    banned = {hashlib.sha256(b"zebrafinch").hexdigest()}
    fails = sg.scan_text("index.html", (site_copy / "index.html").read_text(), banned, [])
    assert any("internal or excluded name" in f for f in fails)


def test_gate_private_names_list(site_copy):
    _inject(site_copy, "index.html", "<p>Jane Testcase</p>")
    fails = sg.check_site(site_copy, private_names=["jane testcase"])
    assert any("private names list" in f for f in fails)


def test_gate_missing_noindex_and_draft(site_copy):
    p = site_copy / "media-gap" / "index.html"
    t = p.read_text().replace('<meta name="robots" content="noindex, nofollow">', "")
    t = t.replace("<strong>DRAFT.</strong>", "<strong>Live.</strong>")
    p.write_text(t)
    fails = sg.check_site(site_copy, private_names=[])
    assert any("noindex" in f for f in fails)
    assert any("DRAFT" in f for f in fails)


def test_gate_robots_must_disallow(site_copy):
    (site_copy / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    assert any("robots.txt" in f for f in sg.check_site(site_copy, private_names=[]))


def test_gate_map_schema_and_unavailable_layers(site_copy):
    p = site_copy / "assets" / "map-data.js"
    d = map_data(site_copy)
    d["stations"][0]["victim"] = "x"
    for l in d["layers"]:
        if l["key"] == "farm":
            l["available"] = True
    p.write_text("window.CW_DATA = " + json.dumps(d) + ";\n")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("row keys differ" in f for f in fails)
    assert any("farm layer marked available" in f for f in fails)


def test_banned_hash_file_has_no_plain_names():
    text = sg.BANNED_HASHES_FILE.read_text()
    body = [ln for ln in text.splitlines() if not ln.startswith("#")]
    assert body and all(re.fullmatch(r"[0-9a-f]{64}", ln) for ln in body)


def test_repo_public_text_has_no_internal_names_or_local_paths():
    banned = sg.load_banned_hashes()
    skip_dirs = {".git", ".venv", "build", "raw", "logs", "__pycache__", ".pytest_cache"}
    for path in ROOT.rglob("*"):
        if not path.is_file() or skip_dirs & set(path.relative_to(ROOT).parts):
            continue
        if path.suffix not in {".py", ".md", ".json", ".yml", ".yaml", ".txt", ".csv", ".css", ".js", ".ini", ".cfg", ".toml", ""}:
            continue
        if path.name == "banned_terms.sha256":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(ROOT).as_posix()
        assert not sg.PATH_RE.search(text) or path.name in {"site_gate.py"}, rel
        fails = sg.scan_text(rel, text, banned, [])
        assert not any("internal or excluded name" in f for f in fails), rel


def test_heat_map_note_mentions_eastern_and_western_cape(site):
    html = (site / "heat-map" / "index.html").read_text()
    assert "Eastern Cape 1,068" in html and "1,064" in html
    assert "Western Cape 1,109" in html


def test_privacy_contact_is_present(site):
    addr = "privacy@" + "grokforum.site"
    footer_hits = 0
    for rel in PAGES:
        html = (site / rel).read_text()
        assert f"mailto:{addr}" in html
        footer_hits += 1
    assert footer_hits == len(PAGES)
    assert addr in (site / "method" / "index.html").read_text()


def test_every_html_page_has_watch_directory_backlink(site):
    href = 'href="https://watch.grokforum.site/"'
    text = "Part of the Watch network — watch.grokforum.site"
    assert C.SOURCES["watch_directory"][1] == "https://watch.grokforum.site/"
    assert C.SOURCES["watch_directory"][2] == "Watch directory"
    pages = sorted(site.rglob("*.html"))
    assert pages, "expected built HTML pages"
    for path in pages:
        html = path.read_text(encoding="utf-8")
        assert href in html, path
        assert text in html, path
        assert 'href="https://watch.grokforum.site/?' not in html, path


def test_every_html_page_has_eoe_notice(site):
    addr = "privacy@" + "grokforum.site"
    pages = sorted(site.rglob("*.html"))
    assert pages, "expected built HTML pages"
    for path in pages:
        html = path.read_text(encoding="utf-8")
        assert '<abbr title="Errors and omissions excepted">E&amp;OE</abbr>.' in html, path
        assert "E&OE." not in html, path
        assert "Findings are subject to the source data." in html, path
        assert 'Our methodology is published on the <a href="/method/">Method and sources</a> page.' in html, path
        assert f'Report errors to <a href="mailto:{addr}">{addr}</a>; confirmed errors will be retracted.' in html, path


def test_reviewed_oxpeckers_and_wc_department_are_on_the_register(site):
    assert "oxpeckers" in C.SOURCES
    assert C.SOURCES["oxpeckers"][1] == "https://oxpeckers.org/"
    typ = C.SOURCES["oxpeckers"][2].lower()
    assert "alleged" in typ and "wildlife" in typ
    assert "wc_community_safety" in C.SOURCES
    assert C.SOURCES["wc_community_safety"][1] == "https://www.westerncape.gov.za/community-safety"
    typ = C.SOURCES["wc_community_safety"][2].lower()
    assert "saps" in typ
    method = (site / "method" / "index.html").read_text()
    assert "https://oxpeckers.org/" in method
    assert "https://www.westerncape.gov.za/community-safety" in method


@pytest.mark.parametrize("snippet", [
    lambda a: f"<p>{a.replace('@', '&#64;')}</p>",
    lambda a: f"<p>{a.replace('@', '&#x40;')}</p>",
    lambda a: f"<p>{a.replace('@', '&commat;')}</p>",
    lambda a: f"<p>{a.replace('@', '&amp;#64;')}</p>",
    lambda a: f"<p>{a.replace('@', '&amp;amp;#64;')}</p>",
    lambda a: f"<p>{a.replace('@', '&amp;amp;amp;#64;')}</p>",
    lambda a: "<p>" + a.split("@")[0] + "[at]" + a.split("@")[1].replace(".", "[dot]") + "</p>",
])
def test_gate_catches_encoded_emails(site_copy, snippet):
    addr = "someone" + "@" + "example.org"
    _inject(site_copy, "method/index.html", snippet(addr))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("email pattern" in f for f in fails), fails


def _amp_nested_at(depth: int) -> str:
    """An '@' hidden behind `depth` HTML-entity unescapes (depth 1 is &#64;)."""
    return "&" + "amp;" * (depth - 1) + "#64;"


def test_gate_handles_stable_8_deep_entity_nest(site_copy):
    addr_left, addr_right = "someone", "example.org"
    _inject(site_copy, "method/index.html", "<p>" + addr_left + _amp_nested_at(8) + addr_right + "</p>")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("email pattern" in f for f in fails), fails
    assert not any("still changing" in f for f in fails), fails


def test_gate_fails_closed_on_9_deep_entity_nest(site_copy):
    addr_left, addr_right = "someone", "example.org"
    _inject(site_copy, "method/index.html", "<p>" + addr_left + _amp_nested_at(9) + addr_right + "</p>")
    try:
        fails = sg.check_site(site_copy, private_names=[])
    except sg.GateError as exc:
        assert "still changing" in str(exc) and "8" in str(exc)
        return
    assert any("still changing" in f for f in fails), fails


@pytest.mark.parametrize("wrap", ["template", "textarea", "noscript"])
def test_gate_ignores_noindex_inside_hidden_markup(site_copy, wrap):
    p = site_copy / "media-gap" / "index.html"
    meta = '<meta name="robots" content="noindex, nofollow">'
    p.write_text(p.read_text().replace(meta, f"<{wrap}>{meta}</{wrap}>"))
    fails = sg.check_site(site_copy, private_names=[])
    assert any("noindex" in f and "not effective" in f for f in fails), fails


def test_gate_ignores_noindex_in_body_only(site_copy):
    p = site_copy / "media-gap" / "index.html"
    t = p.read_text().replace('<meta name="robots" content="noindex, nofollow">', "")
    t = t.replace("<body>", '<body><meta name="robots" content="noindex, nofollow">')
    p.write_text(t)
    fails = sg.check_site(site_copy, private_names=[])
    assert any("noindex" in f and "not effective" in f for f in fails), fails


def test_gate_flags_tampered_map_data_source_host(site_copy):
    p = site_copy / "assets" / "map-data.js"
    d = map_data(site_copy)
    d["source"] = "https://" + "evil.example" + "/workbook.xlsx"
    p.write_text("window.CW_DATA = " + json.dumps(d) + ";\n")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("source URL is not on the reviewed source register" in f for f in fails), fails


def test_default_build_stays_noindex(site):
    for rel in PAGES:
        assert 'content="noindex, nofollow"' in (site / rel).read_text()
    assert "Disallow: /" in (site / "robots.txt").read_text()
    assert "Allow: /" not in (site / "robots.txt").read_text()
    assert sg.check_site(site, private_names=[], indexable=False) == []


def test_indexable_refused_for_other_host(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CW_INDEXABLE", "1")
    monkeypatch.setenv("CW_SITE_HOST", "example.com")
    with pytest.raises(SystemExit) as exc:
        bs.build(tmp_path / "s")
    assert "indexing refused" in str(exc.value)
    assert bs.APPROVED_SITE_HOST in str(exc.value)


def test_indexable_refused_without_host(tmp_path, monkeypatch):
    monkeypatch.setenv("CW_INDEXABLE", "1")
    monkeypatch.delenv("CW_SITE_HOST", raising=False)
    with pytest.raises(SystemExit) as exc:
        bs.build(tmp_path / "s")
    assert "indexing refused" in str(exc.value)


def test_indexable_opt_in_on_approved_host(tmp_path):
    out = bs.build(tmp_path / "live", indexable=True, host=bs.APPROVED_SITE_HOST)
    html = (out / "index.html").read_text()
    assert 'content="index, follow"' in html
    assert 'content="noindex' not in html
    assert "<strong>DRAFT.</strong>" in html
    robots = (out / "robots.txt").read_text()
    assert "Allow: /" in robots
    assert "Disallow: /" not in robots
    default_fails = sg.check_site(out, private_names=[], indexable=False)
    assert any("noindex" in f or "robots.txt" in f for f in default_fails)
    assert sg.check_site(out, private_names=[], indexable=True, host=bs.APPROVED_SITE_HOST) == []


def test_ci_workflow_does_not_enable_indexing():
    wf = (ROOT / ".github" / "workflows" / "nightly.yml").read_text()
    assert "CW_INDEXABLE" not in wf
    assert "CW_SITE_HOST" not in wf


def test_missing_private_names_file_exits_cleanly(site, monkeypatch, capsys):
    missing = str(Path("does-not-exist") / "private-names.txt")
    monkeypatch.setenv("CW_PRIVATE_NAMES_FILE", missing)
    rc = sg.main(["site_gate.py", str(site)])
    err = capsys.readouterr()
    text = err.err + err.out
    assert rc == 1
    assert "FAIL" in text
    assert "not found" in text
    assert "Traceback" not in text


@pytest.mark.parametrize("left, right", [
    ("\u200b", ""),
    ("", "\u200c"),
    ("\u200d", "\u2060"),
    ("\ufeff", ""),
    ("\u00ad", "\u200b"),
])
def test_gate_catches_zero_width_around_at(site_copy, left, right):
    local, domain = "someone", "example.org"
    _inject(site_copy, "method/index.html", "<p>" + local + left + "@" + right + domain + "</p>")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("email pattern" in f for f in fails), fails


def test_gate_catches_format_and_joiner_chars_around_at(site_copy):
    local, domain = "someone", "example.org"
    hidden = (
        local
        + "\u180e"
        + "\u2061"
        + "\u2062"
        + "\u2063"
        + "\u2064"
        + "@"
        + "\u200e"
        + "\u2066"
        + "\u034f"
        + domain
    )
    _inject(site_copy, "method/index.html", "<p>" + hidden + "</p>")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("email pattern" in f for f in fails), fails


# ---- RFC-008: banner dates derived from official data and the build ----
_PIPELINE_SRC = (
    ROOT / "pipeline" / "site_content.py",
    ROOT / "pipeline" / "build_site.py",
    ROOT / "pipeline" / "site_gate.py",
)


def _official_period_display():
    import csv
    values = set()
    for name in ("stations_q2_2026_27_layers.csv", "districts_q2_2026_27_layers.csv"):
        with (ROOT / "data" / name).open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                value = (row.get("period") or "").strip()
                if value:
                    values.add(value)
    assert values == {"Jul-Sep 2026"}
    return "Jul–Sep 2026"


def test_no_stale_edition_constant():
    literal_edition = re.compile(
        r"""EDITION\s*=\s*['\"]|Edition of |figures_as_of\s*=\s*['\"]\d"""
    )
    for path in _PIPELINE_SRC:
        text = path.read_text()
        assert "EDITION" not in text, path.name
        assert "Edition of" not in text, path.name
        assert not literal_edition.search(text), path.name


def test_banner_figures_as_of_matches_data(site):
    period = _official_period_display()
    expected = f"Figures as of {period}."
    for rel in PAGES + ["404.html"]:
        html = (site / rel).read_text()
        assert expected in html, rel
        assert "Edition of" not in html
        assert "<strong>DRAFT.</strong>" in html
    manifest = json.loads((site / "manifest.json").read_text())
    assert manifest["figures_as_of"] == period
    assert "edition" not in manifest
    d = map_data(site)
    assert d["figures_as_of"] == period
    assert "edition" not in d


def test_banner_last_updated_follows_cw_build_date(tmp_path, monkeypatch):
    monkeypatch.setenv("CW_BUILD_DATE", "2026-01-15")
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    out = bs.build(tmp_path / "dated")
    expected = "Last updated 15 January 2026 (SAST)."
    html = (out / "index.html").read_text()
    assert expected in html
    assert f"Figures as of {_official_period_display()}." in html
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["last_updated"] == "15 January 2026 (SAST)"
    d = map_data(out)
    assert d["last_updated"] == "15 January 2026 (SAST)"
    assert sg.check_site(out, private_names=[]) == []


def test_banner_last_updated_follows_source_date_epoch(tmp_path, monkeypatch):
    # 28 November 2026, 00:30 SAST is still 27 November in UTC.
    monkeypatch.delenv("CW_BUILD_DATE", raising=False)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1795818600")
    out = bs.build(tmp_path / "epoch")
    expected = "Last updated 28 November 2026 (SAST)."
    assert expected in (out / "index.html").read_text()
    assert expected in (out / "daily-sweeps" / "index.html").read_text()
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["last_updated"] == "28 November 2026 (SAST)"


def test_cw_build_date_wins_over_source_date_epoch(tmp_path, monkeypatch):
    monkeypatch.setenv("CW_BUILD_DATE", "2026-02-01")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1795818600")
    out = bs.build(tmp_path / "both")
    html = (out / "index.html").read_text()
    assert "Last updated 1 February 2026 (SAST)." in html
    assert "28 November 2026" not in html.split('<div class="draft"', 1)[1].split("</div>", 1)[0]


def test_invalid_build_date_overrides_fail_closed(monkeypatch):
    monkeypatch.setenv("CW_BUILD_DATE", "28 November 2026")
    with pytest.raises(bs.ContentError, match="CW_BUILD_DATE"):
        bs.last_updated_text()
    monkeypatch.delenv("CW_BUILD_DATE")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "not-a-timestamp")
    with pytest.raises(bs.ContentError, match="SOURCE_DATE_EPOCH"):
        bs.last_updated_text()


def test_mixed_or_missing_period_fails_closed(tmp_path, monkeypatch):
    import shutil
    src = ROOT / "data" / "stations_q2_2026_27_layers.csv"
    fake_data = tmp_path / "data"
    fake_data.mkdir()
    shutil.copy(src, fake_data / src.name)
    shutil.copy(ROOT / "data" / "districts_q2_2026_27_layers.csv", fake_data / "districts_q2_2026_27_layers.csv")
    monkeypatch.setattr(bs, "FIGURES_PERIOD_FILES", (
        fake_data / "stations_q2_2026_27_layers.csv",
        fake_data / "districts_q2_2026_27_layers.csv",
    ))
    stations = fake_data / "stations_q2_2026_27_layers.csv"
    text = stations.read_text().replace("Jul-Sep 2026", "Apr-Jun 2026", 1)
    stations.write_text(text)
    with pytest.raises(bs.ContentError, match="expected one official period"):
        bs.figures_as_of_text()


def test_layer_files_disagreeing_on_period_fails_closed(tmp_path, monkeypatch):
    import shutil
    fake_data = tmp_path / "data"
    fake_data.mkdir()
    stations = fake_data / "stations_q2_2026_27_layers.csv"
    districts = fake_data / "districts_q2_2026_27_layers.csv"
    shutil.copy(ROOT / "data" / "stations_q2_2026_27_layers.csv", stations)
    shutil.copy(ROOT / "data" / "districts_q2_2026_27_layers.csv", districts)
    monkeypatch.setattr(bs, "FIGURES_PERIOD_FILES", (stations, districts))
    # Each file stays internally consistent; the two files disagree.
    stations.write_text(stations.read_text().replace("Jul-Sep 2026", "Apr-Jun 2026"))
    with pytest.raises(bs.ContentError, match="disagree on period"):
        bs.figures_as_of_text()


def test_every_page_has_goatcounter_pixel_and_no_badge(site):
    for rel in PAGES + ["404.html"]:
        canon = "/" if rel == "index.html" else ("/404/" if rel == "404.html" else "/" + rel[:-len("index.html")])
        html = (site / rel).read_text(encoding="utf-8")
        assert html.count(bs.gc_pixel_img(canon)) == 1, rel
        assert "goatcounter.com/counter" not in html, rel
        assert "count.js" not in html and "gc.zgo.at" not in html, rel
        assert f'content="{bs.CSP}"' in html, rel


def test_privacy_page_discloses_site_wide_goatcounter_pixel(site):
    html = (site / "privacy" / "index.html").read_text(encoding="utf-8")
    assert "This site uses the GoatCounter visitor counter on every page." in html
    assert "privacy@grokforum.site" in html
    assert "Disallow: /" in (site / "robots.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("change", ["badge", "missing", "wrong"])
def test_gate_requires_exact_goatcounter_csp_and_every_page_pixel(site, site_copy, change):
    home = site_copy / "index.html"
    html = home.read_text(encoding="utf-8")
    home.write_text(html.replace(bs.CSP, "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"), encoding="utf-8")
    fails = sg.check_site(site_copy, private_names=[])
    assert any("inexact Content-Security-Policy" in f for f in fails), fails
    home.write_text(html, encoding="utf-8")
    other = site_copy / "method" / "index.html"
    text = other.read_text(encoding="utf-8")
    pixel = bs.gc_pixel_img("/method/")
    if change == "badge":
        text = text.replace("</footer>", '<img src="https://grokforum.goatcounter.com/counter//crimewatch/.svg" alt=""></footer>')
    elif change == "missing":
        text = text.replace(pixel, "")
    else:
        text = text.replace(pixel, bs.gc_pixel_img("/"))
    other.write_text(text, encoding="utf-8")
    fails = sg.check_site(site_copy, private_names=[])
    expected = "must not have a GoatCounter SVG badge" if change == "badge" else "missing the GoatCounter count pixel"
    assert any("method/index.html" in f and expected in f for f in fails), fails

def test_footer_has_licence_line(site):
    for rel in ("index.html", "method/index.html"):
        text = (site / rel).read_text(encoding="utf-8")
        assert "<p>Software: AGPL-3.0. Data and text: CC BY-SA 4.0.</p>" in text
