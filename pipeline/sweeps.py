"""Load and validate the publishable daily-sweep catalog (data/sweeps.json).

Fail closed: a missing file, a schema error, a fact without a reference, a
private or unpublished handle named on our page, wording that names a child,
a home address, a family member or an organised-crime figure (RFC-012), or a
disclaimer typo stops the site build.

Privacy rule for wording and link text (owner rules of 30 November, 2 December
and 10 December 2026, and the owner's decision of 15 December 2026 to keep the
10 December public-figure exemption; RFC-021): everyone who is accused,
arrested or granted bail is shown only by initials or a description, unless
they are a public figure such as a politician or an official; copied source
headlines that name an accused politician or official stay as published, while
junior police officers are not public figures and stay initials or description
only. Convicted people may be named unless that could identify a child victim.
Child victims, including children who died, are never named. Source links are
always kept and never dropped; where an item is about a private person, an
accused person, a child or a child who has died, our link text is the outlet
and a date only (source_link_text). The rules are applied through editorial
review and independent privacy review, with automated checks for children's
details, addresses, family members and places.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import site_content as C
from popia_gate import EMAIL_RE, ID_RE, PHONE_RE
import internal_names
import minor_guard
import place_guard
import redaction_guard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = ROOT / "data" / "sweeps.json"

DISCLAIMER = (
    "We may link to an external site that itself publishes personal information. We do not control other sites. If a link on this site leads to personal information that should not be public, tell us at privacy@grokforum.site and we will review the link."
)

# Empty days (no cited items) must use this wording. It does not name an
# incident, a town, or internal working files.
LEAN_EMPTY_SUMMARY = (
    "No new official or news item with a fetched source was added on this lean morning run."
)

# Public catalog text must not point at internal working material.
# Target private-Hub phrases, not a bare "hub" (so "community hub" and
# "the hub of the community" are allowed).
# Official uses of "internal affairs" / "internal investigation" are left alone.
_INTERNAL_OK_RE = re.compile(r"(?i)\binternal\s+(?:affairs|investigation)s?\b")
PROCESS_RE = re.compile(
    r"(?ix)"
    r"\bnotes\b"
    r"|\binternal\b"
    r"|\boperational\s+notes?\b"
    r"|\bnoted\s+on\s+the\s+(?:private\s+)?hub\b"
    r"|\bthe\s+notes\b"
    r"|\bthe\s+hub\b(?!\s+of\b)"
    r"|\bprivate\s+hub\b"
    r"|\bprivate\s+draft\s+page\b"
)

# Exact-age and school-grade checks live in minor_guard. Re-exported so existing
# catalog tests can keep calling sweeps.has_minor_age.
has_minor_age = minor_guard.has_minor_age
scan_our_wording = minor_guard.scan_our_wording

# Handles known to be protected: they may be named in a public-figure or
# media role, but their X post links are refused. Grow this set only from
# evidence already in the repo (RFC-005 records @wicks_jeff as protected).
KNOWN_PROTECTED_HANDLES = frozenset({"wicks_jeff"})

# Capitalised tokens in a day summary that do not need a matching sourced item.
_SUMMARY_FRAMING = frozenset({
    "day", "day-one", "edition", "november", "december", "january", "february",
    "march", "april", "may", "june", "july", "august", "september", "october",
    "sast", "saps", "npa", "ipid", "pmg", "q1", "q2", "q3", "q4",
    "official", "media", "civil", "society", "pulse", "incidents", "figures",
    "quarterly", "sources", "headline", "africa", "south",
})
_SUMMARY_TOKEN_RE = re.compile(r"\b[A-Z][A-Za-z0-9-]*\b")
_PLACE_PREP_RE = re.compile(
    r"(?i)\b(?:in|at|near|outside)\s+([A-Za-z][A-Za-z'-]*)"
)
_PLACE_STOP = frozenset({
    "the", "a", "an", "and", "or", "of", "for", "with", "on", "to", "from",
    "was", "were", "also", "reported", "added", "this", "that", "their",
    "his", "her", "its", "our", "official", "media", "civil", "society",
    "sources", "source", "headline", "figures", "figure",
    "custody", "hospital", "court", "connection", "which",
})

PUBLISHABLE_ROLES = frozenset({"official", "police", "media", "public-figure"})
ITEM_KINDS = frozenset({"news", "official", "civil-society", "x-pulse"})
HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
DATE_RE = re.compile(r"^20[0-9]{2}-[01][0-9]-[0-3][0-9]$")
# Built from parts so this file does not itself contain a local path.
PATH_RE = re.compile(
    "(?:" + "|".join([r"/work" + r"space\b", r"/ho" + r"me/", r"/cur" + r"sor/", r"/t" + r"mp/", r"/Us" + r"ers/"]) + ")"
)
X_HOSTS = frozenset({"x.com", "www.x.com", "twitter.com", "www.twitter.com"})

# Extra official and major news hosts seen in fetched sweep citations, on top
# of whatever is already in site_content.SOURCES.
EXTRA_SWEEP_HOSTS = frozenset({
    "citizen.co.za",
    "www.citizen.co.za",
    "news24.com",
    "www.news24.com",
    "timeslive.co.za",
    "www.timeslive.co.za",
    "sabcnews.com",
    "www.sabcnews.com",
    "sanews.gov.za",
    "www.sanews.gov.za",
    "mg.co.za",
    "www.mg.co.za",
    "x.com",
    "www.x.com",
    "twitter.com",
    "www.twitter.com",
    "parliament.gov.za",
    "www.parliament.gov.za",
})


class SweepError(Exception):
    pass


def _source_hosts() -> set[str]:
    hosts = set(EXTRA_SWEEP_HOSTS)
    for _title, url, _kind in C.SOURCES.values():
        host = urlparse(url).hostname
        if host:
            hosts.add(host.lower())
    return hosts


def _scan_text(label: str, text: str) -> list[str]:
    fails = []
    if ID_RE.search(text):
        fails.append(f"{label}: identity-number pattern")
    if PHONE_RE.search(text):
        fails.append(f"{label}: phone pattern")
    if EMAIL_RE.search(text):
        fails.append(f"{label}: email pattern")
    if PATH_RE.search(text):
        fails.append(f"{label}: local file-system path")
    cleaned = _INTERNAL_OK_RE.sub(" ", text)
    if PROCESS_RE.search(cleaned):
        fails.append(f"{label}: operational wording is not for the public catalog")
    return fails


def _scan_our_wording(label: str, *parts: str) -> list[str]:
    """Age, grade, redaction and process checks on text we wrote, not on external source URLs."""
    fails = list(scan_our_wording(label, *parts))
    # RFC-012 privacy rule: children, home addresses, family members and
    # organised-crime figures stay unnamed on /daily-sweeps/ as on the other pages.
    fails.extend(redaction_guard.scan_redactions(label, *parts))
    joined = " ".join(p for p in parts if p)
    fails.extend(_scan_text(label, joined))
    return fails


def _check_x_url(
    url: str, allowed_handles: set[str], protected_handles: set[str]
) -> str | None:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if host not in X_HOSTS:
        return None
    segs = [s for s in parts.path.split("/") if s]
    if not segs:
        return f"X URL has no handle: {url}"
    handle = segs[0]
    if handle.lower() in {"i", "intent", "hashtag", "search", "explore"}:
        return f"X URL is not a profile or status link: {url}"
    if not HANDLE_RE.fullmatch(handle):
        return f"X URL handle is not valid: {url}"
    if handle.casefold() not in {h.casefold() for h in allowed_handles}:
        return f"X URL is not a publishable handle on this item: {url}"
    if handle.casefold() in {h.casefold() for h in protected_handles}:
        return f"protected-post links are refused: {url}"
    if len(segs) == 1:
        return None
    if len(segs) >= 2 and segs[1] == "status" and len(segs) >= 3 and segs[2].isdigit():
        return None
    return f"X URL is not a profile or status link: {url}"


def _check_source_url(
    url: str, allowed_handles: set[str], hosts: set[str], protected_handles: set[str]
) -> list[str]:
    fails = []
    if not isinstance(url, str) or not url.startswith("https://"):
        return [f"source URL must be https: {url!r}"]
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if not host or host not in hosts:
        fails.append(f"source host is not on the reviewed list: {url}")
        return fails
    xfail = _check_x_url(url, allowed_handles, protected_handles)
    if xfail:
        fails.append(xfail)
    return fails


def _check_item(day: str, item: dict, hosts: set[str], place_allow: list | None = None,
                place_vocab: set | None = None) -> list[str]:
    fails = []
    ident = item.get("id") or "?"
    label = f"{day}/{ident}"
    if not ident or not isinstance(ident, str):
        fails.append(f"{day}: item missing id")
    kind = item.get("kind")
    if kind not in ITEM_KINDS:
        fails.append(f"{label}: kind must be one of {sorted(ITEM_KINDS)}")
    title = item.get("title")
    summary = item.get("summary")
    if not title or not isinstance(title, str):
        fails.append(f"{label}: missing title")
    if not summary or not isinstance(summary, str):
        fails.append(f"{label}: missing summary")
    fact = item.get("label")
    if fact is not None and fact not in C.LABELS:
        fails.append(f"{label}: fact label {fact!r} is not one of {C.LABELS}")
    handles = item.get("handles") or []
    if not isinstance(handles, list):
        fails.append(f"{label}: handles must be a list")
        handles = []
    allowed_handles = set()
    protected_handles = set()
    for h in handles:
        if not isinstance(h, dict):
            fails.append(f"{label}: handle entry must be an object")
            continue
        handle = h.get("handle") or ""
        role = h.get("role")
        display = h.get("display") or f"@{handle}"
        if not HANDLE_RE.fullmatch(str(handle)):
            fails.append(f"{label}: handle {handle!r} is not valid")
            continue
        if role not in PUBLISHABLE_ROLES:
            fails.append(
                f"{label}: handle @{handle} role {role!r} is not publishable "
                f"(official, police, media or public-figure)"
            )
            continue
        if display not in (f"@{handle}", handle, f"@{handle}".casefold()):
            # display may only be the handle, with or without @
            if str(display).lstrip("@").casefold() != handle.casefold():
                fails.append(f"{label}: display {display!r} does not match handle {handle}")
        if "protected" in h and h.get("protected") not in (True, False):
            fails.append(f"{label}: handle @{handle} protected must be a boolean")
        allowed_handles.add(handle)
        if h.get("protected") is True or handle.casefold() in {
            x.casefold() for x in KNOWN_PROTECTED_HANDLES
        }:
            protected_handles.add(handle)
    sources = item.get("sources") or []
    if not isinstance(sources, list) or not sources:
        fails.append(f"{label}: every fact needs a reference (sources is empty)")
        sources = []
    source_titles = []
    for src in sources:
        if not isinstance(src, dict) or not src.get("title") or not src.get("url"):
            fails.append(f"{label}: source must have a title and a url")
            continue
        source_titles.append(src.get("title") or "")
        if "protected" in src and src.get("protected") not in (True, False):
            fails.append(f"{label}: source protected must be a boolean")
        if src.get("protected") is True:
            fails.append(f"{label}: protected-post links are refused")
            continue
        for msg in _check_source_url(src["url"], allowed_handles, hosts, protected_handles):
            fails.append(msg if msg.startswith(label) else f"{label}: {msg}")
    # Scan our wording (not source URLs) for ages, PI patterns and process words.
    fails.extend(_scan_our_wording(
        label,
        item.get("title") or "",
        item.get("place") or "",
        item.get("summary") or "",
        *source_titles,
        " ".join(h.get("display") or h.get("handle") or "" for h in handles if isinstance(h, dict)),
    ))
    # Paths, emails and process words in the serialised item, including URLs.
    # Minor-age patterns in a publisher URL slug are not ours; _scan_text skips them.
    fails.extend(_scan_text(label, json.dumps(item, ensure_ascii=False)))
    # RFC-020: sub-town place names (village, reservoir, farm name, ...) in an
    # item about a private person, including the item id.
    fails.extend(place_guard.check_item(day, item, _place_allow(place_allow), vocab=place_vocab))
    return fails



def _place_allow(place_allow: list | None) -> list:
    if place_allow is not None:
        return place_allow
    entries, _errors = place_guard.load_allowlist()
    return entries


def _check_day_summary(date: str, summary: str, items: list, place_allow: list | None = None) -> list[str]:
    """Refuse unsourced incident detail in every day summary, not only empty days."""
    fails = []
    fails.extend(_scan_our_wording(date, summary))
    fails.extend(place_guard.check_day_summary(date, summary, items, _place_allow(place_allow)))
    if not items:
        if summary != LEAN_EMPTY_SUMMARY:
            fails.append(f"{date}: a day with no cited items must use the generic lean summary")
        return fails
    haystack = " ".join(
        " ".join([
            item.get("title") or "",
            item.get("place") or "",
            item.get("summary") or "",
            " ".join(src.get("title") or "" for src in (item.get("sources") or []) if isinstance(src, dict)),
        ])
        for item in items
        if isinstance(item, dict)
    ).casefold()
    for tok in _SUMMARY_TOKEN_RE.findall(summary):
        key = tok.casefold()
        if len(key) < 3 or key in _SUMMARY_FRAMING:
            continue
        if key not in haystack:
            fails.append(f"{date}: day summary names unsourced incident detail")
            break
    else:
        for m in _PLACE_PREP_RE.finditer(summary):
            place = m.group(1).casefold()
            if len(place) < 3 or place in _SUMMARY_FRAMING or place in _PLACE_STOP:
                continue
            if not place.isdigit() and place not in haystack:
                fails.append(f"{date}: day summary names unsourced incident detail")
                break
    return fails


def validate(catalog: dict) -> list[str]:
    fails = []
    if not isinstance(catalog, dict):
        return ["catalog is not an object"]
    if catalog.get("disclaimer") != DISCLAIMER:
        fails.append("disclaimer does not match the required wording")
    if catalog.get("version") != 1:
        fails.append("catalog version must be 1")
    days = catalog.get("days")
    if not isinstance(days, list) or not days:
        fails.append("catalog has no days")
        return fails
    fails.extend(internal_names.check_catalog(catalog))
    hosts = _source_hosts()
    place_allow, place_errors = place_guard.load_allowlist()
    fails.extend(place_errors)
    fails.extend(place_guard.default_towns().errors)
    place_vocab = place_guard.catalog_vocab(catalog)
    seen = set()
    for day in days:
        if not isinstance(day, dict):
            fails.append("day entry must be an object")
            continue
        date = day.get("date")
        if not isinstance(date, str) or not DATE_RE.fullmatch(date):
            fails.append(f"invalid day date: {date!r}")
            continue
        if date in seen:
            fails.append(f"duplicate day: {date}")
        seen.add(date)
        if not day.get("summary") or not isinstance(day.get("summary"), str):
            fails.append(f"{date}: missing summary")
        if not day.get("compiled_sast") or not isinstance(day.get("compiled_sast"), str):
            fails.append(f"{date}: missing compiled_sast")
        items = day.get("items")
        if not isinstance(items, list):
            fails.append(f"{date}: items must be a list")
            continue
        fails.extend(_check_day_summary(date, day.get("summary") or "", items, place_allow))
        ids = set()
        for item in items:
            if not isinstance(item, dict):
                fails.append(f"{date}: item must be an object")
                continue
            ident = item.get("id")
            if ident in ids:
                fails.append(f"{date}: duplicate item id {ident}")
            ids.add(ident)
            fails.extend(_check_item(date, item, hosts, place_allow, place_vocab))
        fails.extend(_scan_text(date, json.dumps(day, ensure_ascii=False)))
    return fails


def load(path: Path = DEFAULT_CATALOG) -> dict:
    try:
        catalog = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SweepError(f"sweep catalog not found: {path}") from exc
    except ValueError as exc:
        raise SweepError(f"sweep catalog is not valid JSON: {exc}") from exc
    fails = validate(catalog)
    if fails:
        raise SweepError("sweep catalog failed checks:\n" + "\n".join(fails))
    # Newest date first, stable by date descending then as written.
    catalog = {
        "version": catalog["version"],
        "disclaimer": catalog["disclaimer"],
        "days": sorted(catalog["days"], key=lambda d: d["date"], reverse=True),
    }
    return catalog


def citation_urls(catalog: dict) -> set[str]:
    urls = set()
    for day in catalog.get("days", []):
        for item in day.get("items", []):
            for src in item.get("sources", []):
                url = src.get("url")
                if url:
                    urls.add(url)
    return urls


# --------------------------------------------------------------- link text
# RFC-021: a source link is always kept. When the item is about a private
# person, an accused person, a child or someone who died, our link text is the
# outlet and a date only, never a headline or a name from the source address.
_URL_DATE_RES = (
    re.compile(r"(?<!\d)(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?!\d)"),
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)"),
)
_PLAIN_OUTLET_RE = re.compile(r"^(?!.*\b\d{4}\b)[^,:;?!\"“”]{1,48}$")


def _long_date(d: date) -> str:
    return f"{d.day} {d.strftime('%B')} {d.year}"


def _url_date(url: str) -> date | None:
    for rx in _URL_DATE_RES:
        for m in rx.finditer(url or ""):
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
    return None


def _balanced_brackets(text: str) -> str:
    """Close brackets left open by taking only the start of a source title,
    and drop closing brackets that have no opening one."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    opening = {v: k for k, v in pairs.items()}
    stack = []
    out = []
    for ch in text:
        if ch in pairs:
            stack.append(ch)
            out.append(ch)
        elif ch in opening:
            if stack and stack[-1] == opening[ch]:
                stack.pop()
                out.append(ch)
        else:
            out.append(ch)
    while stack:
        out.append(pairs[stack.pop()])
    return "".join(out)


