"""Wave 2 shared groundwork files for the built site: sitemap.xml, llms.txt and the dataset manifest block.

Called by build_site.build() after the HTML pages are written. Everything here
is deterministic for a given build date. Nothing here changes indexing:
robots.txt and the robots meta tags are written by build_site.py and stay
noindex / Disallow while the site is a draft.
"""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import saps_mdb_crosswalk as X

ROOT = Path(__file__).resolve().parent.parent
SITE_BASE = "https://crimewatch.grokforum.site/"
SITE_ID = "crimewatch"
SITE_TITLE = "CrimeWatch SA"
SUMMARY = ("Daily crime-news editions and official SAPS crime statistics for South Africa, "
           "with civil-society counts shown separately and labelled.")
STATUS_LINE = "Status: DRAFT (not indexed; robots.txt Disallow: /; noindex, nofollow)"
LICENCE_LINE = "Software: AGPL-3.0. Data and text: CC BY-SA 4.0."
CONTACT = "privacy@grokforum.site"
METHODOLOGY_URL = SITE_BASE + "method/"
CADENCE_DAYS = 1  # weekday-daily refresh of the daily-sweep editions
LOCK_PATH = ROOT / "geo-ref.lock.json"
CROSSWALK_SRC = ROOT / "data" / "sa_geo_saps_crosswalk.json"
CROSSWALK_SITE_PATH = "data/sa_geo_saps_crosswalk.json"
LOCK_SITE_PATH = "data/geo-ref.lock.json"

EXCLUDED_HTML = {"404.html"}
EXCLUDED_DIRS = ("changes/", "data/", "assets/")


def page_paths(site: Path) -> list[str]:
    """Site-relative paths of public HTML pages, as URL paths."""
    urls = []
    for p in sorted(site.rglob("*.html")):
        rel = p.relative_to(site).as_posix()
        if rel in EXCLUDED_HTML or rel.startswith(EXCLUDED_DIRS):
            continue
        if rel == "index.html":
            urls.append("/")
        elif rel.endswith("/index.html"):
            urls.append("/" + rel[: -len("index.html")])
        else:
            urls.append("/" + rel)
    return sorted(set(urls), key=lambda u: (u != "/", u))


def sitemap_xml(site: Path, lastmod: str) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path in page_paths(site):
        lines += ["  <url>", f"    <loc>{escape(SITE_BASE.rstrip('/') + path)}</loc>",
                  f"    <lastmod>{escape(lastmod)}</lastmod>", "  </url>"]
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def llms_txt(site: Path) -> str:
    has_privacy = (site / "privacy" / "index.html").is_file()
    lines = [
        f"# {SITE_TITLE}",
        "",
        f"> {SUMMARY}",
        "",
        f"- {STATUS_LINE}",
        f"- Licence: {LICENCE_LINE} Closed or proprietary use requires a written agreement (see COMMERCIAL.md). Official and third-party source material remains under its own terms.",
        f"- Contact: {CONTACT}",
        "",
        "## Pages",
        "",
    ]
    titles = {
        "/": "Home",
        "/heat-map/": "Heat map",
        "/trends/": "Trends",
        "/stations/": "Stations",
        "/high-profile/": "High-profile crimes",
        "/media-gap/": "Media vs official",
        "/daily-sweeps/": "Daily sweeps",
        "/method/": "Method and sources (includes the privacy rules)",
        "/privacy/": "Privacy notice",
    }
    for path in page_paths(site):
        lines.append(f"- [{titles.get(path, path)}]({SITE_BASE.rstrip('/') + path})")
    if not has_privacy:
        lines.append(f"- [Privacy rules]({METHODOLOGY_URL}): published on the Method and sources page; corrections and removal requests go to {CONTACT}.")
    lines += [
        f"- [Sitemap]({SITE_BASE}sitemap.xml)",
        "",
        "## Machine-readable data",
        "",
        f"- [Dataset manifest]({SITE_BASE}manifest.json)",
        f"- [SAPS station to municipality crosswalk]({SITE_BASE}{CROSSWALK_SITE_PATH})",
        f"- [Geography key pin]({SITE_BASE}{LOCK_SITE_PATH})",
        "- [Shared Watch dataset catalogue](https://watch.grokforum.site/data/index.json)",
        "- [Shared SA geography key manifest](https://watch.grokforum.site/data/v1/geo/manifest.json)",
        "",
    ]
    return "\n".join(lines)


def manifest_block(data_as_of: str, indexable: bool = False) -> dict:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    rows = json.loads(CROSSWALK_SRC.read_text(encoding="utf-8"))
    counts = X.summary(rows)
    return {
        "site_id": SITE_ID,
        "name": SITE_TITLE,
        "url": SITE_BASE,
        "status": "DRAFT",
        "data_as_of": data_as_of,
        "cadence_days": CADENCE_DAYS,
        "indexable": bool(indexable),
        "methodology_url": METHODOLOGY_URL,
        "privacy_rules_url": METHODOLOGY_URL,
        "contact": CONTACT,
        "licence_code": "AGPL-3.0",
        "licence_data": "CC BY-SA 4.0",
        "commercial_terms": "COMMERCIAL.md",
        "sitemap_url": SITE_BASE + "sitemap.xml",
        "llms_url": SITE_BASE + "llms.txt",
        "geo_key": {
            "source_repo": lock["source_repo"],
            "tag": lock["tag"],
            "commit_sha": lock["commit_sha"],
            "mdb_vintage": lock["mdb_vintage"],
            "lock_url": SITE_BASE + LOCK_SITE_PATH,
        },
        "datasets": [
            {
                "id": "sa_geo_saps_crosswalk",
                "title": "SAPS police station to MDB municipality crosswalk (MDB 2021)",
                "json_url": SITE_BASE + CROSSWALK_SITE_PATH,
                "schema_url": lock["files"]["sa_geo_saps_crosswalk.schema.json"]["url"],
                "stations": counts["stations"],
                "mapped": counts["mapped"],
                "unmapped": counts["unmapped"],
            }
        ],
    }


def write_groundwork(site: Path, lastmod: str, data_as_of: str, indexable: bool = False) -> list[str]:
    """Write sitemap.xml, llms.txt and the data files; return the site-relative paths written."""
    X.verify_pinned_files()
    written = {}
    (site / "data").mkdir(parents=True, exist_ok=True)
    written[CROSSWALK_SITE_PATH] = CROSSWALK_SRC.read_text(encoding="utf-8")
    written[LOCK_SITE_PATH] = LOCK_PATH.read_text(encoding="utf-8")
    written["sitemap.xml"] = sitemap_xml(site, lastmod)
    written["llms.txt"] = llms_txt(site)
    for rel, text in written.items():
        (site / rel).write_text(text, encoding="utf-8")
    return sorted(written)
