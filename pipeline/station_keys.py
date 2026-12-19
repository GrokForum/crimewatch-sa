"""Canonical deterministic police-station and district key contract (RFC-022).

Format:
  station_key  = <province_code>-<station-slug>   (e.g. wc-khayelitsha, gp-sandton)
  district_key = <province_code>-<district-slug>  (e.g. wc-city-of-cape-town-district)

Province codes:
  ec, fs, gp, kzn, lp, mp, nc, nw, wc

Slug rule:
  NFKD ASCII lowercase, '&' replaced by ' and ', non-alphanumeric runs
  collapsed to '-', leading/trailing '-' stripped.

Collision rule:
  Across the official Q2 2026/27 SAPS station table (1,174 stations, 55
  districts), base keys have zero collisions. If a future release ever produces
  an intra-province collision on base station_key, colliding rows are
  disambiguated by appending '-<district-slug>'. Any remaining collision fails
  closed with ValueError.
"""
from collections import Counter
import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

from provinces import canonical_province

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUT_PATH = DATA / "station_keys.json"

SCHEMA_VERSION = "1.0"
SLUG_RULE = (
    "<prov>-<station-slug> (lowercase ASCII; '&' -> 'and'; non-alphanumeric "
    "runs -> '-'; stripped of leading/trailing '-'; intra-province collisions "
    "disambiguated with -<district-slug>)"
)

PROVINCE_CODES = {
    "Eastern Cape": "ec",
    "Free State": "fs",
    "Gauteng": "gp",
    "KwaZulu-Natal": "kzn",
    "Limpopo": "lp",
    "Mpumalanga": "mp",
    "Northern Cape": "nc",
    "North West": "nw",
    "Western Cape": "wc",
}


def province_code(province: str) -> str:
    canon = canonical_province(province)
    return PROVINCE_CODES[canon]


def slugify(name: str) -> str:
    raw = str(name).strip()
    ascii_text = (
        unicodedata.normalize("NFKD", raw)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    ascii_text = ascii_text.replace("&", " and ")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not slug:
        raise ValueError(f"cannot build slug from empty/non-ASCII name: {name!r}")
    return slug


def make_station_key(province: str, station: str) -> str:
    return f"{province_code(province)}-{slugify(station)}"


def make_district_key(province: str, district: str) -> str:
    return f"{province_code(province)}-{slugify(district)}"


def build_station_keys(
    stations_df: pd.DataFrame,
    districts_df: pd.DataFrame,
    period: str,
    source_url: str,
) -> dict:
    """Build the deterministic, collision-free station and district key table."""
    # First build districts and count stations per (province, district).
    st_counts: Counter[tuple[str, str]] = Counter()
    for r in stations_df.itertuples(index=False):
        prov = canonical_province(r.province)
        st_counts[(prov, str(r.district).strip())] += 1

    district_records = []
    seen_district_keys: set[str] = set()
    district_lookup: dict[tuple[str, str], str] = {}
    for r in districts_df.itertuples(index=False):
        prov = canonical_province(r.province)
        pcode = PROVINCE_CODES[prov]
        dist_name = str(r.district).strip()
        dkey = make_district_key(prov, dist_name)
        if dkey in seen_district_keys:
            raise ValueError(f"duplicate district_key: {dkey}")
        seen_district_keys.add(dkey)
        district_lookup[(prov, dist_name)] = dkey
        district_records.append(
            {
                "district_key": dkey,
                "district": dist_name,
                "province": prov,
                "province_code": pcode,
                "station_count": int(st_counts.get((prov, dist_name), 0)),
                "profile_path": f"/stations/?district={dkey}",
            }
        )
    district_records.sort(key=lambda item: (item["province_code"], item["district_key"]))

    # Compute base station keys and check for any intra-province collisions.
    base_rows = []
    base_counts: Counter[str] = Counter()
    for r in stations_df.itertuples(index=False):
        prov = canonical_province(r.province)
        pcode = PROVINCE_CODES[prov]
        st_name = str(r.station).strip()
        dist_name = str(r.district).strip()
        dkey = district_lookup.get((prov, dist_name)) or make_district_key(prov, dist_name)
        bkey = make_station_key(prov, st_name)
        base_counts[bkey] += 1
        base_rows.append((prov, pcode, st_name, dist_name, dkey, bkey))

    station_records = []
    seen_station_keys: set[str] = set()
    for prov, pcode, st_name, dist_name, dkey, bkey in base_rows:
        skey = f"{bkey}-{slugify(dist_name)}" if base_counts[bkey] > 1 else bkey
        if skey in seen_station_keys:
            raise ValueError(f"duplicate station_key after disambiguation: {skey}")
        seen_station_keys.add(skey)
        station_records.append(
            {
                "station_key": skey,
                "station": st_name,
                "district": dist_name,
                "district_key": dkey,
                "province": prov,
                "province_code": pcode,
                "profile_path": f"/stations/?station={skey}",
            }
        )
    station_records.sort(key=lambda item: (item["province_code"], item["station_key"]))

    return {
        "schema_version": SCHEMA_VERSION,
        "period": str(period).strip(),
        "source_url": str(source_url).strip(),
        "province_codes": dict(PROVINCE_CODES),
        "slug_rule": SLUG_RULE,
        "station_count": len(station_records),
        "district_count": len(district_records),
        "stations": station_records,
        "districts": district_records,
    }


def generate_from_data_dir(data_dir: Path = DATA) -> dict:
    stations_df = pd.read_csv(data_dir / "stations_q2_2026_27_layers.csv")
    districts_df = pd.read_csv(data_dir / "districts_q2_2026_27_layers.csv")
    periods = sorted({str(v).strip() for v in stations_df["period"].dropna().unique()})
    sources = sorted({str(v).strip() for v in stations_df["source_url"].dropna().unique()})
    if len(periods) != 1 or len(sources) != 1:
        raise ValueError("stations layer CSV must have one unique period and source_url")
    return build_station_keys(stations_df, districts_df, periods[0], sources[0])


def write_station_keys(output_path: Path = OUTPUT_PATH, data_dir: Path = DATA) -> dict:
    doc = generate_from_data_dir(data_dir)
    output_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else OUTPUT_PATH
    doc = write_station_keys(out)
    print(f"wrote {out} ({doc['station_count']} stations, {doc['district_count']} districts)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
