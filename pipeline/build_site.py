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
rules of 30 November, 2 December and 10 December 2026, and the owner's decision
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
import sweeps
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
    ("/high-profile/", "High-profile crimes"),
    ("/media-gap/", "Media vs official"),
    ("/daily-sweeps/", "Daily sweeps"),
    ("/method/", "Method and sources"),
]

CSP = ("default-src 'none'; style-src 'self'; script-src 'self'; "
       "img-src 'self' https://grokforum.goatcounter.com; "
       "base-uri 'none'; form-action 'none'")
GC_PIXEL_SRC = "https://grokforum.goatcounter.com/count?p=/crimewatch/"
GC_BADGE_SRC = "https://grokforum.goatcounter.com/counter//crimewatch/.svg?no_branding=1"
GC_PIXEL_IMG = f'<img src="{GC_PIXEL_SRC}" alt="">'
GC_BADGE_IMG = f'<img src="{GC_BADGE_SRC}" alt="Views for this page">'
GC_HOME_MARKUP = f"<p>{GC_PIXEL_IMG}{GC_BADGE_IMG}</p>"
JEKYLL_CONFIG = (
    "# CrimeWatch SA public draft site. Keep the repo README off the site.\n"
    "exclude:\n"
    "  - README.md\n"
    "  - changes/\n"
    "  - STATUS.md\n"
    "  - tests/\n"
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
<p>Privacy contact: <a href="mailto:{PRIVACY_EMAIL}">{PRIVACY_EMAIL}</a>.</p>
<p class="disclaimer">{e(sweeps.DISCLAIMER)}</p>
<p><a href="{e(C.SOURCES['watch_directory'][1])}" rel="noopener noreferrer">Part of the Watch network — watch.grokforum.site</a></p>
<p>{e("E&OE")}. Findings are subject to the source data. Our methodology is published on the <a href="/method/">Method and sources</a> page. Report errors to <a href="mailto:{PRIVACY_EMAIL}">{PRIVACY_EMAIL}</a>; confirmed errors will be retracted.</p>{GC_HOME_MARKUP if path == "/" else ""}</footer>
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
    privacy_rules = "".join(f"<li>{e(r)}</li>" for r in C.PRIVACY_RULES)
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
<h2>Privacy rules</h2><ol>{privacy_rules}</ol>
<h2>How the work is checked</h2>{checks}
<h2>Gaps still open</h2><ul>{gaps}</ul>
<h2>How this site treats visitors</h2>
<p>The site uses one self-hosted script that only shows how fresh the page is; it makes no network calls and sets no cookies or storage; the date shows without it.</p>
<p>The home page uses a cookie-free, JavaScript-free GoatCounter image pixel and GoatCounter's official "Views for this page" SVG badge. The visible official "Views for this page" badge is fetched from GoatCounter on each home-page view. GoatCounter stores aggregates only (browser, operating system, country-level location, language, and path counts). It does not store IP addresses in its database. IP address and User-Agent are held in memory for eight hours to count unique visits. Individual pageviews are turned off. The public-counter setting is used to display the badge. GoatCounter is hosted in Finland and Germany, and the operator is in Ireland. The privacy contact is already in the footer.</p>
<h2>Source register</h2>
<table><thead><tr><th>Source</th><th>Type</th><th>Link</th></tr></thead><tbody>{reg}</tbody></table>"""
    return page("/method/", "Method and sources", body, indexable=indexable)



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
<p>On this page, names and general locations already published by a cited outlet may be used, with the source link and one of the five fact labels: Proven, Established, Alleged, Disputed and Not established, subject to the rules that follow. Everyone who is accused, arrested or granted bail is shown only by initials or a description, for example "a man, 34", and never by full name, unless they are a public figure such as a politician or an official; copied source headlines that name an accused politician or official stay as published, while junior police officers are not public figures and stay initials or description only. A charge, an arrest or bail is what was alleged or ordered, not proof of guilt. People convicted by a court may be named, unless naming them could identify a child victim. Adults who have died may be named. Child victims, including children who have died, are never named and their school is never given; we only link the article. Children, home addresses and family members stay redacted, and organised-crime figures are not named; a private person may also be described without a name, for example “a farmer and his wife”. Places are given only at town or police-station level. Public figures such as politicians and officials, and official police and media accounts, can be named in their public role. Source links are always kept and never dropped. Where an item is about a private person, an accused person, a child or a child who has died, our link text is the outlet and a date only, and the link itself stays. We may link to an external page that itself names someone; that exposure is the publisher’s. These rules are applied through editorial review and independent privacy review, with automated checks for children's details, addresses, family members and places. We report, redact where the rule requires, and reference.</p>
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
<noscript><p class="note">The editions are listed above in date order. The day menu and handle search need JavaScript, which runs only from this site.</p></noscript>"""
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
    paths, viewbox = project_paths(geo)
    F.assert_method_fresh()
    hp = F.load_high_profile()
    mg = F.load_media_gap()
    quarterly = F.load_quarterly_check(figures_as_of_text())
    robots = "User-agent: *\nAllow: /\n" if live else "User-agent: *\nDisallow: /\n"
    files = {
        "index.html": home_page(quarterly, indexable=live),
        "heat-map/index.html": heat_map_page(payload, paths, viewbox, quarterly, indexable=live),
        "high-profile/index.html": high_profile_page(hp, indexable=live),
        "media-gap/index.html": media_gap_page(mg, indexable=live),
        "method/index.html": method_page(indexable=live),
        "daily-sweeps/index.html": daily_sweeps_page(catalog, indexable=live),
        "404.html": not_found_page(indexable=live),
        "robots.txt": robots,
        "_config.yml": JEKYLL_CONFIG,
        "assets/map-data.js": "window.CW_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
        "assets/sweeps-data.js": "window.CW_SWEEPS = " + json.dumps(sweep_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n",
    }
    for name in ("site.css", "map.js", "sweeps.js", "health-line.js"):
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
    # Wave 2 shared groundwork (RFC-023): sitemap.xml, llms.txt, the station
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
