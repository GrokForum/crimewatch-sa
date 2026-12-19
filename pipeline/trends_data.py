"""Build verified official payloads for /trends/ and /stations/ (RFC-022).

All counts come strictly from the verified official SAPS CSVs under data/.
Rates per 100,000 are arithmetic from official SAPS counts and the official
SAPS 2021-series provincial population table (clearly labelled as derived).
Unpublished station/district layers (gangs, political, farm) stay unavailable
and are never shown as zero.
"""
import json
from pathlib import Path

import pandas as pd

import site_content as C
import station_keys as SK

ROOT = Path(__file__).resolve().parent.parent

PERIODS = [
    {"key": "q2_2025", "label": "Jul–Sep 2025", "short": "Q2 2025/26"},
    {"key": "q2_2026", "label": "Jul–Sep 2026", "short": "Q2 2026/27"},
]

PERIOD_NOTE = (
    "Shows the two verified official quarterly periods in the ingested SAPS "
    "Q2 2026/27 workbook (Jul–Sep 2025 and Jul–Sep 2026). Future official "
    "quarterly releases slot into the same period series once ingested."
)

# High-level SAPS summary/headline categories for quick filtering in /trends/.
SUMMARY_CATEGORIES = {
    "17 Community reported serious Crime",
    "Contact crime (Crimes against the person)",
    "Contact-related Crime",
    "Property-related Crime",
    "Other serious Crime",
    "Crime detected as a result of police action",
    "Sexual offences",
    "TRIO Crime",
}


def pct_change(curr: int, prev: int):
    """Return rounded percentage change, or None when prior period is zero."""
    if prev == 0:
        return None
    return round((curr - prev) / prev * 100.0, 1)


def rate_per_100k(count: int, population: int) -> float:
    return round(count / population * 100_000.0, 1)


def _competition_ranks(items: list[tuple[str, int]]) -> dict[str, int]:
    """Standard competition ranking (1, 1, 3) descending by count."""
    ordered = sorted(items, key=lambda pair: (-pair[1], pair[0]))
    ranks: dict[str, int] = {}
    prev_val = None
    prev_rank = 0
    for idx, (key, val) in enumerate(ordered, start=1):
        if val != prev_val:
            prev_rank = idx
            prev_val = val
        ranks[key] = prev_rank
    return ranks


def trends_payload(
    long_df: pd.DataFrame,
    stations_df: pd.DataFrame,
    districts_df: pd.DataFrame,
    pop_df: pd.DataFrame,
    figures_as_of: str,
    last_updated: str,
    sk_doc: dict | None = None,
) -> dict:
    """Build the multi-period national/provincial/district category trend payload."""
    known = json.loads(
        (ROOT / "pipeline" / "expected_pdf_q2_2026_27.json").read_text(encoding="utf-8")
    )["known_district_disputed"]
    disputes = {k: [v["district_row"], v["station_rows_sum"]] for k, v in known.items()}

    # Official category list in workbook order from the National rows.
    nat_df = long_df[long_df["level"] == "National"].copy()
    categories = [str(c) for c in nat_df["category"].tolist()]
    cat_index = {c: i for i, c in enumerate(categories)}

    pop_by_prov = {str(r["province"]): int(r["population"]) for _, r in pop_df.iterrows()}
    nat_pop = sum(pop_by_prov.values())

    # National series: [q2_2025, q2_2026, diff, pct_or_null, rate_q2_2026]
    national = []
    for _, r in nat_df.iterrows():
        q25, q26 = int(r["q2_2025"]), int(r["q2_2026"])
        diff = int(r["count_diff"])
        national.append([q25, q26, diff, pct_change(q26, q25), rate_per_100k(q26, nat_pop)])

    # Provincial series keyed by province name.
    prov_df = long_df[long_df["level"] == "Province"]
    provinces = {}
    for prov_name in sorted(pop_by_prov):
        pop_val = pop_by_prov[prov_name]
        sub = prov_df[prov_df["area"] == prov_name]
        by_cat = {}
        for _, r in sub.iterrows():
            by_cat[str(r["category"])] = (
                int(r["q2_2025"]),
                int(r["q2_2026"]),
                int(r["count_diff"]),
            )
        rows = []
        for cat in categories:
            q25, q26, diff = by_cat[cat]
            rows.append([q25, q26, diff, pct_change(q26, q25), rate_per_100k(q26, pop_val)])
        provinces[prov_name] = {
            "province_code": SK.province_code(prov_name),
            "population": pop_val,
            "values": rows,
        }

    # District series (55 districts x 44 categories -> compact [q2_2025, q2_2026] list).
    dist_df = long_df[long_df["level"] == "District"]
    dist_grouped: dict[str, list[list[int]]] = {}
    for r in dist_df.itertuples(index=False):
        prov = SK.canonical_province(r.District)
        dname = str(r.area).strip()
        dkey = SK.make_district_key(prov, dname)
        if dkey not in dist_grouped:
            dist_grouped[dkey] = [[0, 0] for _ in categories]
        idx = cat_index[str(r.category)]
        dist_grouped[dkey][idx] = [int(r.q2_2025), int(r.q2_2026)]

    if sk_doc is None:
        sk_doc = SK.build_station_keys(
            stations_df,
            districts_df,
            str(stations_df["period"].iloc[0]),
            str(stations_df["source_url"].iloc[0]),
        )
    districts_out = []
    for rec in sk_doc["districts"]:
        vals = dist_grouped[rec["district_key"]]
        districts_out.append(
            {
                "k": rec["district_key"],
                "d": rec["district"],
                "p": rec["province"],
                "pc": rec["province_code"],
                "v": vals,
            }
        )

    return {
        "figures_as_of": figures_as_of,
        "last_updated": last_updated,
        "periods": PERIODS,
        "period_note": PERIOD_NOTE,
        "source": C.SOURCES["saps_q2_xlsx"][1],
        "population_source": C.SOURCES["saps_q2"][1],
        "national_population": nat_pop,
        "categories": categories,
        "summary_categories": sorted(SUMMARY_CATEGORIES),
        "national": national,
        "provinces": provinces,
        "districts": districts_out,
        "districtDisputes": disputes,
    }