def _outlet_name(src: dict) -> str:
    """The outlet only: the source title when it is a plain outlet name, the
    part of it before the first comma when that is short, otherwise the host."""
    title = (src.get("title") or "").strip()
    # Remove a bracketed month-first date, "(December 31, 2026)", because its
    # comma would otherwise leave a partial date in the outlet name.
    if "," in title:
        for start, end, _d in _parse_title_dates(title):
            before, after = title[:start].rstrip(), title[end:].lstrip()
            if ("," in title[start:end] and before[-1:] in ("(", "[")
                    and after[:1] in (")", "]")):
                title = (before[:-1] + after[1:]).strip()
                break
    head = title.split(",", 1)[0].strip()
    for cand in (title, head):
        if cand and _PLAIN_OUTLET_RE.match(cand) and len(cand.split()) <= 5:
            balanced = _balanced_brackets(cand)
            if any(ch.isalnum() for ch in balanced):
                return balanced
    host = (urlparse(src.get("url") or "").hostname or "source").lower()
    return host[4:] if host.startswith("www.") else host


def masks_link_text(item: dict) -> bool:
    """True when the item is about a private person, an accused person, a child
    or someone who died. Deliberately the same broad wording test as the place
    guard: a wrongly masked link costs a reader nothing; an unmasked one can
    expose a person through a source address or headline."""
    text = " ".join(str(item.get(k) or "") for k in ("title", "place", "summary"))
    return bool(place_guard.PERSON_RE.search(text))


