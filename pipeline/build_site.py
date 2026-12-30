"""Build the static CrimeWatch SA site from official-derived data and reviewed content.

Usage: python pipeline/build_site.py [outdir]     (default: build/site)

Output has no secrets, no third-party scripts, and no cookies. It uses one self-hosted health-line script. The home page
loads only the cookieless GoatCounter pixel and official SVG badge. The DRAFT
banner and the file manifest carry a figures date taken from the official
layer CSVs and a last-updated date in Africa/Johannesburg (SAST). For a
reproducible build,
set CW_BUILD_DATE (YYYY-MM-DD) or SOURCE_DATE_EPOCH (UTC Unix timestamp);
CW_BUILD_DATE wins if both are set. By default every page carries a robots
noindex meta, a visible DRAFT banner, and robots.txt Disallow: /. Indexing is a deploy-time opt-in only:
CW_INDEXABLE=1 and CW_SITE_HOST=crimewatch.grokforum.site must both be set;
any other host is refused. The opt-in is never set in CI. Nothing here deploys
or publishes. Non-daily pages carry page-level freshness stamps from
data/high_profile.json, data/media_gap.json, the method record in
site_content.py and the quarterly SAPS check in data/manifest.json (RFC-012;
see fresh_pages.py). Privacy rule for the wording and link text built here (owner
rules of 30 November, 2 December and 10 December 2026, and the privacy rules
of 15 December 2026 to keep the 10 December public-figure exemption; RFC-021):
everyone who is accused, arrested or granted bail is shown only by initials or a
description, unless they are a public figure such as a politician or an
official; copied source headlines that name an accused politician or official
stay as published, while junior police officers are not public figures and stay
initials or description only. Public figures such as politicians and officials,
and official police and media accounts, can be named in their public role.
Convicted people may be named unless that could identify a child victim; child
victims, including children who died, are never named; places stay at town or
police-station level. Source links are always kept; where an item is about a
private person, an accused person, a child or a child who died, the link text
is the outlet and a date only (sweeps.source_link_text). The rules are applied
through editorial review and independent privacy review, with automated checks
for children's details, addresses, family members and places. The daily register flag (CW_DAILY_REGISTER) defaults to off. A flag-on build, or a public /daily/ build, is refused unless answers (a) and (b) and a public-page GO are all recorded in pipeline/daily_preconditions.json.
"""
import csv
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import daily_release as dr
import fresh_pages as F
import health_line as H
import site_content as C
import station_keys as SK
import sweeps
import trends_data as TD
import shared_groundwork as G
import saps_mdb_crosswalk as X

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ASSETS_SRC = ROOT / "site_assets"
DEFAULT_OUT = ROOT / "build" / "site"

LAYERS = [
    # key, menu label, available at station level
    ("gbv_sexual_offences", "GBV: sexual offences", True),
    ("gbv_rape", "GBV: rape", True),
    ("kidnapping", "Kidnapping", True),
    ("murder", "Murder", True),
    ("attempted_murder", "Attempted murder", True),
    ("all_17_serious", "ALL: 17 community-reported serious crimes", True),
    ("gangs", "Gang violence", False),
    ("political", "Political killings", False),
    ("farm", "Farm attacks", False),
]
LAYER_TO_CATEGORY = {
    "gbv_sexual_offences": "Sexual offences",
    "gbv_rape": "Rape",
    "kidnapping": "Kidnapping",
    "murder": "Murder",
    "attempted_murder": "Attempted murder",
    "all_17_serious": "17 Community reported serious Crime",
}
NO_STATION_DATA = "No station-level SAPS data"

PAGES = [
    ("/", "Home"),
    ("/heat-map/", "Heat map"),
    ("/trends/", "Trends"),
    ("/stations/", "Stations"),
    ("/high-profile/", "High-profile crimes"),
    ("/media-gap/", "Media vs official"),
    ("/daily-sweeps/", "Daily sweeps"),
    ("/method/", "Method and sources"),
    ("/privacy/", "Privacy"),
]

CSP = ("default-src 'none'; style-src 'self'; script-src 'self'; "
       "img-src 'self' https://grokforum.goatcounter.com; "
       "base-uri 'none'; form-action 'none'")
GC_PREFIX = "/crimewatch"
SHARED_PRIVACY_PATH = ROOT / "shared" / "watch-privacy-shared-section.html"
SHARED_PRIVACY_SHA256 = "53ed3da8555d18ea0f6153fb1f8546fcf74399561517f2995045c2c502a0896b"


def gc_pixel_src(path: str) -> str:
    p = "/404/" if path in {"/404.html", "/404"} else path
    if not p.startswith("/"):
        p = "/" + p
    return f"https://grokforum.goatcounter.com/count?p={GC_PREFIX}{p}"


def gc_pixel_img(path: str) -> str:
    return f'<img src="{gc_pixel_src(path)}" alt="" width="1" height="1">'
JEKYLL_CONFIG = (
    "# CrimeWatch SA public draft site. Keep the repo README off the site.\n"
    "exclude:\n"
    "  - README.md\n"
    "  - changes/\n"
    "  - STATUS.md\n"
    "  - tests/\n"
    "  - LICENSE\n"
    "  - LICENSE-DATA\n"
    "  - COMMERCIAL.md\n"
)

APPROVED_SITE_HOST = "crimewatch.grokforum.site"
PRIVACY_EMAIL = "privacy@grokforum.site"


class ContentError(Exception):
    pass


def resolve_indexable(indexable=None, host=None) -> bool:
    """Return True only for the explicit approved opt-in. Fail closed otherwise."""
    if indexable is None:
        raw = os.environ.get("CW_INDEXABLE", "")
        if raw in ("", "0", "false", "no"):
            return False
        if raw != "1":
            raise SystemExit(
                f"FAIL CW_INDEXABLE={raw!r} is not accepted (set to 1 to opt in, or leave unset)"
            )
        indexable = True
    if not indexable:
        return False
    resolved = os.environ.get("CW_SITE_HOST", "") if host is None else host
    if resolved != APPROVED_SITE_HOST:
        raise SystemExit(
            f"FAIL indexing refused: CW_SITE_HOST must be {APPROVED_SITE_HOST} (got {resolved!r})"
        )
    return True



