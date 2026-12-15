"""Load and validate the freshness-stamped non-daily page data (RFC-012).

Files:
  data/high_profile.json  High-profile crimes (/high-profile/), by crime type,
                          plus where reported cases end up.
  data/media_gap.json     Media vs official (/media-gap/): dated observation
                          windows and the misreported-statistic block.
  data/manifest.json      `quarterly_release_check` records the last check for
                          a new SAPS quarter (/ and /heat-map/). It never
                          retargets the workbook pin.
  pipeline/site_content.py  METHOD_LAST_REVIEWED and METHOD_FINGERPRINT for
                          /method/.

Fail closed: a missing or malformed file, a missing, inverted or future freshness
date, a fact label other than the five, a source that is not https:// or whose
host is not on the reviewed list, a method text or source-register change
without a new last_reviewed date and fingerprint, or wording that breaches the
privacy rule (minor ages, school grades, personal-information patterns,
named children, home addresses, family members or organised-crime figures)
stops the build and the site gate.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from html import escape as e
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import minor_guard
import redaction_guard
import site_content as C
import sweeps as sw

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HIGH_PROFILE_PATH = DATA / "high_profile.json"
MEDIA_GAP_PATH = DATA / "media_gap.json"
MANIFEST_PATH = DATA / "manifest.json"

SCHEMA_VERSION = 1
# MediaWatch SA driver names used as coverage-pattern observations, plus
# "not assessed" where an observation names no driver.
DRIVERS = ("omission", "framing", "none fired", "not assessed")

HIGH_PROFILE_KEYS = {"version", "last_checked", "last_updated", "sections", "outcomes"}
SECTION_KEYS = {"id", "type", "entries"}
ENTRY_KEYS = {"id", "label", "text", "sources"}
OUTCOMES_KEYS = {"id", "title", "label", "intro", "rows", "sources"}
OUTCOME_ROW_KEYS = {"id", "crime", "charges", "detection", "saps_conviction", "npa_conviction"}
MEDIA_GAP_KEYS = {"version", "last_checked", "last_updated", "observations", "factual_errors"}
OBSERVATION_KEYS = {"id", "period_start", "period_end", "period_label", "intro", "rows"}
GAP_ROW_KEYS = {"id", "crime_type", "label", "official", "emphasis", "driver", "sources"}
FACTUAL_ERRORS_KEYS = {"official", "items"}
FE_ITEM_KEYS = {"id", "text", "sources"}
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,80}")
QUARTERLY_KEYS = {"note", "last_checked", "pinned_period", "workbook_url", "newer_quarter_seen"}


class FreshError(Exception):
    pass


# ---------------------------------------------------------------- dates
SAST = ZoneInfo("Africa/Johannesburg")


def current_sast_date() -> date:
    """Calendar date in Africa/Johannesburg. Tests may replace this."""
    return datetime.now(SAST).date()


def today_sast(today: date | None = None) -> date:
    """Return `today` if given, otherwise the current date in SAST."""
    return today if today is not None else current_sast_date()


def parse_date(value) -> date | None:
    """Return a date for a strict YYYY-MM-DD string, else None."""
    if not isinstance(value, str) or not sw.DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def format_date(value: str) -> str:
    d = parse_date(value)
    if d is None:
        raise FreshError(f"not a YYYY-MM-DD date: {value!r}")
    return f"{d.day} {d.strftime('%B %Y')} (SAST)"


def check_freshness(name: str, doc: dict, today: date | None = None) -> list[str]:
    fails = []
    checked = parse_date(doc.get("last_checked"))
    updated = parse_date(doc.get("last_updated"))
    if checked is None:
        fails.append(f"{name}: last_checked missing or not a YYYY-MM-DD date")
    if updated is None:
        fails.append(f"{name}: last_updated missing or not a YYYY-MM-DD date")
    if checked and updated and checked < updated:
        fails.append(f"{name}: last_checked is before last_updated (inverted freshness dates)")
    cap = today_sast(today)
    if checked and checked > cap:
        fails.append(
            f"{name}: last_checked is in the future (after today in Africa/Johannesburg)"
        )
    if updated and updated > cap:
        fails.append(
            f"{name}: last_updated is in the future (after today in Africa/Johannesburg)"
        )
    return fails


# ---------------------------------------------------------------- sources
def reviewed_hosts() -> set[str]:
    return sw._source_hosts()


def check_source(where: str, src, hosts: set[str], reviewed_urls: set[str]) -> list[str]:
    """A source is a register id, or a title and a fetched https:// URL on a reviewed host."""
    if not isinstance(src, dict):
        return [f"{where}: source must be an object"]
    if "id" in src:
        if set(src) != {"id"}:
            return [f"{where}: a register source carries only its id"]
        if src["id"] not in C.SOURCES:
            return [f"{where}: unknown source id {src['id']!r}"]
        return []
    if set(src) != {"title", "url"}:
        return [f"{where}: source must have exactly a title and a url, or a register id"]
    title, url = src.get("title"), src.get("url")
    fails = []
    if not isinstance(title, str) or not title.strip():
        fails.append(f"{where}: source title missing")
    if not isinstance(url, str) or not url.startswith("https://"):
        return fails + [f"{where}: source URL must be https: {url!r}"]
    host = (urlparse(url).hostname or "").lower()
    if not host or host not in hosts:
        fails.append(f"{where}: source host is not on the reviewed list: {url}")
    elif host in sw.X_HOSTS and url not in reviewed_urls:
        fails.append(f"{where}: X links must already be a reviewed daily-sweep citation: {url}")
    return fails