# RFC-027: dates recorded on the source itself. Existing records have only a
# title and a URL; the optional fields below are read if a future record has one.
_SOURCE_DATE_FIELDS = ("date", "source_date", "published", "published_date", "published_at")
_MONTH_LIST = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MONTHS = {}
for _i, _m in enumerate(_MONTH_LIST, 1):
    _MONTHS[_m] = _i
    _MONTHS[_m[:3]] = _i
_MONTHS["sept"] = 9
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_FULL_DATE_RE = re.compile(
    rf"(?i)(?<![0-9A-Za-z])(?:"
    rf"(?P<d>[0-9]{{1,2}})\s+(?P<m>{_MONTH_ALT})\.?\s+(?P<y>20[0-9]{{2}})"
    rf"|(?P<m2>{_MONTH_ALT})\.?\s+(?P<d2>[0-9]{{1,2}}),?\s+(?P<y2>20[0-9]{{2}})"
    rf"|(?P<iso>20[0-9]{{2}}-[0-9]{{2}}-[0-9]{{2}})"
    rf")(?![0-9A-Za-z])"
)
def _parse_title_dates(text: str):
    """Yield (position, end, date) for full dates, including the year, in text."""
    for m in _FULL_DATE_RE.finditer(text):
        try:
            if m.group("iso"):
                d = date.fromisoformat(m.group("iso"))
            elif m.group("d"):
                d = date(int(m.group("y")), _MONTHS[m.group("m").lower()], int(m.group("d")))
            else:
                d = date(int(m.group("y2")), _MONTHS[m.group("m2").lower()], int(m.group("d2")))
        except ValueError:
            continue
        yield m.start(), m.end(), d