SAST = ZoneInfo("Africa/Johannesburg")
FIGURES_PERIOD_FILES = (
    DATA / "stations_q2_2026_27_layers.csv",
    DATA / "districts_q2_2026_27_layers.csv",
)


# ---------------------------------------------------------------- helpers
def e(text) -> str:
    return html.escape(str(text), quote=True)


def _unique_period(path: Path) -> str:
    if not path.is_file():
        raise ContentError(f"official data file not found: {path.name}")
    values = set()
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "period" not in reader.fieldnames:
            raise ContentError(f"{path.name}: missing period column")
        for row in reader:
            value = (row.get("period") or "").strip()
            if value:
                values.add(value)
    if len(values) != 1:
        found = sorted(values) or "none"
        raise ContentError(f"{path.name}: expected one official period, found {found}")
    return values.pop()


def figures_as_of_text() -> str:
    """Return the official figures period from the derived layer CSVs."""
    periods = [_unique_period(path) for path in FIGURES_PERIOD_FILES]
    if len(set(periods)) != 1:
        raise ContentError("official layer files disagree on period: " + ", ".join(periods))
    raw = periods[0]
    # Display month ranges with an en dash, matching the rest of the site.
    return re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "–", raw)


def _format_sast_date(when: datetime) -> str:
    return f"{when.day} {when.strftime('%B %Y')} (SAST)"


def last_updated_text() -> str:
    """Return the build date in SAST.

    CW_BUILD_DATE (YYYY-MM-DD, a calendar date in SAST) wins if set.
    Otherwise SOURCE_DATE_EPOCH (UTC Unix timestamp) is converted to SAST.
    Otherwise the current time in SAST is used.
    """
    raw_date = os.environ.get("CW_BUILD_DATE", "").strip()
    raw_epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if raw_date:
        try:
            parsed = datetime.strptime(raw_date, "%Y-%m-%d")
        except ValueError:
            raise ContentError(f"CW_BUILD_DATE={raw_date!r} is not a YYYY-MM-DD date") from None
        return _format_sast_date(parsed)
    if raw_epoch:
        try:
            ts = int(raw_epoch)
        except ValueError:
            raise ContentError(f"SOURCE_DATE_EPOCH={raw_epoch!r} is not a Unix timestamp") from None
        if ts < 0:
            raise ContentError(f"SOURCE_DATE_EPOCH={raw_epoch!r} is not a Unix timestamp")
        when = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(SAST)
        return _format_sast_date(when)
    return _format_sast_date(datetime.now(SAST))


def banner_dates() -> tuple[str, str]:
    return figures_as_of_text(), last_updated_text()


def src_links(ids) -> str:
    if not ids:
        raise ContentError("figure without a source")
    parts = []
    for sid in ids:
        if sid not in C.SOURCES:
            raise ContentError(f"unknown source id {sid!r}")
        title, url, _kind = C.SOURCES[sid]
        parts.append(f'<a href="{e(url)}" rel="noopener noreferrer">{e(title)}</a>')
    return '<span class="src">Source: ' + "; ".join(parts) + "</span>"


def entry_src_links(sources) -> str:
    """Source links for a data-file entry: register ids or reviewed title/url pairs."""
    if not sources:
        raise ContentError("figure without a source")
    parts = []
    for src in sources:
        if "id" in src and src["id"] not in C.SOURCES:
            raise ContentError(f"unknown source id {src['id']!r}")
        title, url = F.resolve_source(src)
        if not url.startswith("https://"):
            raise ContentError(f"source URL must be https: {url!r}")
        parts.append(f'<a href="{e(url)}" rel="noopener noreferrer">{e(title)}</a>')
    return '<span class="src">Source: ' + "; ".join(parts) + "</span>"


def freshness_tag(text: str) -> str:
    """Page-level freshness stamp (RFC-012); separate from the site-wide banner."""
    return f'<p class="freshness">{e(text)}</p>'


def label_tag(label: str) -> str:
    if label not in C.LABELS:
        raise ContentError(f"fact label {label!r} is not one of {C.LABELS}")
    slug = label.lower().replace(" ", "-")
    return f'<span class="label label-{slug}" data-label="{e(label)}">{e(label)}</span>'


def page(path: str, title: str, body: str, scripts=(), indexable: bool = False) -> str:
    nav = "".join(
        f'<li><a href="{href}"{" aria-current=\"page\"" if href == path else ""}>{e(name)}</a></li>'
        for href, name in PAGES
    )
    script_tags = H.script_tag() + "".join(f'<script src="{s}" defer></script>' for s in scripts)
    robots = "index, follow" if indexable else "noindex, nofollow"
    figures_as_of, last_updated = banner_dates()
    health = H.markup(H.latest_sweep_refresh(sweeps.load()))
    return f"""<!doctype html>
<html lang="en-ZA">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="{robots}">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="no-referrer">
<link rel="stylesheet" href="/assets/site.css">
<title>DRAFT · {e(title)} · CrimeWatch SA</title>
{script_tags}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<div class="draft" role="note"><p><strong>DRAFT.</strong> Not yet published. Figures as of {e(figures_as_of)}. Last updated {e(last_updated)}. Official and civil-society figures are shown side by side and are never added together. Names and general locations already published by a cited outlet may appear with the source link and a fact label; children, home addresses and family members stay redacted, and organised-crime figures are not named.</p></div>
{health}
<header><p class="brand"><a href="/">CrimeWatch SA</a></p>
<nav aria-label="Site"><ul>{nav}</ul></nav></header>
<main id="main">
{body}
</main>
<footer><p>Fact labels: Proven, Established, Alleged, Disputed, Not established (<a href="{e(C.SOURCES['methodology'][1])}" rel="noopener noreferrer">MediaWatch SA methodology</a>). Code, data and public issues: <a href="{e(C.SOURCES['repo'][1])}" rel="noopener noreferrer">GrokForum/crimewatch-sa</a>. Map boundaries made with Natural Earth.</p>
<p><a href="/privacy/">Privacy</a> · Privacy contact: <a href="mailto:{PRIVACY_EMAIL}">{PRIVACY_EMAIL}</a>.</p>
<p class="disclaimer">{e(sweeps.DISCLAIMER)}</p>
<p><a href="{e(C.SOURCES['watch_directory'][1])}" rel="noopener noreferrer">Part of the Watch network — watch.grokforum.site</a></p>
<p>Software: AGPL-3.0. Data and text: CC BY-SA 4.0.</p>
<p><abbr title="Errors and omissions excepted">{e("E&OE")}</abbr>. Findings are subject to the source data. Our methodology is published on the <a href="/method/">Method</a> page. Report errors to <a href="mailto:{PRIVACY_EMAIL}">{PRIVACY_EMAIL}</a>; confirmed errors will be retracted.</p>{gc_pixel_img(path)}</footer>
</body>
</html>
"""