def resolve_source(src: dict) -> tuple[str, str]:
    if "id" in src:
        title, url, _kind = C.SOURCES[src["id"]]
        return title, url
    return src["title"], src["url"]


def check_sources(where: str, sources, hosts, reviewed_urls) -> list[str]:
    if not isinstance(sources, list) or not sources:
        return [f"{where}: every fact needs a reference (sources is empty)"]
    fails = []
    for i, src in enumerate(sources):
        fails.extend(check_source(f"{where}/source{i}", src, hosts, reviewed_urls))
    return fails


def source_urls(doc: dict) -> set[str]:
    """Every https URL the page built from doc will link to."""
    urls = set()

    def walk(node):
        if isinstance(node, dict):
            if "sources" in node and isinstance(node["sources"], list):
                for src in node["sources"]:
                    if isinstance(src, dict):
                        if src.get("id") in C.SOURCES:
                            urls.add(C.SOURCES[src["id"]][1])
                        elif isinstance(src.get("url"), str):
                            urls.add(src["url"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return urls


# ---------------------------------------------------------------- wording
def scan_display(where: str, *parts) -> list[str]:
    """Privacy checks on display text we wrote (not on source URLs)."""
    texts = [p for p in parts if isinstance(p, str) and p]
    fails = list(minor_guard.scan_our_wording(where, *texts))
    fails.extend(redaction_guard.scan_redactions(where, *texts))
    fails.extend(sw._scan_text(where, " ".join(texts)))
    return fails


def _str_field(where: str, obj: dict, key: str) -> list[str]:
    v = obj.get(key)
    if not isinstance(v, str) or not v.strip():
        return [f"{where}: {key} missing or empty"]
    return []


def _label(where: str, value) -> list[str]:
    if value not in C.LABELS:
        return [f"{where}: fact label {value!r} is not one of {C.LABELS}"]
    return []


def _keys(where: str, obj, expected: set) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where}: must be an object"]
    if set(obj) != expected:
        return [f"{where}: keys differ from the reviewed schema: {sorted(set(obj) ^ expected)}"]
    return []


def _ids(where: str, ids: list) -> list[str]:
    fails = []
    seen = set()
    for ident in ids:
        if not isinstance(ident, str) or not ID_RE.fullmatch(ident):
            fails.append(f"{where}: id {ident!r} missing or not a lower-case slug")
            continue
        if ident in seen:
            fails.append(f"{where}: duplicate id {ident}")
        seen.add(ident)
    return fails


# ---------------------------------------------------------------- schema checks
def validate_high_profile(doc, hosts=None, reviewed_urls=None, today: date | None = None) -> list[str]:
    name = "high_profile.json"
    hosts = reviewed_hosts() if hosts is None else hosts
    reviewed_urls = set() if reviewed_urls is None else reviewed_urls
    fails = _keys(name, doc, HIGH_PROFILE_KEYS)
    if fails:
        return fails
    if doc["version"] != SCHEMA_VERSION:
        fails.append(f"{name}: version must be {SCHEMA_VERSION}")
    fails.extend(check_freshness(name, doc, today=today))
    sections = doc["sections"]
    if not isinstance(sections, list) or not sections:
        return fails + [f"{name}: sections missing or empty"]
    all_ids = []
    for s_i, sec in enumerate(sections):
        where = f"{name}/sections[{s_i}]"
        kf = _keys(where, sec, SECTION_KEYS)
        if kf:
            fails.extend(kf)
            continue
        all_ids.append(sec["id"])
        where = f"{name}/{sec['id']}"
        fails.extend(_str_field(where, sec, "type"))
        fails.extend(scan_display(where, sec.get("type")))
        entries = sec["entries"]
        if not isinstance(entries, list) or not entries:
            fails.append(f"{where}: entries missing or empty")
            continue
        for e_i, ent in enumerate(entries):
            ewhere = f"{where}/entries[{e_i}]"
            kf = _keys(ewhere, ent, ENTRY_KEYS)
            if kf:
                fails.extend(kf)
                continue
            all_ids.append(ent["id"])
            ewhere = f"{where}/{ent['id']}"
            fails.extend(_label(ewhere, ent["label"]))
            fails.extend(_str_field(ewhere, ent, "text"))
            fails.extend(check_sources(ewhere, ent["sources"], hosts, reviewed_urls))
            fails.extend(scan_display(ewhere, ent.get("text"), *_titles(ent["sources"])))
    out = doc["outcomes"]
    owhere = f"{name}/outcomes"
    kf = _keys(owhere, out, OUTCOMES_KEYS)
    if kf:
        fails.extend(kf)
    else:
        all_ids.append(out["id"])
        fails.extend(_label(owhere, out["label"]))
        for key in ("title", "intro"):
            fails.extend(_str_field(owhere, out, key))
        fails.extend(check_sources(owhere, out["sources"], hosts, reviewed_urls))
        rows = out["rows"]
        if not isinstance(rows, list) or not rows:
            fails.append(f"{owhere}: rows missing or empty")
            rows = []
        for r_i, row in enumerate(rows):
            rwhere = f"{owhere}/rows[{r_i}]"
            kf = _keys(rwhere, row, OUTCOME_ROW_KEYS)
            if kf:
                fails.extend(kf)
                continue
            all_ids.append(row["id"])
            for key in OUTCOME_ROW_KEYS - {"id"}:
                fails.extend(_str_field(rwhere, row, key))
            fails.extend(scan_display(rwhere, *(row[k] for k in sorted(OUTCOME_ROW_KEYS - {"id"}))))
        fails.extend(scan_display(owhere, out.get("title"), out.get("intro"), *_titles(out["sources"])))
    fails.extend(_ids(name, all_ids))
    return fails


def validate_media_gap(doc, hosts=None, reviewed_urls=None, today: date | None = None) -> list[str]:
    name = "media_gap.json"
    hosts = reviewed_hosts() if hosts is None else hosts
    reviewed_urls = set() if reviewed_urls is None else reviewed_urls
    fails = _keys(name, doc, MEDIA_GAP_KEYS)
    if fails:
        return fails
    if doc["version"] != SCHEMA_VERSION:
        fails.append(f"{name}: version must be {SCHEMA_VERSION}")
    fails.extend(check_freshness(name, doc, today=today))
    last_checked = parse_date(doc.get("last_checked"))
    observations = doc["observations"]
    if not isinstance(observations, list) or not observations:
        return fails + [f"{name}: observations missing or empty"]
    all_ids = []
    for o_i, obs in enumerate(observations):
        where = f"{name}/observations[{o_i}]"
        kf = _keys(where, obs, OBSERVATION_KEYS)
        if kf:
            fails.extend(kf)
            continue
        all_ids.append(obs["id"])
        where = f"{name}/{obs['id']}"
        start, end = parse_date(obs["period_start"]), parse_date(obs["period_end"])
        if start is None or end is None:
            fails.append(f"{where}: period_start and period_end must be YYYY-MM-DD dates")
        elif start > end:
            fails.append(f"{where}: period_start is after period_end")
        elif last_checked and end > last_checked:
            fails.append(f"{where}: observation window ends after last_checked")
        for key in ("period_label", "intro"):
            fails.extend(_str_field(where, obs, key))
        fails.extend(scan_display(where, obs.get("period_label"), obs.get("intro")))
        rows = obs["rows"]
        if not isinstance(rows, list) or not rows:
            fails.append(f"{where}: rows missing or empty")
            continue
        for r_i, row in enumerate(rows):
            rwhere = f"{where}/rows[{r_i}]"
            kf = _keys(rwhere, row, GAP_ROW_KEYS)
            if kf:
                fails.extend(kf)
                continue
            all_ids.append(row["id"])
            rwhere = f"{where}/{row['id']}"
            fails.extend(_label(rwhere, row["label"]))
            for key in ("crime_type", "official", "emphasis"):
                fails.extend(_str_field(rwhere, row, key))
            if row["driver"] not in DRIVERS:
                fails.append(f"{rwhere}: driver {row['driver']!r} is not one of {DRIVERS}")
            fails.extend(check_sources(rwhere, row["sources"], hosts, reviewed_urls))
            fails.extend(scan_display(rwhere, row.get("crime_type"), row.get("official"),
                                      row.get("emphasis"), *_titles(row["sources"])))
    # Observation windows are shown newest first; keep their periods distinct.
    periods = [(o.get("period_start"), o.get("period_end")) for o in observations if isinstance(o, dict)]
    if len(periods) != len(set(periods)):
        fails.append(f"{name}: two observations share the same window")
    fe = doc["factual_errors"]
    fwhere = f"{name}/factual_errors"
    kf = _keys(fwhere, fe, FACTUAL_ERRORS_KEYS)
    if kf:
        fails.extend(kf)
    else:
        off = fe["official"]
        kf = _keys(f"{fwhere}/official", off, ENTRY_KEYS)
        if kf:
            fails.extend(kf)
        else:
            all_ids.append(off["id"])
            fails.extend(_label(f"{fwhere}/official", off["label"]))
            fails.extend(_str_field(f"{fwhere}/official", off, "text"))
            fails.extend(check_sources(f"{fwhere}/official", off["sources"], hosts, reviewed_urls))
            fails.extend(scan_display(f"{fwhere}/official", off.get("text"), *_titles(off["sources"])))
        items = fe["items"]
        if not isinstance(items, list) or not items:
            fails.append(f"{fwhere}: items missing or empty")
            items = []
        for i_i, item in enumerate(items):
            iwhere = f"{fwhere}/items[{i_i}]"
            kf = _keys(iwhere, item, FE_ITEM_KEYS)
            if kf:
                fails.extend(kf)
                continue
            all_ids.append(item["id"])
            fails.extend(_str_field(iwhere, item, "text"))
            fails.extend(check_sources(iwhere, item["sources"], hosts, reviewed_urls))
            fails.extend(scan_display(iwhere, item.get("text"), *_titles(item["sources"])))
    fails.extend(_ids(name, all_ids))
    return fails


def _titles(sources) -> list[str]:
    if not isinstance(sources, list):
        return []
    return [s.get("title") for s in sources if isinstance(s, dict) and isinstance(s.get("title"), str)]


# ---------------------------------------------------------------- loaders
def _read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FreshError(f"page data file not found: {Path(path).name}") from None
    except ValueError as exc:
        raise FreshError(f"{Path(path).name} is not valid JSON: {exc}") from None


def _reviewed_citations() -> set[str]:
    return sw.citation_urls(sw.load())


def load_high_profile(path: Path | None = None, reviewed_urls=None, today: date | None = None) -> dict:
    doc = _read_json(HIGH_PROFILE_PATH if path is None else path)
    urls = _reviewed_citations() if reviewed_urls is None else reviewed_urls
    fails = validate_high_profile(doc, reviewed_urls=urls, today=today)
    if fails:
        raise FreshError("high_profile.json failed checks:\n" + "\n".join(fails))
    return doc


def load_media_gap(path: Path | None = None, reviewed_urls=None, today: date | None = None) -> dict:
    doc = _read_json(MEDIA_GAP_PATH if path is None else path)
    urls = _reviewed_citations() if reviewed_urls is None else reviewed_urls
    fails = validate_media_gap(doc, reviewed_urls=urls, today=today)
    if fails:
        raise FreshError("media_gap.json failed checks:\n" + "\n".join(fails))
    # Newest observation window first; never present a closed window as live.
    doc = dict(doc)
    doc["observations"] = sorted(doc["observations"], key=lambda o: (o["period_end"], o["period_start"]), reverse=True)
    return doc


# ---------------------------------------------------------------- quarterly SAPS check
def validate_quarterly_check(manifest: dict, figures_period: str, today: date | None = None) -> list[str]:
    name = "manifest.json quarterly_release_check"
    q = manifest.get("quarterly_release_check") if isinstance(manifest, dict) else None
    fails = _keys(name, q, QUARTERLY_KEYS)
    if fails:
        return fails
    if not isinstance(q["note"], str) or not q["note"].strip():
        fails.append(f"{name}: note missing")
    checked = parse_date(q["last_checked"])
    if checked is None:
        fails.append(f"{name}: last_checked missing or not a YYYY-MM-DD date")
    elif checked > today_sast(today):
        fails.append(
            f"{name}: last_checked is in the future (after today in Africa/Johannesburg)"
        )
    workbook = manifest.get("workbook") or {}
    if q["workbook_url"] != workbook.get("url"):
        fails.append(f"{name}: workbook_url does not match the pinned workbook (a check never retargets the pin)")
    if q["pinned_period"] != figures_period:
        fails.append(f"{name}: pinned_period {q['pinned_period']!r} does not match the official layer period {figures_period!r}")
    seen = q["newer_quarter_seen"]
    if seen is not None and (not isinstance(seen, str) or not seen.strip()):
        fails.append(f"{name}: newer_quarter_seen must be null or a short description")
    if isinstance(seen, str):
        fails.extend(scan_display(name, seen))
    return fails


def load_quarterly_check(figures_period: str, path: Path | None = None, today: date | None = None) -> dict:
    manifest = _read_json(MANIFEST_PATH if path is None else path)
    fails = validate_quarterly_check(manifest, figures_period, today=today)
    if fails:
        raise FreshError("\n".join(fails))
    return manifest["quarterly_release_check"]


# ---------------------------------------------------------------- method fingerprint
def method_material() -> dict:
    """The methodology text and source register covered by the /method/ fingerprint."""
    return {
        "last_reviewed": getattr(C, "METHOD_LAST_REVIEWED", None),
        "labels": list(C.LABELS),
        "rules": list(C.METHOD_RULES),
        "privacy": list(C.METHOD_POPIA),
        "privacy_rules": list(getattr(C, "PRIVACY_RULES", [])),
        "checks": list(C.CHECKS_TEXT),
        "gaps": list(C.GAPS_OPEN),
        "sources": {k: list(v) for k, v in C.SOURCES.items()},
    }


def method_fingerprint(material: dict | None = None) -> str:
    material = method_material() if material is None else material
    blob = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def method_fails(today: date | None = None) -> list[str]:
    fails = []
    reviewed = getattr(C, "METHOD_LAST_REVIEWED", None)
    reviewed_date = parse_date(reviewed)
    if reviewed_date is None:
        fails.append("method: METHOD_LAST_REVIEWED missing or not a YYYY-MM-DD date")
    elif reviewed_date > today_sast(today):
        fails.append(
            "method: METHOD_LAST_REVIEWED is in the future (after today in Africa/Johannesburg)"
        )
    stored = getattr(C, "METHOD_FINGERPRINT", None)
    if not isinstance(stored, str) or len(stored) != 64:
        fails.append("method: METHOD_FINGERPRINT missing or malformed")
    elif stored != method_fingerprint():
        fails.append(
            "method: methodology text or source register changed without a new "
            "METHOD_LAST_REVIEWED and METHOD_FINGERPRINT (fingerprint mismatch)"
        )
    return fails


def assert_method_fresh() -> None:
    fails = method_fails()
    if fails:
        raise FreshError("\n".join(fails))


def entry_ids(doc: dict) -> list[str]:
    """Every entry, row and section id in a page data file (for the no-silent-drop check)."""
    ids = []

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and ({"sources", "rows", "entries", "crime"} & set(node)):
                ids.append(node["id"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return ids


# ---------------------------------------------------------------- stamps
FRESHNESS_NOTE_TEXT = (
    "SAPS figures on this page update each quarter, when SAPS publishes them. "
    "Crimes reported in the media are collected every weekday in Daily sweeps."
)
DAILY_SWEEPS_HREF = "/daily-sweeps/"
DAILY_SWEEPS_LABEL = "Daily sweeps"


def freshness_note_markup() -> str:
    """Explanatory line under Last checked / Last updated on two pages (RFC-019)."""
    return (
        '<p class="freshness-note">SAPS figures on this page update each quarter, '
        'when SAPS publishes them. Crimes reported in the media are collected '
        'every weekday in '
        f'<a href="{e(DAILY_SWEEPS_HREF)}">{e(DAILY_SWEEPS_LABEL)}</a>.</p>'
    )


def stamp_checked_updated(doc: dict) -> str:
    return (f"Last checked {format_date(doc['last_checked'])}. "
            f"Last updated {format_date(doc['last_updated'])}.")


def stamp_reviewed(value: str) -> str:
    return f"Last reviewed {format_date(value)}."


def stamp_quarterly(q: dict) -> str:
    text = f"SAPS quarterly release last checked {format_date(q['last_checked'])}."
    if q.get("newer_quarter_seen"):
        text += (" A newer official quarter has been seen; the figures stay on the pinned "
                 "quarter until a dedicated reviewed change updates the pin.")
    return text


if __name__ == "__main__":
    # Print the method fingerprint for a dedicated reviewed method change.
    print(method_fingerprint())
