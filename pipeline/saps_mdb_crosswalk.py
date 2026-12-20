"""SAPS police station to MDB municipality crosswalk (Wave 2 shared groundwork).

Usage:
  python pipeline/saps_mdb_crosswalk.py            # regenerate data/sa_geo_saps_crosswalk.json
  python pipeline/saps_mdb_crosswalk.py --check    # fail if the committed file is stale

The crosswalk follows the shared schema contract pinned in geo-ref.lock.json
(watch-directory tag geo-v1.0.0, MDB vintage 2021). It is deterministic and
offline: the municipality table and the schema are vendored byte copies under
data/geo/ and are checked against the sha256 pins in geo-ref.lock.json.

Mapping rules (conservative; never guessed):
  1. Metro rule: every station in one of the eight SAPS districts that carry a
     Category A metropolitan municipality (Buffalo City, Nelson Mandela,
     Mangaung, Ekurhuleni, Johannesburg, Tshwane, eThekwini, City of Cape Town)
     maps to that metro's mdb_code.
  2. Name rule: a station outside those districts maps to a Category B local
     municipality only when the station name, normalised, equals exactly one
     municipality name, that municipality is Category B, it is in the same
     province, and its parent district municipality matches the station's SAPS
     district through the reviewed SAPS-district table below.
  3. Everything else stays primary_mdb_code = null with
     mapping_method = "unmapped". Ports-of-entry stations are always unmapped.

No SAPS boundary geometry is used (SAPS boundary data is not redistributed),
so primary_share is null on every row and cross-boundary overlap is not
assessed; cross_boundary is false and secondary_mdb_codes is empty.

saps_station_code is the station key <province_code>-<station-slug> (lower-case
province code, NFKD ASCII lower-case slug, '&' -> 'and', non-alphanumeric runs
-> '-'), the same key used by the station-profile export and by the sister
police site, so the tables join directly.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_PATH = ROOT / "geo-ref.lock.json"
STATIONS_CSV = ROOT / "data" / "stations_q2_2026_27_layers.csv"
OUTPUT_PATH = ROOT / "data" / "sa_geo_saps_crosswalk.json"

PROVINCE_CODES = {
    "Eastern Cape": "EC",
    "Free State": "FS",
    "Gauteng": "GP",
    "KwaZulu-Natal": "KZN",
    "Limpopo": "LP",
    "Mpumalanga": "MP",
    "Northern Cape": "NC",
    "North West": "NW",
    "Western Cape": "WC",
}
PROVINCE_ENUM = ("EC", "FS", "GP", "KZN", "LP", "MP", "NC", "NW", "WC")

# SAPS district (as published in the quarterly workbook) -> Category A metro mdb_code.
METRO_DISTRICTS = {
    ("Eastern Cape", "Buffalo City District"): "BUF",
    ("Eastern Cape", "Nelson Mandela District"): "NMA",
    ("Free State", "Mangaung District"): "MAN",
    ("Gauteng", "Ekurhuleni District"): "EKU",
    ("Gauteng", "Johannesburg District"): "JHB",
    ("Gauteng", "Tshwane District"): "TSH",
    ("KwaZulu-Natal", "eThekwini District"): "ETH",
    ("Western Cape", "City of Cape Town District"): "CPT",
}

# SAPS district -> Category C district municipality mdb_code, used only to check
# that a name-matched local municipality sits in the station's own district.
DISTRICT_MUNICIPALITIES = {
    ("Eastern Cape", "Alfred Nzo District"): "DC44",
    ("Eastern Cape", "Amathole District"): "DC12",
    ("Eastern Cape", "Chris Hani District"): "DC13",
    ("Eastern Cape", "Joe Gqabi District"): "DC14",
    ("Eastern Cape", "OR Tambo District"): "DC15",
    ("Eastern Cape", "Sarah Baartman District"): "DC10",
    ("Free State", "Fezile Dabi District"): "DC20",
    ("Free State", "Lejweleputswa District"): "DC18",
    ("Free State", "Thabo Mofutsanyana District"): "DC19",
    ("Free State", "Xhariep District"): "DC16",
    ("Gauteng", "Sedibeng District"): "DC42",
    ("Gauteng", "West Rand District"): "DC48",
    ("KwaZulu-Natal", "Amajuba District"): "DC25",
    ("KwaZulu-Natal", "Harry Gwala District"): "DC43",
    ("KwaZulu-Natal", "Ilembe District"): "DC29",
    ("KwaZulu-Natal", "King Cetshwayo District"): "DC28",
    ("KwaZulu-Natal", "Ugu District"): "DC21",
    ("KwaZulu-Natal", "Umgungundlovu District"): "DC22",
    ("KwaZulu-Natal", "Umkhanyakude District"): "DC27",
    ("KwaZulu-Natal", "Umzinyathi District"): "DC24",
    ("KwaZulu-Natal", "Uthukela District"): "DC23",
    ("KwaZulu-Natal", "Zululand District"): "DC26",
    ("Limpopo", "Capricorn District"): "DC35",
    ("Limpopo", "Mopani District"): "DC33",
    ("Limpopo", "Sekhukhune District"): "DC47",
    ("Limpopo", "Vhembe District"): "DC34",
    ("Limpopo", "Waterberg District"): "DC36",
    ("Mpumalanga", "Ehlanzeni District"): "DC32",
    ("Mpumalanga", "Gert Sibande District"): "DC30",
    ("Mpumalanga", "Nkangala District"): "DC31",
    ("North West", "Bojanala District"): "DC37",
    ("North West", "Dr Kenneth Kaunda District"): "DC40",
    ("North West", "Dr Ruth Segomotsi Mompati District"): "DC39",
    ("North West", "Ngaka Modiri Molema District"): "DC38",
    ("Northern Cape", "Frances Baard District"): "DC9",
    ("Northern Cape", "John Taolo Gaetsewe District"): "DC45",
    ("Northern Cape", "Namakwa District"): "DC6",
    ("Northern Cape", "Pixley ka Seme District"): "DC7",
    ("Northern Cape", "ZF Mgcawu District"): "DC8",
    ("Western Cape", "Cape Winelands District"): "DC2",
    ("Western Cape", "Central Karoo District"): "DC5",
    ("Western Cape", "Garden Route District"): "DC4",
    ("Western Cape", "Overberg District"): "DC3",
    ("Western Cape", "West Coast District"): "DC1",
}

SOURCE_ID = "saps_q2_2026_27_station_table"
EXPECTED_STATIONS = 1174


class CrosswalkError(Exception):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_lock(root: Path = ROOT) -> dict:
    lock = json.loads((root / "geo-ref.lock.json").read_text(encoding="utf-8"))
    for key in ("tag", "commit_sha", "mdb_vintage"):
        if not lock.get(key):
            raise CrosswalkError(f"geo-ref.lock.json: missing {key}")
    if not re.fullmatch(r"[0-9a-f]{40}", lock["commit_sha"]):
        raise CrosswalkError("geo-ref.lock.json: commit_sha must be a 40-hex commit")
    return lock


def verify_pinned_files(root: Path = ROOT) -> dict:
    """Fail closed unless every vendored reference file matches its lock pin."""
    lock = load_lock(root)
    for name, meta in lock["files"].items():
        path = root / meta["vendored_path"]
        if not path.is_file():
            raise CrosswalkError(f"pinned geo reference missing: {meta['vendored_path']}")
        got = sha256_file(path)
        if got != meta["sha256"]:
            raise CrosswalkError(f"{meta['vendored_path']}: sha256 {got} does not match geo-ref.lock.json pin {meta['sha256']}")
    return lock


def slugify(name: str) -> str:
    raw = str(name).strip()
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower()
    ascii_text = ascii_text.replace("&", " and ")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not slug:
        raise CrosswalkError(f"cannot build slug from {name!r}")
    return slug


def station_key(province: str, station: str) -> str:
    return f"{PROVINCE_CODES[province].lower()}-{slugify(station)}"


def normalise_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"\(.*?\)", "", text)
    text = re.sub(r"\b(local municipality|municipality|city of|dm)\b", "", text)
    return re.sub(r"[^a-z]", "", text)


def load_municipalities(root: Path = ROOT) -> list[dict]:
    lock = verify_pinned_files(root)
    rows = json.loads((root / lock["files"]["sa_geo_municipalities.json"]["vendored_path"]).read_text(encoding="utf-8"))
    vintage = lock["mdb_vintage"]
    rows = [r for r in rows if r.get("mdb_vintage") == vintage]
    for r in rows:
        if r.get("province_code") not in PROVINCE_ENUM:
            raise CrosswalkError(f"municipality {r.get('mdb_code')}: province_code {r.get('province_code')!r} not canonical")
    return rows


def load_stations(path: Path = STATIONS_CSV) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        province = r["province"].strip()
        if province not in PROVINCE_CODES:
            raise CrosswalkError(f"unknown province {province!r}")
        out.append({"station": r["station"].strip(), "district": r["district"].strip(), "province": province})
    return out


def build_crosswalk(stations: list[dict] | None = None, municipalities: list[dict] | None = None,
                    root: Path = ROOT) -> list[dict]:
    lock = load_lock(root)
    vintage = lock["mdb_vintage"]
    municipalities = load_municipalities(root) if municipalities is None else municipalities
    stations = load_stations(root / "data" / "stations_q2_2026_27_layers.csv") if stations is None else stations
    by_code = {m["mdb_code"]: m for m in municipalities}

    for (prov, _d), code in METRO_DISTRICTS.items():
        m = by_code.get(code)
        if not m or m["category"] != "A" or m["province_code"] != PROVINCE_CODES[prov]:
            raise CrosswalkError(f"metro table: {code} is not a Category A municipality in {prov}")
    for (prov, _d), code in DISTRICT_MUNICIPALITIES.items():
        m = by_code.get(code)
        if not m or m["category"] != "C" or m["province_code"] != PROVINCE_CODES[prov]:
            raise CrosswalkError(f"district table: {code} is not a Category C municipality in {prov}")

    name_index: dict[str, list[dict]] = {}
    for m in municipalities:
        for nm in {m["name_short"], m["name_official"].split(",")[0]}:
            name_index.setdefault(normalise_name(nm), []).append(m)

    rows = []
    seen = set()
    for s in stations:
        key = station_key(s["province"], s["station"])
        if key in seen:
            raise CrosswalkError(f"duplicate station key {key}")
        seen.add(key)
        pcode = PROVINCE_CODES[s["province"]]
        district_key = (s["province"], s["district"])
        primary = None
        if "ports of entry" in s["district"].lower():
            pass
        elif district_key in METRO_DISTRICTS:
            primary = METRO_DISTRICTS[district_key]
        elif district_key in DISTRICT_MUNICIPALITIES:
            candidates = {m["mdb_code"]: m for m in name_index.get(normalise_name(s["station"]), [])}
            if len(candidates) == 1:
                m = next(iter(candidates.values()))
                if (m["category"] == "B" and m["province_code"] == pcode
                        and m.get("cat_c_code") == DISTRICT_MUNICIPALITIES[district_key]):
                    primary = m["mdb_code"]
        else:
            raise CrosswalkError(f"SAPS district not in the reviewed district tables: {s['province']} / {s['district']}")
        if primary is not None and by_code[primary]["province_code"] != pcode:
            raise CrosswalkError(f"{key}: mapped municipality province mismatch")
        rows.append({
            "saps_station_code": key,
            "saps_station_name": s["station"],
            "province_code": pcode,
            "mdb_vintage": vintage,
            "primary_mdb_code": primary,
            "primary_share": None,
            "secondary_mdb_codes": [],
            "cross_boundary": False,
            "mapping_method": "reviewed_name_match" if primary is not None else "unmapped",
            "source_id": SOURCE_ID,
        })
    rows.sort(key=lambda r: (r["province_code"], r["saps_station_code"]))
    return rows


# ------------------------------------------------------------ schema check
_TYPES = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def _check(value, schema: dict, where: str, errors: list) -> None:
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_TYPES[t](value) for t in types):
            errors.append(f"{where}: expected type {types}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} not in enum {schema['enum']}")
    if isinstance(value, str) and "minLength" in schema and len(value) < schema["minLength"]:
        errors.append(f"{where}: shorter than minLength {schema['minLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{where}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{where}: above maximum")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _check(item, schema["items"], f"{where}[{i}]", errors)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{where}: missing required {req}")
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(props))
            if extra:
                errors.append(f"{where}: additional properties {extra}")
        for k, v in value.items():
            if k in props:
                _check(v, props[k], f"{where}.{k}", errors)


def validate_schema(instance, schema: dict) -> list[str]:
    """Validate against the subset of JSON Schema 2020-12 used by the pinned crosswalk schema."""
    supported = {"$schema", "$id", "title", "description", "type", "items", "properties", "required",
                 "additionalProperties", "enum", "minLength", "minimum", "maximum"}

    def walk(s, path):
        if isinstance(s, dict):
            unknown = set(s) - supported
            if unknown and path != "schema.properties-names":
                raise CrosswalkError(f"schema uses unsupported keywords {sorted(unknown)} at {path}")
            for k, v in s.items():
                if k == "properties":
                    for pk, pv in v.items():
                        walk(pv, f"{path}.{pk}")
                elif k in ("items",):
                    walk(v, f"{path}.{k}")
    walk(schema, "schema")
    errors: list[str] = []
    _check(instance, schema, "$", errors)
    return errors


def semantic_errors(rows: list[dict], municipalities: list[dict]) -> list[str]:
    by_code = {m["mdb_code"]: m for m in municipalities}
    errors = []
    codes = [r["saps_station_code"] for r in rows]
    if len(codes) != len(set(codes)):
        errors.append("duplicate saps_station_code")
    for r in rows:
        if r["primary_mdb_code"] is None:
            if r["mapping_method"] != "unmapped":
                errors.append(f"{r['saps_station_code']}: null primary_mdb_code without mapping_method unmapped")
        else:
            if r["mapping_method"] == "unmapped":
                errors.append(f"{r['saps_station_code']}: mapped row marked unmapped")
            m = by_code.get(r["primary_mdb_code"])
            if m is None:
                errors.append(f"{r['saps_station_code']}: primary_mdb_code {r['primary_mdb_code']} not in the pinned municipality table")
            elif m["province_code"] != r["province_code"]:
                errors.append(f"{r['saps_station_code']}: municipality province differs from station province")
        for c in r["secondary_mdb_codes"]:
            if c not in by_code:
                errors.append(f"{r['saps_station_code']}: secondary code {c} not in the pinned municipality table")
    return errors


def render(rows: list[dict]) -> str:
    return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"


def check_all(root: Path = ROOT) -> tuple[list[dict], list[str]]:
    lock = verify_pinned_files(root)
    rows = build_crosswalk(root=root)
    schema = json.loads((root / lock["files"]["sa_geo_saps_crosswalk.schema.json"]["vendored_path"]).read_text(encoding="utf-8"))
    errors = validate_schema(rows, schema) + semantic_errors(rows, load_municipalities(root))
    return rows, errors


def summary(rows: list[dict]) -> dict:
    mapped = [r for r in rows if r["primary_mdb_code"] is not None]
    return {
        "stations": len(rows),
        "mapped": len(mapped),
        "unmapped": len(rows) - len(mapped),
        "mapped_to_metro": sum(1 for r in mapped if r["primary_mdb_code"] in set(METRO_DISTRICTS.values())),
        "mapped_to_local": sum(1 for r in mapped if r["primary_mdb_code"] not in set(METRO_DISTRICTS.values())),
    }


def main(argv: list[str]) -> int:
    try:
        rows, errors = check_all()
    except CrosswalkError as exc:
        print(f"FAIL crosswalk: {exc}", file=sys.stderr)
        return 1
    if len(rows) != EXPECTED_STATIONS:
        errors.append(f"expected {EXPECTED_STATIONS} stations, got {len(rows)}")
    if errors:
        for e in errors:
            print("FAIL", e)
        return 1
    text = render(rows)
    if "--check" in argv:
        if not OUTPUT_PATH.is_file() or OUTPUT_PATH.read_text(encoding="utf-8") != text:
            print("FAIL data/sa_geo_saps_crosswalk.json is missing or stale; run pipeline/saps_mdb_crosswalk.py")
            return 1
        print("PASS crosswalk up to date and valid:", json.dumps(summary(rows), sort_keys=True))
        return 0
    OUTPUT_PATH.write_text(text, encoding="utf-8")
    print("crosswalk written:", json.dumps(summary(rows), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