def fmt(n) -> str:
    return f"{int(n):,}"


# ---------------------------------------------------------------- data
def load_frames():
    long_df = pd.read_csv(DATA / "saps_q2_2026_27_long.csv")
    stations = pd.read_csv(DATA / "stations_q2_2026_27_layers.csv")
    districts = pd.read_csv(DATA / "districts_q2_2026_27_layers.csv")
    pop = pd.read_csv(DATA / "province_population_saps_2021series.csv")
    geo = json.loads((DATA / "geo" / "za_provinces.geojson").read_text())
    return long_df, stations, districts, pop, geo


def province_values(long_df, pop):
    prov = long_df[long_df["level"] == "Province"]
    out = {}
    for _, r in pop.iterrows():
        name = r["province"]
        vals = {}
        for key, cat in LAYER_TO_CATEGORY.items():
            row = prov[(prov["area"] == name) & (prov["category"] == cat)]
            if len(row) != 1:
                raise ContentError(f"missing province row {name} {cat}")
            q26, q25 = int(row["q2_2026"].iloc[0]), int(row["q2_2025"].iloc[0])
            vals[key] = [q26, q25, round(q26 / int(r["population"]) * 100_000, 1)]
        out[name] = {"population": int(r["population"]), "values": vals}
    return out


def map_payload(long_df, stations, districts, pop):
    known = json.loads((ROOT / "pipeline" / "expected_pdf_q2_2026_27.json").read_text())["known_district_disputed"]
    provinces = province_values(long_df, pop)
    avail = [k for k, _, ok in LAYERS if ok]
    dist_rows = []
    for _, r in districts.iterrows():
        dist_rows.append({"d": r["district"], "p": r["province"],
                          "v": {k: [int(r[k]), int(r[f"{k}_q2_2025"])] for k in avail}})
    st_rows = []
    for _, r in stations.iterrows():
        st_rows.append({"s": r["station"], "d": r["district"], "p": r["province"],
                        "v": {k: [int(r[k]), int(r[f"{k}_q2_2025"])] for k in avail}})
    disputes = {k: [v["district_row"], v["station_rows_sum"]] for k, v in known.items()}
    figures_as_of, last_updated = banner_dates()
    return {
        "figures_as_of": figures_as_of,
        "last_updated": last_updated,
        "period": "Jul–Sep 2026 (vs Jul–Sep 2025)",
        "source": C.SOURCES["saps_q2_xlsx"][1],
        "layers": [{"key": k, "label": lab, "available": ok} for k, lab, ok in LAYERS],
        "noData": NO_STATION_DATA,
        "provinces": provinces,
        "districts": dist_rows,
        "stations": st_rows,
        "districtDisputes": disputes,
    }


def project_paths(geo):
    """Equirectangular projection scaled by cos(mean latitude); returns (paths, viewBox)."""
    pts = [pt for f in geo["features"] for poly in f["geometry"]["coordinates"] for ring in poly for pt in ring]
    lon0, lon1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    scale = 900 / ((lon1 - lon0) * kx)

    def xy(p):
        return (round((p[0] - lon0) * kx * scale, 1), round((lat1 - p[1]) * scale, 1))

    paths = {}
    for f in geo["features"]:
        d = []
        for poly in f["geometry"]["coordinates"]:
            for ring in poly:
                coords = [xy(p) for p in ring]
                d.append("M" + "L".join(f"{x},{y}" for x, y in coords) + "Z")
        paths[f["properties"]["province"]] = "".join(d)
    height = round((lat1 - lat0) * scale, 1)
    return paths, f"0 0 900 {height}"


# ---------------------------------------------------------------- pages
def home_page(quarterly, indexable=False):
    cards = []
    for value, lab, detail, flabel, srcs in C.HEADLINES:
        cards.append(f'<div class="metric"><p class="value">{e(value)}</p><p class="mlabel">{e(lab)}</p>'
                     f'<p>{e(detail)} {label_tag(flabel)}</p>{src_links(srcs)}</div>')
    body = f"""<h1>CrimeWatch SA</h1>
<p class="lede">South African crime figures, official and civil-society counts side by side, with victims first. Every figure links to its source and carries a fact label.</p>
<h2>Latest official quarter (Jul–Sep 2026)</h2>
{freshness_tag(F.stamp_quarterly(quarterly))}
<p>Counts below are what SAPS recorded or counted. They are not a census of every crime that occurred.</p>
<div class="metrics">{''.join(cards)}</div>
<h2>On this site</h2>
<ul>
<li><a href="/heat-map/">Heat map</a>: zoom from South Africa to a province, its police districts and stations, by crime type.</li>
<li><a href="/trends/">Trends</a>: all 44 official SAPS crime categories across national, provincial and district levels, with period-over-period change and derived rates per 100,000.</li>
<li><a href="/stations/">Stations</a>: searchable directory and profile for every police station (1,174) and police district (55), with official counts, ranks and canonical station keys.</li>
<li><a href="/high-profile/">High-profile crimes</a>: murder, rape, GBV, kidnapping, gang violence, farm and rural violence, political killings and wildlife crime.</li>
<li><a href="/media-gap/">Media vs official</a>: what the official tables emphasise against what the news emphasised, and misreported statistics.</li>
<li><a href="/daily-sweeps/">Daily sweeps</a>: pick a day, or search official, police and media handles, in the daily editions.</li>
<li><a href="/method/">Method and sources</a>: rules, fact labels, privacy, how the work is checked, and the source register.</li>
</ul>"""
    return page("/", "Official SAPS Q2 2026/27 figures", body, indexable=indexable)