def stations_payload(
    stations_df: pd.DataFrame,
    districts_df: pd.DataFrame,
    layers: list[tuple[str, str, bool]],
    no_data_label: str,
    figures_as_of: str,
    last_updated: str,
    sk_doc: dict | None = None,
) -> dict:
    """Build the station & district profile payload with ranks and deep-link keys."""
    known = json.loads(
        (ROOT / "pipeline" / "expected_pdf_q2_2026_27.json").read_text(encoding="utf-8")
    )["known_district_disputed"]
    disputes = {k: [v["district_row"], v["station_rows_sum"]] for k, v in known.items()}

    if sk_doc is None:
        sk_doc = SK.build_station_keys(
            stations_df,
            districts_df,
            str(stations_df["period"].iloc[0]),
            str(stations_df["source_url"].iloc[0]),
        )
    avail = [k for k, _, ok in layers if ok]

    st_by_pair = {}
    for r in stations_df.itertuples(index=False):
        st_by_pair[(str(r.province).strip(), str(r.station).strip(), str(r.district).strip())] = r
    dist_by_pair = {}
    for r in districts_df.itertuples(index=False):
        dist_by_pair[(str(r.province).strip(), str(r.district).strip())] = r

    # Build district rows + compute national & provincial ranks per layer.
    dist_vals_by_key: dict[str, dict[str, list[int]]] = {}
    dist_meta_by_key: dict[str, dict] = {}
    for rec in sk_doc["districts"]:
        row = dist_by_pair[(rec["province"], rec["district"])]
        dk = rec["district_key"]
        dist_vals_by_key[dk] = {k: [int(getattr(row, k)), int(getattr(row, f"{k}_q2_2025"))] for k in avail}
        dist_meta_by_key[dk] = rec

    dist_nat_ranks = {
        k: _competition_ranks([(dk, dist_vals_by_key[dk][k][0]) for dk in dist_vals_by_key])
        for k in avail
    }
    dist_prov_ranks: dict[str, dict[str, int]] = {k: {} for k in avail}
    for prov in SK.PROVINCE_CODES:
        prov_dks = [dk for dk, m in dist_meta_by_key.items() if m["province"] == prov]
        for k in avail:
            dist_prov_ranks[k].update(
                _competition_ranks([(dk, dist_vals_by_key[dk][k][0]) for dk in prov_dks])
            )

    districts_out = []
    for rec in sk_doc["districts"]:
        dk = rec["district_key"]
        districts_out.append(
            {
                "k": dk,
                "d": rec["district"],
                "p": rec["province"],
                "pc": rec["province_code"],
                "sc": rec["station_count"],
                "v": dist_vals_by_key[dk],
                "r": {k: [dist_nat_ranks[k][dk], dist_prov_ranks[k][dk]] for k in avail},
            }
        )

    # Build station rows + compute national, provincial & district ranks per layer.
    st_vals_by_key: dict[str, dict[str, list[int]]] = {}
    st_meta_by_key: dict[str, dict] = {}
    for rec in sk_doc["stations"]:
        row = st_by_pair[(rec["province"], rec["station"], rec["district"])]
        sk = rec["station_key"]
        st_vals_by_key[sk] = {k: [int(getattr(row, k)), int(getattr(row, f"{k}_q2_2025"))] for k in avail}
        st_meta_by_key[sk] = rec

    st_nat_ranks = {
        k: _competition_ranks([(sk, st_vals_by_key[sk][k][0]) for sk in st_vals_by_key])
        for k in avail
    }
    st_prov_ranks: dict[str, dict[str, int]] = {k: {} for k in avail}
    for prov in SK.PROVINCE_CODES:
        prov_sks = [sk for sk, m in st_meta_by_key.items() if m["province"] == prov]
        for k in avail:
            st_prov_ranks[k].update(
                _competition_ranks([(sk, st_vals_by_key[sk][k][0]) for sk in prov_sks])
            )
    st_dist_ranks: dict[str, dict[str, int]] = {k: {} for k in avail}
    for dk in dist_meta_by_key:
        dist_sks = [sk for sk, m in st_meta_by_key.items() if m["district_key"] == dk]
        for k in avail:
            st_dist_ranks[k].update(
                _competition_ranks([(sk, st_vals_by_key[sk][k][0]) for sk in dist_sks])
            )

    stations_out = []
    for rec in sk_doc["stations"]:
        sk = rec["station_key"]
        stations_out.append(
            {
                "k": sk,
                "s": rec["station"],
                "d": rec["district"],
                "dk": rec["district_key"],
                "p": rec["province"],
                "pc": rec["province_code"],
                "v": st_vals_by_key[sk],
                "r": {
                    k: [st_nat_ranks[k][sk], st_prov_ranks[k][sk], st_dist_ranks[k][sk]]
                    for k in avail
                },
            }
        )

    return {
        "figures_as_of": figures_as_of,
        "last_updated": last_updated,
        "periods": PERIODS,
        "source": C.SOURCES["saps_q2_xlsx"][1],
        "layers": [{"key": k, "label": lab, "available": ok} for k, lab, ok in layers],
        "noData": no_data_label,
        "districtDisputes": disputes,
        "districts": districts_out,
        "stations": stations_out,
    }
