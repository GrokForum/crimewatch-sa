"""Sub-town place-name guard for items about private people (RFC-020).

Privacy rule (owner, 30 November and 2 December 2026): a town or city with its
province ("Qwaqwa, Free State") is fine. A private person's home village or
other sub-town location is not, even where a cited outlet named it. This
module flags sub-town place names in a sweep item that involves a private
person, in every text field of the item and in the item id (which the site
also writes into page source as a data-id).

Item model. A sweep item has no victim or suspect field, so "involves a
private person" is a documented heuristic: the wording we wrote (title,
place, summary, source titles) uses crime-against-person vocabulary such as
murder, femicide, rape, assault, kidnapping, shooting, a body found,
arrested, sentenced, victim or suspect (PERSON_RE). An item with none of that
(for example a municipal water notice) is not checked.

Markers (all case-insensitive, whole-word):
  village, reservoir, dam, river, kraal, plaas, farm, informal settlement,
  section / extension / ext with a number, a house number before a street,
  road, avenue, drive, lane or crescent, and "near / next to / behind /
  opposite / beside / close to / outside / adjacent to <Name> <landmark>" for
  school, church, clinic, tavern, shebeen, shop, spaza, bridge, mine,
  plantation, hostel, cemetery and quarry.
A marker only counts together with a proper name (Capitalised in prose; any
non-stop word in an id slug or all-lowercase text), so "farm attack",
"farm murders", "a village in Limpopo" and "the reservoir" pass while
"Sample Reservoir" and "Doornfontein farm" fail. Province names are removed
first. SAPS station names ("X SAPS", "X police station", "X police") pass.

Allowlist. A reviewer clears a legitimate public place in
data/place_allowlist.json: a list of {"item", "phrase", "reason"} objects.
An entry without a reason, with a one-word reason, or for an unknown item
fails closed. Only the exact phrase in that item is cleared.

This guard is necessary, not sufficient: independent privacy review is still a
merge condition whenever a private person is named.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ALLOWLIST = ROOT / "data" / "place_allowlist.json"
ALLOWLIST_KEYS = frozenset({"item", "phrase", "reason"})
MIN_REASON_WORDS = 4

# Wording we wrote that signals a private person (victim, suspect, accused).
PERSON_RE = re.compile(
    r"(?i)\b(?:murder|femicide|homicide|manslaughter|rape|rapist|sexual|assault|"
    r"kidnap|abduct|stab|shot|shoot|shooting|gunshot|gunmen|killed|killing|"
    r"slain|slay|bod(?:y|ies)|missing|robbed|robbery|hijack|attack|gbv|"
    r"gender-based|domestic|violence|victim|suspect|accused|arrest|charged|"
    r"sentenc|convict|bail|deceased|died|death|dead|wounded|injured|hostage|"
    r"trafficking|girlfriend|boyfriend|wife|husband|fiancée|fiancee)\w*"
)

_PROVINCE_RE = re.compile(
    r"(?i)\b(?:free\s+state|north\s+west|western\s+cape|eastern\s+cape|"
    r"northern\s+cape|kwazulu[-\s]natal|gauteng|limpopo|mpumalanga|south\s+africa)\b"
)
_PROVINCE_TOKEN = "Province"

_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")
_TOKEN_RE = re.compile(r"[^\W_]+(?:[’'\-][^\W_]+)*")

# Words that are never part of a proper place name next to a marker.
_STOP = frozenset("""
a an the this that these those his her their its our my your some any all each every
another other such same one two three four five six seven eight nine ten several many
few more most both either neither
in on at of for to from with by as after before during while over under into onto near
next behind opposite beside outside inside along across between among against about
than then via per upon off out up down around through towards toward since until
and or but nor so yet if when where which who whom whose what how why not no
was were is are be been being had have has do did does will would should could can
may might must
he she they it we you him them us i
monday tuesday wednesday thursday friday saturday sunday
january february march april may june july august september october november december
years year months month days day weeks week hours hour minutes minute
people persons person men man women woman boys boy girls girl children child
police saps npa ipid hawks court courts station stations state province
rural small large big remote nearby local neighbouring neighboring informal formal
commercial private public national provincial municipal former alleged suspected
brutal deadly fatal latest recent new old young elderly white black boer afrikaner
south africa african sa
attack attacks attacker attackers murder murders murdered killing killings killed
robbery robberies robbed crime crimes incident incidents invasion invasions theft
thefts worker workers labourer labourers owner owners dweller dwellers manager
managers security safety forum watch case cases victim victims community communities
farmer farmers area areas gang gangs stock related report reports statistics stats
violence suspect suspects accused arrest arrested sentenced charged convicted found
shot stabbed raped kidnapped abducted attacked wounded injured died dead death bail
granted appear appears appeared dumped body bodies discovered linked hunted wanted
missing said says reported told killed
""".split()) | {_PROVINCE_TOKEN.lower()}

# Category words that may follow "farm" in generic wording.
_FARM_CATEGORY = frozenset("""
attack attacks attacker attackers murder murders killing killings robbery
robberies crime crimes incident incidents invasion invasions theft thefts
worker workers labourer labourers owner owners dweller dwellers manager managers
security safety forum watch case cases victim victims community communities
farmer farmers stock related report reports statistics stats violence
""".split())

_STATION_WORDS = frozenset({"saps", "police", "station"})

_STRONG_BEFORE = frozenset({"village", "villages", "reservoir", "reservoirs", "dam", "river",
                            "kraal", "kraals"})
_FARM_WORDS = frozenset({"farm", "farms", "plaas"})
_STREET_TYPES = frozenset({"street", "st", "str", "road", "rd", "avenue", "ave", "drive",
                           "dr", "lane", "ln", "crescent", "cres"})
_LANDMARKS = frozenset({"school", "church", "clinic", "tavern", "shebeen", "shop", "spaza",
                        "bridge", "mine", "plantation", "hostel", "cemetery", "quarry"})
_NEAR_PREPS = frozenset({"near", "behind", "opposite", "beside", "outside", "adjacent"})
_SECTION_WORDS = frozenset({"section", "extension", "ext"})
_SECTION_SKIP_PREV = frozenset({"under", "per", "via", "of", "and", "or", "to"})
_NUMBER_RE = re.compile(r"\d{1,5}[A-Za-z]?\Z")
_HOUSE_NUMBER_RE = re.compile(r"\d{1,5}[A-Za-z]?\Z")


class Hit(tuple):
    """(kind, phrase)"""
    __slots__ = ()

    def __new__(cls, kind: str, phrase: str):
        return super().__new__(cls, (kind, phrase))

    kind = property(lambda self: self[0])
    phrase = property(lambda self: self[1])


def norm_phrase(text: str) -> str:
    return re.sub(r"[\s\-_]+", " ", text or "").strip().casefold()


class _Toks:
    def __init__(self, text: str, slug: bool):
        self.slug = slug
        if slug:
            text = _DATE_PREFIX_RE.sub("", text.strip())
            text = re.sub(r"[-_]+", " ", text).lower()
        text = _PROVINCE_RE.sub(_PROVINCE_TOKEN, text)
        self.text = text
        self.toks = [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]
        # Proper-noun capitalisation is only informative in mixed-case prose.
        self.need_caps = (not slug) and any(c.isupper() for c in text)

    def low(self, i: int) -> str:
        return self.toks[i][0].casefold()

    def contiguous(self, i: int, j: int) -> bool:
        """True when tokens i and j (i < j) are separated by whitespace only."""
        return self.text[self.toks[i][2]:self.toks[j][1]].strip() == ""

    def is_name(self, i: int) -> bool:
        tok = self.toks[i][0]
        low = self.low(i)
        if low in _STOP or (low.endswith("s") and low[:-1] in _STOP):
            return False
        if tok.isdigit():
            return False
        if self.need_caps and not tok[:1].isupper():
            return False
        return True

    def phrase(self, i: int, j: int) -> str:
        return self.text[self.toks[i][1]:self.toks[j][2]]


_LIST_GAP_RE = re.compile(r"\A\s*(?:,\s*(?:and\s+|&\s*)?|and\s+|&\s*)\Z", re.IGNORECASE)


def _names_before(t: _Toks, i: int) -> int | None:
    """Index of the first token of the proper name (up to two tokens) ending at i-1.

    For a plural marker ("A, B and C villages") the whole list of names counts.
    """
    first = None
    j = i - 1
    while j >= 0 and i - j <= 2 and t.is_name(j) and t.contiguous(j, j + 1):
        first = j
        j -= 1
    if first is not None and t.low(i).endswith("s") and t.low(i) != "dam":
        # walk back over "X, Y and " style lists of single-token names
        while True:
            k = first - 1
            if k >= 0 and t.low(k) == "and":
                k -= 1
            if k < 0 or not t.is_name(k) \
                    or not _LIST_GAP_RE.match(t.text[t.toks[k][2]:t.toks[first][1]]):
                break
            first = k
    return first


def _station_follows(t: _Toks, end: int) -> bool:
    return end + 1 < len(t.toks) and t.low(end + 1) in _STATION_WORDS \
        and t.contiguous(end, end + 1)


def _station_precedes(t: _Toks, first: int) -> bool:
    return first > 0 and t.low(first - 1) == "saps" and t.contiguous(first - 1, first)


def find_hits(text: str, slug: bool = False) -> list[Hit]:
    t = _Toks(text or "", slug)
    n = len(t.toks)
    hits: list[Hit] = []

    def add(kind: str, i: int, j: int):
        hits.append(Hit(kind, t.phrase(i, j)))

    for i in range(n):
        w = t.low(i)
        # village, reservoir, dam, river, kraal
        if w in _STRONG_BEFORE:
            first = _names_before(t, i)
            if first is not None and not _station_follows(t, i) \
                    and not _station_precedes(t, first):
                add("village, reservoir, dam, river or kraal", first, i)
            elif w.startswith("village") and i + 2 < n and t.low(i + 1) == "of" \
                    and t.contiguous(i, i + 1) and t.contiguous(i + 1, i + 2) \
                    and t.is_name(i + 2):
                add("village", i, i + 2)
        # informal settlement
        elif w == "informal" and i + 1 < n and t.low(i + 1) in ("settlement", "settlements") \
                and t.contiguous(i, i + 1):
            first = _names_before(t, i)
            if first is not None and not _station_follows(t, i + 1):
                add("informal settlement", first, i + 1)
        # farm / plaas
        elif w in _FARM_WORDS:
            first = _names_before(t, i)
            station = _station_follows(t, i) or (first is not None and _station_precedes(t, first))
            if first is not None and not station:
                add("farm or plaas name", first, i)
            elif first is None and i + 1 < n and t.contiguous(i, i + 1) \
                    and t.is_name(i + 1) and t.low(i + 1) not in _FARM_CATEGORY \
                    and not _station_follows(t, i + 1):
                add("farm or plaas name", i, i + 1)
        # section / extension / ext with a number
        elif w in _SECTION_WORDS:
            j = i + 1
            if j < n and t.contiguous(i, j) and _NUMBER_RE.match(t.toks[j][0]):
                statute = any(t.low(k) in ("of", "act") for k in range(j + 1, min(n, j + 4)))
                prev_skip = i > 0 and t.low(i - 1) in _SECTION_SKIP_PREV
                if not statute and not prev_skip:
                    add("section or extension", i, j)
        # house number + street
        elif w in _STREET_TYPES:
            for width in (1, 2, 3):
                a = i - width - 1
                if a < 0 or not _HOUSE_NUMBER_RE.match(t.toks[a][0]):
                    continue
                words = range(a + 1, i)
                if all(t.is_name(k) and t.contiguous(k - 1, k) for k in words) \
                        and t.contiguous(i - 1, i):
                    add("street with a house number", a, i)
                    break
        # near <Name> <landmark>
        if w in _LANDMARKS and i >= 2:
            j = i - 1
            names = []
            while j >= 0 and len(names) < 4 and t.is_name(j) and t.contiguous(j, j + 1):
                names.append(j)
                j -= 1
            if not names:
                continue
            k = names[-1] - 1
            if k >= 0 and t.low(k) == "the" and t.contiguous(k, k + 1):
                k -= 1
            prep = None
            if k >= 0 and t.low(k) in _NEAR_PREPS and t.contiguous(k, k + 1):
                prep = k
            elif k >= 1 and t.low(k) in ("to", "close") and \
                    t.low(k - 1) in ("next", "close") and t.contiguous(k - 1, k):
                prep = k - 1
            # The slice above may have run past the "near" token in a slug; retry
            # by trimming names from the front until a preposition is adjacent.
            if prep is None:
                for cut in range(1, len(names)):
                    sub = names[cut:]
                    k = sub[-1] - 1
                    if k >= 0 and t.low(k) in _NEAR_PREPS and t.contiguous(k, k + 1):
                        names, prep = sub, k
                        break
            if prep is not None:
                add("landmark near a named place", prep, i)
    # "near Mama's Spaza shop" matches at both "Spaza" and "shop": keep the longest.
    return [h for h in hits
            if not any(h is not o and h.kind == o.kind and h.phrase != o.phrase
                       and h.phrase in o.phrase for o in hits)]


def is_person_item(*texts: str) -> bool:
    return any(PERSON_RE.search(t or "") for t in texts)


# --- item and catalog level ---------------------------------------------------

_SKIP_KEYS = frozenset({"url", "handle", "kind", "label", "protected", "role"})


def _walk(value, path: str):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, sub in value.items():
            if key in _SKIP_KEYS:
                continue
            yield from _walk(sub, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for idx, sub in enumerate(value):
            yield from _walk(sub, f"{path}[{idx}]")


def item_text_fields(item: dict) -> list[tuple[str, str]]:
    return [(p, s) for p, s in _walk(item, "") if p != "id"]


def item_involves_private_person(item: dict) -> bool:
    return is_person_item(*(s for _p, s in item_text_fields(item)))


def load_allowlist(path: Path = DEFAULT_ALLOWLIST) -> tuple[list[dict], list[str]]:
    """Return (entries, errors). A missing file is an empty allowlist."""
    path = Path(path)
    if not path.exists():
        return [], []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"place allowlist: unreadable ({exc})"]
    entries = doc.get("entries") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return [], ["place allowlist: must be an object with an 'entries' list"]
    return validate_allowlist(entries)


def validate_allowlist(entries: list) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    good: list[dict] = []
    for idx, entry in enumerate(entries):
        where = f"place allowlist entry {idx}"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        extra = set(entry) - ALLOWLIST_KEYS
        if extra:
            errors.append(f"{where}: unknown keys {sorted(extra)}")
        item = entry.get("item")
        phrase = entry.get("phrase")
        reason = entry.get("reason")
        ok = True
        if not isinstance(item, str) or not item.strip() or "*" in item:
            errors.append(f"{where}: needs the exact item id (no wildcards)")
            ok = False
        if not isinstance(phrase, str) or not norm_phrase(phrase):
            errors.append(f"{where}: needs the exact phrase being cleared")
            ok = False
        if not isinstance(reason, str) or len(reason.split()) < MIN_REASON_WORDS:
            errors.append(
                f"{where} ({item!r}): a reason of at least {MIN_REASON_WORDS} words is required"
            )
            ok = False
        if ok and not extra:
            good.append({"item": item.strip(), "phrase": norm_phrase(phrase), "reason": reason})
    return good, errors


def _allowed(allow: list[dict], item_ids, phrase: str, used: set | None) -> bool:
    key = norm_phrase(phrase)
    for entry in allow:
        # The entry clears a hit that is, or ends with or starts with, its exact words.
        if entry["item"] in item_ids and re.search(
            rf"(?:^|\s){re.escape(entry['phrase'])}(?:\s|$)", key
        ):
            if used is not None:
                used.add((entry["item"], entry["phrase"]))
            return True
    return False


def _msg(label: str, field: str, hit: Hit) -> str:
    return (
        f"place_guard {label}: field {field}: sub-town place name ({hit.kind}) "
        f"\"{hit.phrase}\" in an item about a private person; redact it, or add a "
        f"reasoned entry to data/place_allowlist.json"
    )


def check_item(day: str, item: dict, allow: list[dict] | None = None,
               used: set | None = None) -> list[str]:
    """One failure per matched phrase and field for a private-person item."""
    if not isinstance(item, dict):
        return []
    allow = allow or []
    ident = item.get("id") if isinstance(item.get("id"), str) else "?"
    label = f"{day}/{ident}"
    fields = item_text_fields(item)
    if not item_involves_private_person(item):
        return []
    fails = []
    ids = {ident}
    for field, text in fields:
        for hit in find_hits(text):
            if not _allowed(allow, ids, hit.phrase, used):
                fails.append(_msg(label, field, hit))
    if isinstance(item.get("id"), str):
        for hit in find_hits(item["id"], slug=True):
            if not _allowed(allow, ids, hit.phrase, used):
                fails.append(_msg(label, "id", hit))
    return fails


def check_day_summary(date: str, summary: str, items: list, allow: list[dict] | None = None,
                      used: set | None = None) -> list[str]:
    """The day summary restates items: check it when the day, or the summary, is person-related."""
    items = [i for i in (items or []) if isinstance(i, dict)]
    if not (is_person_item(summary) or any(item_involves_private_person(i) for i in items)):
        return []
    ids = {i.get("id") for i in items if isinstance(i.get("id"), str)}
    fails = []
    for hit in find_hits(summary or ""):
        if not _allowed(allow or [], ids, hit.phrase, used):
            fails.append(_msg(date, "day summary", hit))
    return fails


def check_catalog(catalog: dict, allow: list[dict] | None = None,
                  report_unused: bool = False) -> list[str]:
    """Check every day summary and item. With report_unused, stale allowlist entries fail too."""
    allow = allow or []
    used: set = set()
    fails: list[str] = []
    known_ids: set = set()
    for day in (catalog or {}).get("days", []) or []:
        if not isinstance(day, dict):
            continue
        date = day.get("date") or "?"
        items = day.get("items") or []
        fails.extend(check_day_summary(date, day.get("summary") or "", items, allow, used))
        for item in items:
            if isinstance(item, dict):
                if isinstance(item.get("id"), str):
                    known_ids.add(item["id"])
                fails.extend(check_item(date, item, allow, used))
    if report_unused:
        for entry in allow:
            if entry["item"] not in known_ids:
                fails.append(f"place allowlist: item {entry['item']!r} is not in the catalog")
            elif (entry["item"], entry["phrase"]) not in used:
                fails.append(
                    f"place allowlist: entry for {entry['item']!r} phrase "
                    f"{entry['phrase']!r} clears nothing (remove it)"
                )
    return fails