def heat_map_page(payload, paths, viewbox, quarterly, indexable=False):
    options = "".join(
        f'<option value="{e(k)}"{" selected" if k == "murder" else ""}>{e(lab)}{"" if ok else " (no station-level SAPS data)"}</option>'
        for k, lab, ok in LAYERS)
    shapes = "".join(
        f'<path class="prov" data-province="{e(name)}" d="{d}" tabindex="0" role="button" aria-label="{e(name)}"></path>'
        for name, d in sorted(paths.items()))
    rows = []
    for name, info in sorted(payload["provinces"].items()):
        m = info["values"]["murder"]
        rows.append(f"<tr><td>{e(name)}</td><td>{fmt(m[0])}</td><td>{fmt(m[1])}</td><td>{m[2]}</td></tr>")
    no_data = ", ".join(lab for _, lab, ok in LAYERS if not ok)
    body = f"""<h1>Heat map: recorded crime by province, police district and station</h1>
{freshness_tag(F.stamp_quarterly(quarterly))}
<p>Official SAPS counts for Jul–Sep 2026 against Jul–Sep 2025, from the RAW Data sheet of the official Q2 2026/27 workbook. Choose a crime type, then click a province to zoom in to its police districts and stations. Province shading is a rate per 100,000 people, calculated from SAPS counts and the SAPS population series printed in the same pack (arithmetic; the murder and rape rates match the official ratios). {label_tag('Proven')} {src_links(['saps_q2_xlsx', 'saps_q2'])}</p>
<p>Levels: province, police district and police station only. No street, farm or victim location is mapped. {e(no_data)}: no station-level SAPS data in this release, so those layers are shown empty, not as zeros. Province figures for those crimes are on the <a href="/high-profile/">high-profile page</a>.</p>
<div class="map-tools" hidden>
<label for="layer">Crime type</label> <select id="layer">{options}</select>
<button type="button" id="zoom-in" aria-label="Zoom in">+</button>
<button type="button" id="zoom-out" aria-label="Zoom out">−</button>
<button type="button" id="zoom-reset">All of South Africa</button>
</div>
<div class="map-wrap">
<svg id="map" class="map" viewBox="{viewbox}" data-viewbox="{viewbox}" role="img" aria-label="Map of South Africa's nine provinces shaded by recorded crime rate">{shapes}</svg>
<div id="legend" class="legend" aria-live="polite"></div>
</div>
<p id="nodata" class="nodata" hidden></p>
<section id="detail" aria-live="polite"></section>
<noscript><p>The interactive map needs JavaScript. The table below gives the official provincial murder counts.</p></noscript>
<h2>Murder by province (static table)</h2>
<table><thead><tr><th>Province</th><th>Jul–Sep 2026</th><th>Jul–Sep 2025</th><th>Per 100,000 (arithmetic)</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p class="note">District figures are the workbook's own police-district rows. In Amathole and City of Cape Town the district row and the sum of its station rows differ (labelled Disputed in the district table); national totals still match. Province totals use the workbook's province rows, so the official provincial murder figures are Eastern Cape 1,068 (station rows sum to 1,064) and Western Cape 1,109 (station rows sum to 1,113; an age-and-sex table gives 1,110). See the high-profile page for the Western Cape's three official totals. {label_tag('Disputed')}</p>
<p class="note">Boundaries: {src_links(['natural_earth'])}. No official police-district boundary map was verified, so districts and stations are listed, not drawn.</p>"""
    return page("/heat-map/", "Heat map", body, scripts=("/assets/map-data.js", "/assets/map.js"), indexable=indexable)