def _title_date(title: str) -> date | None:
    """A publication date written as a citation annotation in the source title:
    "Outlet (@account, 31 December 2026)", "Outlet (31 December 2026)",
    or "Outlet, 31 Dec 2026". A date inside the wording of a
    headline ("Flooding on 3 December 2026 affected homes") is not taken as the
    publication date."""
    title = (title or "").strip()
    for start, end, d in _parse_title_dates(title):
        before = title[:start].rstrip()
        after = title[end:].strip()
        preceded = (
            not before
            or before[-1] in "([,;:|–—"
            or before.endswith(" -")
        )
        followed = (
            not after
            or after[0] in ")],"
            or after[0] == ";"
        )
        if preceded and followed:
            return d
    return None


def _source_date(src: dict) -> date | None:
    """Publication date of the source: a recorded date field, then the URL,
    then the citation date in the source title."""
    for key in _SOURCE_DATE_FIELDS:
        value = src.get(key)
        if not isinstance(value, str):
            continue
        value = value.strip()
        m = re.fullmatch(r"(20[0-9]{2}-[0-9]{2}-[0-9]{2})(?:[T ][0-9]{2}:[0-9]{2}.*)?", value)
        if m:
            try:
                if len(value) == 10:
                    return date.fromisoformat(value)
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                return date.fromisoformat(m.group(1))
            except ValueError:
                continue
        parsed = list(_parse_title_dates(value))
        if len(parsed) == 1 and parsed[0][0] == 0 and parsed[0][1] == len(value):
            return parsed[0][2]
    when = _url_date(src.get("url") or "")
    if when is not None:
        return when
    title = src.get("title") or ""
    return _title_date(title) if isinstance(title, str) else None


