"""Build data/place_towns.json, the reviewed list of places allowed at town level or coarser.

Used by pipeline/place_guard.py (RFC-020). Run by hand when a reviewer wants the
list refreshed; the result is committed and reviewed like any other data file.
Network use: one Wikipedia page (pinned to a revision) and one Natural Earth file.
Nothing is invented: every name comes from one of the sources below.
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from place_guard import squash  # noqa: E402
OUT = ROOT / "data" / "place_towns.json"

WIKI_TITLE = "List of municipalities in South Africa"
WIKI_OLDID = 1380610508
WIKI_URL = f"https://en.wikipedia.org/w/index.php?title=List_of_municipalities_in_South_Africa&oldid={WIKI_OLDID}"
NE_COUNTRIES_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
                    "geojson/ne_110m_admin_0_countries.geojson")
NE_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
          "geojson/ne_10m_populated_places_simple.geojson")


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "crimewatch-sa-place-list/1"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read()


def link_text(cell: str):
    m = re.match(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cell.strip())
    if not m:
        return None
    return (m.group(2) or m.group(1)).split(",")[0].strip()


def municipalities_and_seats():
    url = (f"https://en.wikipedia.org/w/api.php?action=parse&oldid={WIKI_OLDID}"
           "&prop=wikitext&format=json")
    text = json.loads(get(url))["parse"]["wikitext"]["*"]
    munis, seats = set(), set()
    for row in re.split(r"\n\|-\s*\n", text):
        cells = [c[1:].strip() for c in row.split("\n")
                 if c.startswith("|") and not c.startswith(("|}", "|-"))]
        if len(cells) < 4 or not re.match(r"\[\[[^\]]*Municipality", cells[0]):
            continue
        name = link_text(cells[0])
        name = re.sub(r"\s+(Metropolitan|District|Local)\s+Municipality$", "", name)
        name = re.sub(r"^City of\s+", "", name)
        munis.add(name)
        local = "Local Municipality" in cells[0]
        seat_cell = cells[4] if local and len(cells) > 4 else cells[3]
        seat = link_text(seat_cell)
        if seat:
            seats.add(seat)
    return sorted(munis), sorted(seats)


def main():
    munis, seats = municipalities_and_seats()
    ne = json.loads(get(NE_URL))
    ne_names = sorted({f["properties"]["name"] for f in ne["features"]
                       if f["properties"].get("adm0_a3") == "ZAF"})
    countries = sorted({f["properties"]["NAME"] for f in json.loads(get(NE_COUNTRIES_URL))["features"]})
    stations = sorted(pd.read_csv(ROOT / "data" / "stations_q2_2026_27_layers.csv")["station"].astype(str).unique())
    districts = sorted(pd.read_csv(ROOT / "data" / "districts_q2_2026_27_layers.csv")["district"].astype(str).unique())
    provinces = sorted({f["properties"]["province"]
                        for f in json.loads((ROOT / "data" / "geo" / "za_provinces.geojson").read_text())["features"]})
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text())
    today = date.today().isoformat()
    doc = {
        "version": 1,
        "note": ("Places allowed at town level or coarser for the sub-town place check (RFC-020). "
                 "Seed list, reviewer-extendable: add a name only with a reason in 'manual' or with a "
                 "listed source. Not published on the site."),
        "sources": {
            "provinces": {"title": "Province names in the committed boundary file",
                          "url": "data/geo/za_provinces.geojson", "fetched": today},
            "municipalities": {"title": f"{WIKI_TITLE} (metropolitan, district and local municipality names, a secondary compilation of Municipal Demarcation Board data)",
                               "url": WIKI_URL, "fetched": today},
            "seats": {"title": f"{WIKI_TITLE}: municipal seats (main towns)", "url": WIKI_URL, "fetched": today},
            "saps_districts": {"title": "SAPS police district names in the committed quarterly release",
                               "url": manifest["workbook"]["url"], "fetched": today},
            "saps_stations": {"title": "SAPS police station names in the committed quarterly release",
                              "url": manifest["workbook"]["url"], "fetched": today},
            "countries": {"title": "Natural Earth countries (coarser than a province), public domain",
                          "url": NE_COUNTRIES_URL, "fetched": today},
            "natural_earth": {"title": "Natural Earth populated places (South Africa), public domain",
                              "url": NE_URL, "fetched": today},
        },
        "places": {
            "provinces": provinces,
            "municipalities": munis,
            "seats": seats,
            "saps_districts": districts,
            "saps_stations": stations,
            "natural_earth": ne_names,
            "countries": countries,
        },
        "manual": [
            {"name": "Qwaqwa",
             "reason": "Town-level area in the Free State used as the place on main and in the owner's own example 'Qwaqwa, Free State'; its municipal seat is already on the list."},
            {"name": "Soweto",
             "reason": "Johannesburg's largest township, named at town level in a place field on main, in a SAPS-sourced item; a main place, not a private person's home."},
            {"name": "Esikhawini",
             "reason": "A KwaZulu-Natal town named at town level as the place of a police operation on main, from an official statement; not a private person's home."},
            {"name": "Cape Flats",
             "reason": "A Cape Town region named at regional level in a place field on main for a police operation, from an official statement; coarser than a town."},
            {"name": "Bojanala Platinum",
             "reason": "The official name of a North West district municipality, shortened to Bojanala in the source list; used at district level in a place field on main."},
            {"name": "Kuils River",
             "reason": "A Cape Town town and suburb named at town level by the provincial briefing cited on main; a main place, not a private person's home."},
        ],
    }
    # Keep a withheld place off the list: read the hashes from the committed list so the name never
    # appears in the repository.
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    withheld = old.get("withheld_sha256") or []
    drop = {w["sha256"] for w in withheld}
    doc["withheld_sha256"] = withheld
    for key, names in doc["places"].items():
        doc["places"][key] = [n for n in names if hashlib.sha256(squash(n).encode("utf-8")).hexdigest() not in drop]
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in doc["places"].items()})


if __name__ == "__main__":
    sys.exit(main())