def trends_page(tpayload, quarterly, indexable=False):
    p0 = tpayload["periods"][0]["label"]
    p1 = tpayload["periods"][1]["label"]
    static_rows = []
    for cat, vals in zip(tpayload["categories"], tpayload["national"]):
        q25, q26, diff, pct, rate = vals
        diff_txt = f"+{fmt(diff)}" if diff > 0 else fmt(diff)
        pct_txt = "new" if (pct is None and q26) else ("0.0%" if pct is None else (f"+{pct:.1f}%" if pct > 0 else f"{pct:.1f}%"))
        static_rows.append(
            f"<tr><td>{e(cat)}</td><td class=\"n\">{fmt(q25)}</td><td class=\"n\">{fmt(q26)}</td>"
            f"<td class=\"n\">{e(diff_txt)}</td><td class=\"n\">{e(pct_txt)}</td><td class=\"n\">{rate:.1f}</td></tr>"
        )
    body = f"""<h1>Category and quarterly trends</h1>
{freshness_tag(F.stamp_quarterly(quarterly))}
<p>Official SAPS recorded crime counts across all {len(tpayload["categories"])} categories at national, provincial and police-district levels ({e(p0)} vs {e(p1)}). {label_tag('Proven')} {src_links(['saps_q2_xlsx', 'saps_q2'])}</p>
<p class="note">{e(tpayload["period_note"])} Rates per 100,000 are arithmetic from official SAPS counts and the official SAPS 2021-series provincial population figures (national denominator: {fmt(tpayload["national_population"])}); district population denominators are not published in this release.</p>
<div id="trends-app">
<div class="trend-tools" hidden>
<div class="field"><label for="trend-view">Geography level</label>
<select id="trend-view">
<option value="national">National (all categories)</option>
<option value="province">By province (one category)</option>
<option value="district">By police district (one category)</option>
</select></div>
<div class="field" id="trend-scope-wrap"><label for="trend-scope">Category scope</label>
<select id="trend-scope">
<option value="all">All 44 official categories</option>
<option value="summary">Headline &amp; summary groups</option>
</select></div>
<div class="field" id="trend-cat-wrap" hidden><label for="trend-cat">Crime category</label>
<select id="trend-cat"></select></div>
<div class="field" id="trend-prov-wrap" hidden><label for="trend-prov">Province</label>
<select id="trend-prov"><option value="">All provinces</option></select></div>
<div class="field"><label for="trend-sort">Sort by</label>
<select id="trend-sort">
<option value="q26_desc">{e(p1)} (highest)</option>
<option value="q25_desc">{e(p0)} (highest)</option>
<option value="diff_desc">Count change (largest rise)</option>
<option value="diff_asc">Count change (largest fall)</option>
<option value="pct_desc">% change (highest)</option>
<option value="rate_desc">Per 100,000 (derived, highest)</option>
<option value="name">Name (A–Z)</option>
</select></div>
<div class="field"><label for="trend-filter">Filter</label>
<input type="search" id="trend-filter" placeholder="e.g. Murder or Gauteng"></div>
</div>
<p id="trend-status" class="note" aria-live="polite"></p>
<div id="trends-output"></div>
</div>
<section id="trends-static">
<h2>South Africa: all {len(tpayload["categories"])} official categories ({e(p0)} vs {e(p1)})</h2>
<table><thead><tr><th>Crime category</th><th class="n">{e(p0)}</th><th class="n">{e(p1)}</th><th class="n">Count change</th><th class="n">% change</th><th class="n">Per 100,000 (derived)</th></tr></thead><tbody>{''.join(static_rows)}</tbody></table>
</section>"""
    return page("/trends/", "Category and quarterly trends", body, scripts=("/assets/trends-data.js", "/assets/trends.js"), indexable=indexable)


def stations_page(spayload, sk_doc, quarterly, indexable=False):
    top_stations = sorted(
        spayload["stations"],
        key=lambda s: (-s["v"]["murder"][0], s["s"]),
    )[:20]
    top_rows = []
    for s in top_stations:
        m26, m25 = s["v"]["murder"]
        r26 = s["v"]["gbv_rape"][0]
        k26 = s["v"]["kidnapping"][0]
        a26 = s["v"]["all_17_serious"][0]
        top_rows.append(
            f'<tr><td><a href="/stations/?station={e(s["k"])}">{e(s["s"])}</a></td>'
            f'<td><a href="/stations/?district={e(s["dk"])}">{e(s["d"])}</a></td>'
            f'<td>{e(s["p"])}</td><td class="n">{fmt(m26)}</td><td class="n">{fmt(m25)}</td>'
            f'<td class="n">{fmt(r26)}</td><td class="n">{fmt(k26)}</td><td class="n">{fmt(a26)}</td></tr>'
        )
    prov_counts = {}
    for s in spayload["stations"]:
        prov_counts[s["p"]] = prov_counts.get(s["p"], 0) + 1
    dist_counts = {}
    for d in spayload["districts"]:
        dist_counts[d["p"]] = dist_counts.get(d["p"], 0) + 1
    prov_rows = "".join(
        f'<tr><td>{e(p)}</td><td><code>{e(SK.PROVINCE_CODES[p])}</code></td>'
        f'<td class="n">{fmt(dist_counts.get(p, 0))}</td><td class="n">{fmt(prov_counts.get(p, 0))}</td></tr>'
        for p in sorted(SK.PROVINCE_CODES)
    )
    body = f"""<h1>Police stations and districts</h1>
{freshness_tag(F.stamp_quarterly(quarterly))}
<p>Official SAPS counts and rankings for all {fmt(sk_doc["station_count"])} police stations and {fmt(sk_doc["district_count"])} police districts across South Africa (Jul–Sep 2026 vs Jul–Sep 2025). Places stop at police-station level; no street, farm or private victim location is shown. {label_tag('Proven')} {src_links(['saps_q2_xlsx'])}</p>
<p class="note">Canonical join keys (<code>&lt;prov&gt;-&lt;station-slug&gt;</code>, e.g. <code>wc-khayelitsha</code>, <code>gp-sandton</code>) are published as <a href="/assets/station-keys.json">station-keys.json</a> for cross-linking across watch sites. Deep-link any profile with <code>?station=&lt;station_key&gt;</code> or <code>?district=&lt;district_key&gt;</code>, or explore from the <a href="/heat-map/">heat map</a>.</p>
<div id="stations-app" aria-live="polite"></div>
<section id="stations-static">
<h2>Coverage by province</h2>
<table><thead><tr><th>Province</th><th>Code</th><th class="n">Police districts</th><th class="n">Police stations</th></tr></thead><tbody>{prov_rows}</tbody></table>
<h2>Top 20 police stations by recorded murder (Jul–Sep 2026)</h2>
<p class="note">Enable JavaScript to search all {fmt(sk_doc["station_count"])} stations and {fmt(sk_doc["district_count"])} districts or open any profile inline. {label_tag('Proven')}</p>
<table><thead><tr><th>Station</th><th>District</th><th>Province</th><th class="n">Murder (Jul–Sep 2026)</th><th class="n">Jul–Sep 2025</th><th class="n">GBV: rape</th><th class="n">Kidnapping</th><th class="n">All 17 serious</th></tr></thead><tbody>{''.join(top_rows)}</tbody></table>
</section>"""
    return page("/stations/", "Police stations and districts", body, scripts=("/assets/stations-data.js", "/assets/stations.js"), indexable=indexable)