def source_link_text(item: dict, src: dict, edition_date: str) -> str:
    """Link text for one source. The link itself is never dropped or changed."""
    title = src.get("title") or ""
    if not masks_link_text(item):
        return title
    when = _source_date(src)
    if when is not None:
        stamp = _long_date(when)
    else:
        try:
            stamp = _long_date(date.fromisoformat(edition_date)) + " edition"
        except (TypeError, ValueError):
            stamp = "date not stated"
    return f"{_outlet_name(src)}, {stamp}"


def payload(catalog: dict) -> dict:
    """Strip nothing of substance; return the public, deterministic object."""
    days = []
    for day in catalog["days"]:
        items = []
        for item in day["items"]:
            items.append({
                "id": item["id"],
                "kind": item["kind"],
                "title": item["title"],
                "place": item.get("place") or "",
                "summary": item["summary"],
                "label": item.get("label"),
                "handles": [
                    {
                        "handle": h["handle"],
                        "role": h["role"],
                        "display": h.get("display") or f"@{h['handle']}",
                    }
                    for h in (item.get("handles") or [])
                ],
                "sources": [
                    {"title": source_link_text(item, s, day["date"]), "url": s["url"]}
                    for s in item["sources"]
                ],
            })
        days.append({
            "date": day["date"],
            "compiled_sast": day["compiled_sast"],
            "summary": day["summary"],
            "items": items,
        })
    return {
        "version": 1,
        "disclaimer": DISCLAIMER,
        "days": days,
    }