def high_profile_page(hp, indexable=False):
    sections = []
    for item in hp["sections"]:
        lis = "".join(
            f'<li data-id="{e(ent["id"])}">{label_tag(ent["label"])} {e(ent["text"])} {entry_src_links(ent["sources"])}</li>'
            for ent in item["entries"])
        sections.append(f'<section data-id="{e(item["id"])}"><h2>{e(item["type"])}</h2><ul class="facts">{lis}</ul></section>')
    out = hp["outcomes"]
    out_rows = "".join(
        f'<tr data-id="{e(r["id"])}"><td>{e(r["crime"])}</td><td>{e(r["charges"])}</td><td>{e(r["detection"])}</td>'
        f'<td>{e(r["saps_conviction"])}</td><td>{e(r["npa_conviction"])}</td></tr>'
        for r in out["rows"])
    body = f"""<h1>High-profile crimes</h1>
{freshness_tag(F.stamp_checked_updated(hp))}
{F.freshness_note_markup()}
<p>One entry per high-profile crime type. Official counts and civil-society or survey figures sit side by side with their own labels and are never added together. Per-day figures are arithmetic from official counts (92 days in Jul–Sep 2026, 365 in 2025/26).</p>
{''.join(sections)}
<section data-id="{e(out["id"])}"><h2>{e(out["title"])}</h2>
<p>{e(out["intro"])} {label_tag(out["label"])}</p>
<table><thead><tr><th>Crime</th><th>Charges reported</th><th>SAPS detection rate (2024/25)</th><th>SAPS-reported conviction rate</th><th>NPA conviction rate</th></tr></thead><tbody>{out_rows}</tbody></table>
<p>{entry_src_links(out["sources"])}</p></section>"""
    return page("/high-profile/", "High-profile crimes", body, indexable=indexable)


def media_gap_page(mg, indexable=False):
    windows = []
    for i, obs in enumerate(mg["observations"]):
        rows = "".join(
            f'<tr data-id="{e(r["id"])}"><td>{e(r["crime_type"])}</td><td>{e(r["official"])} {label_tag(r["label"])}</td>'
            f'<td>{e(r["emphasis"])}</td><td>{e(r["driver"])}</td><td>{entry_src_links(r["sources"])}</td></tr>'
            for r in obs["rows"])
        status = "most recent window" if i == 0 else "closed window, kept as a dated record"
        windows.append(
            f'<section data-id="{e(obs["id"])}"><h2>Observation window: {e(obs["period_label"])} ({status})</h2>'
            f'<p>{e(obs["intro"])}</p>'
            f'<table><thead><tr><th>Crime type</th><th>Official count (recorded by SAPS)</th><th>What the coverage emphasised</th>'
            f'<th>Driver (observation)</th><th>Source</th></tr></thead><tbody>{rows}</tbody></table></section>')
    fe = mg["factual_errors"]
    off = fe["official"]
    items = "".join(f'<li data-id="{e(it["id"])}">{e(it["text"])} {entry_src_links(it["sources"])}</li>' for it in fe["items"])
    body = f"""<h1>Media vs official</h1>
{freshness_tag(F.stamp_checked_updated(mg))}
{F.freshness_note_markup()}
<p>Dated observation windows, newest first, each set against the official tables. A closed window is kept as a record of that period and is not the live picture. The label on each row applies to the official figure; coverage notes are observations, not scored findings.</p>
{''.join(windows)}
<h2>Misreported statistic (factual_error)</h2>
<p data-id="{e(off["id"])}">{label_tag(off["label"])} {e(off["text"])} {entry_src_links(off["sources"])}</p>
<ul>{items}</ul>"""
    return page("/media-gap/", "Media vs official", body, indexable=indexable)


def method_page(indexable=False):
    rules = "".join(f"<li>{e(r)}</li>" for r in C.METHOD_RULES)
    popia = "".join(f"<li>{e(r)}</li>" for r in C.METHOD_POPIA)
    checks = "".join(f"<p>{e(r)}</p>" for r in C.CHECKS_TEXT)
    gaps = "".join(f"<li>{e(r)}</li>" for r in C.GAPS_OPEN)
    labels = "".join(f"<li>{label_tag(l)}</li>" for l in C.LABELS)
    reg = "".join(
        f'<tr><td>{e(t)}</td><td>{e(k)}</td><td><a href="{e(u)}" rel="noopener noreferrer">{e(u)}</a></td></tr>'
        for sid, (t, u, k) in C.SOURCES.items())
    F.assert_method_fresh()
    body = f"""<h1>Method and sources</h1>
{freshness_tag(F.stamp_reviewed(C.METHOD_LAST_REVIEWED))}
<h2>Rules</h2><ol>{rules}</ol>
<h2>Fact labels</h2><ul class="labels">{labels}</ul>
<h2>Privacy</h2><ul>{popia}</ul>
<h2>Privacy rules and visitors</h2>
<p>The shared Watch-site privacy rules, this site's stricter rules, and how the GoatCounter visitor counter works are on the <a href="/privacy/">Privacy</a> page.</p>
<p>The site uses one self-hosted script that only shows how fresh the page is; it makes no network calls and sets no cookies or storage; the date shows without it.</p>
<h2>How the work is checked</h2>{checks}
<h2>Gaps still open</h2><ul>{gaps}</ul>
<h2>Source register</h2>
<table><thead><tr><th>Source</th><th>Type</th><th>Link</th></tr></thead><tbody>{reg}</tbody></table>"""
    return page("/method/", "Method and sources", body, indexable=indexable)


def privacy_page(indexable=False):
    shared = SHARED_PRIVACY_PATH.read_text(encoding="utf-8")
    per_site = """<section id="about-this-site">
<h2>About this site</h2>

<h3>What this site is</h3>
<p>CrimeWatch SA reports on crime reporting already in the public domain. Official and civil-society figures are shown side by side and are never added together. The focus is on victims and reducing their number. Our methodology and source register are published on the <a href="/method/">Method and sources</a> page.</p>

<h3>Sources</h3>
<p>The sources are listed in the source register on the <a href="/method/">Method and sources</a> page. They include SAPS quarterly crime statistics, parliamentary replies, and civil-society sources such as Oxpeckers for wildlife crime, which are used as claims and labelled Alleged.</p>

<h3>What this site publishes and holds</h3>
<p>Crime figures, maps and tables, station and trend pages, high-profile crime items, a comparison of media and official figures, and daily sweeps of cited reports. Calculated figures are labelled as arithmetic and show the inputs. Incident-level farm-attack lists are not published; the site uses official counts and civil-society register totals only.</p>

<h3>Names and masking on this site</h3>
<ul>
<li>Names and general locations already published by a cited outlet may be used, always with the source link and one of the five fact labels, subject to the shared privacy rules and the stricter CrimeWatch rules below.</li>
<li>Everyone who is accused, arrested or granted bail is shown only by initials or a description, for example "a man, 34", unless they are a politician, official or very public figure in their public role. Copied source headlines that name an accused politician or official stay as published. Junior police officers stay private people and get initials or a description only.</li>
<li>People convicted by a court may be named, unless naming them could identify a child victim. Adults who have died may be named.</li>
<li>Child victims, including children who have died, are never named and their school is never given; we only link the article. Our wording does not state the exact age of anyone under 18.</li>
<li>Places are given only at town or police-station level. Maps and tables go no finer than a police station: province, police district and station only, never a street, farm or victim location.</li>
<li>Incidental private people stay redacted: children, home addresses and family members, including where a cited outlet named them.</li>
<li>No identity numbers, phone numbers, email addresses or photographs of private people.</li>
<li>Organised-crime figures are not named.</li>
<li>Where an item is about a private person, an accused person, a child or a child who has died, our link text is the outlet and a date only, and the link itself stays.</li>
<li>We may link to an external site that itself publishes personal information. We do not control other sites. If a link on this site leads to personal information that should not be public, tell us at <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a> and we will review the link.</li>
</ul>

<h3>Scores, ratings and replies</h3>
<p>This site does not publish scores or ratings of people.</p>

<h3>Visitor counter on this site</h3>
<p>This site uses the GoatCounter visitor counter on every page. No view count is shown on the pages.</p>

<h3>How long information stays</h3>
<p>Each build replaces the published pages. Earlier versions stay in the site's public repository history. E-mail sent to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a> is kept in that mailbox while the request is handled.</p>

<h3>Corrections on this site</h3>
<p>To ask us to correct or remove content, or to send a privacy request, write to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a>.</p>
</section>
"""
    body = f"""<h1>Privacy</h1>
{shared}
{per_site}"""
    return page("/privacy/", "Privacy", body, indexable=indexable)



def _sweep_item_html(item: dict, edition_date: str) -> str:
    handles = item.get("handles") or []
    handle_bits = ", ".join(e(h.get("display") or f"@{h['handle']}") for h in handles)
    handle_p = f'<p class="sweep-handles">Handles: {handle_bits}</p>' if handle_bits else ""
    place = f'<p class="note">{e(item["place"])}</p>' if item.get("place") else ""
    lab = label_tag(item["label"]) if item.get("label") else ""
    sources = "".join(
        f'<li><a href="{e(s["url"])}" rel="noopener noreferrer">{e(sweeps.source_link_text(item, s, edition_date))}</a></li>'
        for s in item["sources"]
    )
    return (
        f'<article class="sweep-item" data-id="{e(item["id"])}">'
        f'<h3>{e(item["title"])}</h3>{place}{lab}'
        f'<p>{e(item["summary"])}</p>{handle_p}'
        f'<p class="src">Source:</p><ul class="sweep-sources">{sources}</ul>'
        f"</article>"
    )


def _sweep_day_html(day: dict) -> str:
    items = "".join(_sweep_item_html(item, day["date"]) for item in day["items"])
    if not day["items"]:
        items = '<p class="note">No cited items in this edition.</p>'
    compiled = f' ({e(day["compiled_sast"])})' if day.get("compiled_sast") else ""
    return (
        f'<section class="sweep-day" aria-labelledby="sweep-day-{e(day["date"])}">'
        f'<h2 id="sweep-day-{e(day["date"])}">{e(day["date"])}{compiled}</h2>'
        f'<p class="lede">{e(day["summary"])}</p>{items}</section>'
    )


def daily_sweeps_page(catalog, indexable=False):
    days_html = "".join(_sweep_day_html(day) for day in catalog["days"])
    body = f"""<h1>Daily sweeps</h1>
<p class="lede">Official, media and civil-society items from each CrimeWatch daily sweep, with a fetched source on every fact. Pick a day, or search by a public official, police or media handle.</p>
<p class="disclaimer">{e(sweeps.DISCLAIMER)}</p>
<div class="sweep-tools">
<div class="field"><label for="sweep-day">Day</label>
<select id="sweep-day"></select></div>
<div class="field" role="search" aria-labelledby="sweep-search-label">
<label id="sweep-search-label" for="sweep-handle">Search sweeps by handle</label>
<input id="sweep-handle" type="search" list="sweep-handles" autocomplete="off" spellcheck="false">
<datalist id="sweep-handles"></datalist>
</div>
</div>
<p id="sweep-status" aria-live="polite"></p>
<div id="sweep-results">{days_html}</div>
<noscript><p class="note">The editions are listed above in date order. The day menu and handle search need JavaScript, which runs only from this site.</p></noscript>
<p class="privacy-note">On this page, names and general locations already published by a cited outlet may be used, with the source link and one of the five fact labels: Proven, Established, Alleged, Disputed and Not established, subject to the rules that follow. Everyone who is accused, arrested or granted bail is shown only by initials or a description, for example "a man, 34", and never by full name, unless they are a public figure such as a politician or an official; copied source headlines that name an accused politician or official stay as published, while junior police officers are not public figures and stay initials or description only. A charge, an arrest or bail is what was alleged or ordered, not proof of guilt. People convicted by a court may be named, unless naming them could identify a child victim. Adults who have died may be named. Child victims, including children who have died, are never named and their school is never given; we only link the article. Children, home addresses and family members stay redacted, and organised-crime figures are not named; a private person may also be described without a name, for example “a farmer and his wife”. Places are given only at town or police-station level. Public figures such as politicians and officials, and official police and media accounts, can be named in their public role. Source links are always kept and never dropped. Where an item is about a private person, an accused person, a child or a child who has died, our link text is the outlet and a date only, and the link itself stays. We may link to an external page that itself names someone; that exposure is the publisher’s. These rules are applied through editorial review and independent privacy review, with automated checks for children's details, addresses, family members and places. We report, redact where the rule requires, and reference.</p>"""
    return page(
        "/daily-sweeps/",
        "Daily sweeps",
        body,
        scripts=("/assets/sweeps-data.js", "/assets/sweeps.js"),
        indexable=indexable,
    )


def not_found_page(indexable=False):
    return page("/404.html", "Not found", '<h1>Page not found</h1><p><a href="/">Back to the home page</a>.</p>', indexable=indexable)


# ---------------------------------------------------------------- build
def build(out: Path = DEFAULT_OUT, indexable=None, host=None) -> Path:
    # Flag defaults off. A flag-on or /daily/ build is refused without (a), (b)
    # and a recorded public-page GO (RFC-006 §11). The public-page GO is not
    # recorded yet, so a flag-on or /daily/ build currently fails closed.
    # The hook inspects planned rels, the output tree, and source assets
    # itself so a /daily/ path cannot be written if the caller omits args.
    live = resolve_indexable(indexable, host)
    catalog = sweeps.load()
    sweep_payload = sweeps.payload(catalog)
    long_df, stations, districts, pop, geo = load_frames()
    payload = map_payload(long_df, stations, districts, pop)
    figures_as_of, last_updated = banner_dates()
    sk_doc = SK.build_station_keys(
        stations,
        districts,
        str(stations["period"].iloc[0]),
        str(stations["source_url"].iloc[0]),
    )
    tpayload = TD.trends_payload(long_df, stations, districts, pop, figures_as_of, last_updated, sk_doc=sk_doc)
    spayload = TD.stations_payload(stations, districts, LAYERS, NO_STATION_DATA, figures_as_of, last_updated, sk_doc=sk_doc)
    paths, viewbox = project_paths(geo)
    F.assert_method_fresh()
    hp = F.load_high_profile()
    mg = F.load_media_gap()
    quarterly = F.load_quarterly_check(figures_as_of_text())
    robots = "User-agent: *\nAllow: /\n" if live else "User-agent: *\nDisallow: /\n"
    files = {
        "index.html": home_page(quarterly, indexable=live),
        "heat-map/index.html": heat_map_page(payload, paths, viewbox, quarterly, indexable=live),
        "trends/index.html": trends_page(tpayload, quarterly, indexable=live),
        "stations/index.html": stations_page(spayload, sk_doc, quarterly, indexable=live),
        "high-profile/index.html": high_profile_page(hp, indexable=live),
        "media-gap/index.html": media_gap_page(mg, indexable=live),
        "method/index.html": method_page(indexable=live),
        "privacy/index.html": privacy_page(indexable=live),
        "daily-sweeps/index.html": daily_sweeps_page(catalog, indexable=live),
        "404.html": not_found_page(indexable=live),
        "robots.txt": robots,
        "_config.yml": JEKYLL_CONFIG,
        "assets/map-data.js": "window.CW_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
        "assets/trends-data.js": "window.CW_TRENDS = " + json.dumps(tpayload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
        "assets/stations-data.js": "window.CW_STATIONS = " + json.dumps(spayload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
        "assets/station-keys.json": json.dumps(sk_doc, indent=2) + "\n",
        "assets/sweeps-data.js": "window.CW_SWEEPS = " + json.dumps(sweep_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
    }
    for name in ("site.css", "map.js", "trends.js", "stations.js", "sweeps.js", "health-line.js"):
        files[f"assets/{name}"] = (ASSETS_SRC / name).read_text()
    # Detect /daily/ in planned rels, leftover output, and ASSETS_SRC
    # separately. A source-tree daily page is not copied into `files` before
    # this check, so the source_dirs=[ASSETS_SRC] arm is what catches it.
    dr.assert_build_allowed(rels=files, out=out, source_dirs=[ASSETS_SRC])
    if out.exists():
        shutil.rmtree(out)
    for rel, text in files.items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    figures_as_of, last_updated = banner_dates()
    refreshed = H.latest_sweep_refresh(catalog)
    # Metadata files: sitemap.xml, llms.txt, the station
    # crosswalk and the geography pin. The committed crosswalk must be current.
    _rows, _errors = X.check_all()
    if _errors or not X.OUTPUT_PATH.is_file() or X.OUTPUT_PATH.read_text(encoding="utf-8") != X.render(_rows):
        raise ContentError("data/sa_geo_saps_crosswalk.json is missing, stale or invalid: " + "; ".join(_errors or ["stale"]))
    groundwork = G.write_groundwork(out, lastmod=H.iso_sast(refreshed)[:10],
                                    data_as_of=H.iso_sast(refreshed), indexable=live)
    manifest = {rel: hashlib.sha256((out / rel).read_bytes()).hexdigest()
                for rel in sorted(list(files) + groundwork)}
    dataset_manifest = {
        "figures_as_of": figures_as_of,
        "last_updated": last_updated,
        "data_refreshed_sast": H.iso_sast(refreshed),
        "data_cadence": H.CADENCE,
    }
    dataset_manifest.update(G.manifest_block(H.iso_sast(refreshed), indexable=live))
    dataset_manifest["files"] = manifest
    (out / "manifest.json").write_text(json.dumps(dataset_manifest, indent=2) + "\n")
    return out


def main(argv):
    out = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT
    try:
        build(out)
    except (ContentError, F.FreshError, H.HealthLineError, FileNotFoundError, KeyError, ValueError, dr.DailyReleaseError) as exc:
        print(f"FAIL site build: {exc}", file=sys.stderr)
        return 1
    print(f"site built -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
