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

Bare names. A place name with no marker word is flagged unless it is on the
reviewed town list (data/place_towns.json): in the place field (each
component), after a locative word (in, at, near, outside, around, between,
from, "the X area", "X residents") in any text field and the day summary, and
in the id slug. Courts, stations, acronyms, titles and people's names are
ignored. Hyphens, underscores, case and possessives do not matter.

Allowlist. A reviewer clears a legitimate public place in
data/place_allowlist.json: {"item", "phrase", "decision", "reviewer", "date",
"source_url", "reason"}, plus "legacy" and "expires" for temporary entries.
Matching is exact after normalisation; a single marker word is banned; an item
entry does not clear the day summary (use item "day:YYYY-MM-DD"); a reason must
read as words and give a decision basis; an expired entry fails.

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

# Wording we wrote that signals a private person (victim, suspect, accused, a
# missing or dead person, a child). Deliberately broad: a wrongly checked item
# costs a reviewer one line; an unchecked one can expose a person.
PERSON_RE = re.compile(
    r"(?i)\b(?:murder|femicide|homicide|manslaughter|rape|rapist|sexual|assault|"
    r"kidnap|abduct|stab|shot|shoot|gunshot|gunmen|gunman|kill|slain|slay|slew|"
    r"bod(?:y|ies)|missing|disappear|rob(?:bed|bery|beries)|hijack|attack|gbv|"
    r"gender-based|domestic|violence|violent|victim|suspect|accused|arrest|charged|"
    r"sentenc|convict|bail|deceased|died|death|dead|wounded|injured|hostage|"
    r"trafficking|girlfriend|boyfriend|wife|husband|fianc|strangl|stran|dump|drown|"
    r"burn|burnt|decompos|remains|corpse|mutilat|beat|beaten|tortur|"
    r"wom[ae]n|girl|boy|child|kid|toddler|bab(?:y|ies)|infant|initiate|learner|"
    r"pupil|student|teen|youth|pensioner|elderly|mother|father|parent|sister|"
    r"brother|daughter|grand(?:mother|father|parent|son|daughter|child)|"
    r"neighbour|relative|family|families|villagers?)\w*"
    r"|(?i:\b(?:man|men|son|sons|late|minor|minors|last\s+seen|found\s+dead)\b)"
)

_PROVINCE_RE = re.compile(
    r"(?i)\b(?:free\s+state|north\s+west|western\s+cape|eastern\s+cape|"
    r"northern\s+cape|kwazulu[-\s]natal|gauteng|limpopo|mpumalanga|south\s+africa)\b"
)
_PROVINCE_TOKEN = "Province"

_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")
_TOKEN_RE = re.compile(r"[^\W_]+(?:[’'\-_][^\W_]+)*")
_POSSESSIVE_RE = re.compile(r"[’']s\Z", re.IGNORECASE)
_MARKER_WORDS = "villages?|reservoirs?|dams?|rivers?|kraals?|farms?|plaas"
_MARKER_JOIN_RE = re.compile(
    rf"(?i)(?<=\w)[-_](?=(?:{_MARKER_WORDS})\b)|\b(?:{_MARKER_WORDS})[-_](?=\w)"
)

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
_NEAR_PREPS = frozenset({"near", "behind", "opposite", "beside", "outside", "adjacent",
                         "at", "in", "inside", "from", "to", "into"})
_SECTION_WORDS = frozenset({"section", "extension", "ext", "extn", "zone", "block", "ward", "phase"})
_EXT_WORDS = frozenset({"extension", "ext", "extn"})
_ABBREV_STREET = frozenset({"st", "dr"})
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
        # "Example-Village" and "Sample_Reservoir" read as "Example Village".
        text = _MARKER_JOIN_RE.sub(" ", text)
        self.text = text
        self.toks = [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]
        # Proper-noun capitalisation is only informative in mixed-case prose.
        self.need_caps = (not slug) and any(c.isupper() for c in text)

    def low(self, i: int) -> str:
        return _POSSESSIVE_RE.sub("", self.toks[i][0]).casefold()

    def contiguous(self, i: int, j: int) -> bool:
        """True when tokens i and j (i < j) are separated by whitespace only."""
        return self.text[self.toks[i][2]:self.toks[j][1]].strip() == ""

    def is_name(self, i: int) -> bool:
        tok = self.toks[i][0]
        low = self.low(i)
        if low in _STOP or (low.endswith("s") and low[:-1] in _STOP):
            return False
        if any(c.isdigit() for c in tok):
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
        # section / extension / ext / zone / block / ward / phase with a number or letter,
        # and "<Name> Extension" / "<Name> Ext" without one
        elif w in _SECTION_WORDS:
            j = i + 1
            gap_ok = j < n and t.text[t.toks[i][2]:t.toks[j][1]].strip(" .") == ""
            label_ok = False
            if gap_ok:
                tok = t.toks[j][0]
                label_ok = bool(_NUMBER_RE.match(tok)) or (t.need_caps and bool(re.fullmatch(r"[A-Z]", tok)))
            statute = any(t.low(k) in ("of", "act") for k in range(j + 1, min(n, j + 4))) if label_ok else False
            prev_skip = i > 0 and t.low(i - 1) in _SECTION_SKIP_PREV
            if label_ok and not statute and not prev_skip:
                add("section, extension, zone or block", i, j)
            elif w in _EXT_WORDS and not prev_skip \
                    and not (j < n and t.low(j) == "of" and t.contiguous(i, j)):
                first = _names_before(t, i)
                if first is not None:
                    add("named extension", first, i)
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
            else:
                # a named street without a house number ("<Name> Street")
                first = _names_before(t, i)
                abbrev_clash = w in _ABBREV_STREET and i + 1 < n and t.toks[i + 1][0][:1].isupper() \
                    and t.text[t.toks[i][2]:t.toks[i + 1][1]].strip(" .") == ""
                if first is not None and not abbrev_clash and not _station_follows(t, i):
                    add("named street", first, i)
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
            if k >= 1 and t.low(k) == "to" and t.low(k - 1) in ("next", "close", "adjacent") \
                    and t.contiguous(k - 1, k) and t.contiguous(k, k + 1):
                prep = k - 1
            elif k >= 0 and t.low(k) in _NEAR_PREPS and t.contiguous(k, k + 1):
                prep = k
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


# --- bare place names (no marker word) ----------------------------------------
# A place name with no marker word ("in Sampleville", "near Sampleville") is
# flagged unless it is on the reviewed town list (data/place_towns.json) or
# cleared in the allowlist. Where it looks: the place field (every component),
# locative phrases in any text field and in the day summary, and the id slug.

DEFAULT_TOWNS = ROOT / "data" / "place_towns.json"
BARE_KIND = "bare place name not on the town list"
SLUG_KIND = "id slug word not in the item wording or on the town list"

_POSSESSIVE_ANY_RE = re.compile(r"[’']s\b", re.IGNORECASE)


def squash(text: str) -> str:
    """Comparison key: case, hyphens, underscores, spaces and possessives do not matter."""
    return re.sub(r"[\W_]+", "", _POSSESSIVE_ANY_RE.sub("", (text or "").casefold()))


_COARSE = ("south africa", "national", "nationwide")
_GENERIC_SUFFIX = frozenset({"area", "areas", "township", "townships", "suburb", "cbd", "district",
                             "districts", "municipality", "metro", "metropolitan", "city", "town",
                             "region", "location", "central"})


class Towns:
    def __init__(self, names, errors=()):
        names = list(names) + list(_COARSE)
        self.keys = {squash(n) for n in names}
        self.words = {w for n in names for w in re.findall(r"[^\W_]+", n.casefold())}
        self.errors = list(errors)
        self.size = len(self.keys)


_TOWNS_CACHE: dict = {}


def load_towns(path: Path = DEFAULT_TOWNS) -> Towns:
    path = Path(path)
    if not path.exists():
        return Towns([], ["place towns list: data/place_towns.json is missing"])
    mtime = path.stat().st_mtime_ns
    cached = _TOWNS_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    errors, names = [], []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        for source, lst in (doc.get("places") or {}).items():
            if source not in (doc.get("sources") or {}):
                errors.append(f"place towns list: places group {source!r} has no source")
            names.extend(str(x) for x in lst)
        for entry in doc.get("manual") or []:
            if not isinstance(entry, dict) or not entry.get("name") or reason_problem(entry.get("reason")):
                errors.append("place towns list: every manual entry needs a name and a real reason")
            else:
                names.append(entry["name"])
    except (OSError, ValueError, AttributeError) as exc:
        errors.append(f"place towns list: unreadable ({exc})")
    towns = Towns(names, errors)
    _TOWNS_CACHE[str(path)] = (mtime, towns)
    return towns


def default_towns() -> Towns:
    return load_towns(DEFAULT_TOWNS)


_BREAK = frozenset("""
a an the this that these those his her their its our my your some any all each every
another other such same one two three four five six seven eight nine ten several many
few more most both either neither
in on at of for to from with by as after before during while over under into onto near
next behind opposite beside outside inside along across between among against about
than then via per upon off out up down around through towards toward since until
and or but nor so yet if when where which who whom whose what how why not no
was were is are be been being had have has do did does will would should could can
may might must he she they it we you him them us i
monday tuesday wednesday thursday friday saturday sunday
january february march april may june july august september october november december
said says reported told also while however according
article articles chapter schedule clause regulation regulations act convention
""".split())
_TITLES = frozenset("""
judge magistrate minister mr mrs ms miss dr adv advocate captain colonel brigadier general
lieutenant sergeant constable commissioner president premier justice prof professor pastor
reverend chief mayor councillor inspector detective warrant officer major deputy national
provincial acting
""".split())
_INSTITUTION = frozenset("""
court courts magistrate magistrates saps police station prison correctional department ministry
parliament hawks npa ipid commission council authority university college airport intelligence
services service directorate office bureau government
""".split())
_DEMONYMS = frozenset("""
muslim jewish hindu christian indian chinese nigerian zimbabwean somali ethiopian pakistani
bangladeshi congolese mozambican malawian basotho boer afrikaner zulu xhosa sotho tswana venda
tsonga coloured white black african south
""".split())
_CONNECT = frozenset({"van", "de", "der", "du", "la", "le", "den"})
_LOCATIVES = frozenset({"in", "at", "near", "outside", "around", "between", "from", "inside"})
_AREA_SUFFIX = frozenset({"area", "township", "suburb", "neighbourhood", "location", "settlement",
                          "residents", "resident", "community"})
_OF_TRIGGERS = frozenset({"residents", "community", "town", "suburb", "township", "outskirts"})
_PLACE_SUFFIX = frozenset({"park", "heights", "gardens", "estate", "valley", "hills", "beach", "bay",
                           "east", "west", "north", "south", "ridge", "view", "gate", "rand"})
_AFTER_OK = frozenset("""in on at of for to from with by after before during while over under near
and or but""".split())


def _known(towns: Towns, tokens: list[str]) -> bool:
    toks = list(tokens)
    while toks:
        if squash(" ".join(toks)) in towns.keys:
            return True
        if toks[-1].casefold() in _GENERIC_SUFFIX and len(toks) > 1:
            toks.pop()
            continue
        return False
    return True


def _bare_text_hits(text: str, towns: Towns) -> list[Hit]:
    t = _Toks(text or "", False)
    n = len(t.toks)
    if not t.need_caps or n == 0:
        return []
    hits: list[Hit] = []

    def cap(k: int) -> bool:
        return t.toks[k][0][:1].isupper()

    def okword(k: int) -> bool:
        return cap(k) and t.low(k) not in _BREAK and t.low(k) not in _TITLES

    def phrase_from(j: int) -> list[int]:
        idx: list[int] = []
        k = j
        while k < n and len(idx) < 4:
            if idx and not t.contiguous(idx[-1], k):
                break
            low = t.low(k)
            if idx and low in _CONNECT and k + 1 < n and okword(k + 1) and t.contiguous(k, k + 1):
                idx.append(k)
                k += 1
                continue
            if not okword(k):
                break
            idx.append(k)
            k += 1
        while idx and t.low(idx[-1]) in _CONNECT:
            idx.pop()
        return idx

    def judge(idx: list[int], via_from: bool = False) -> None:
        if not idx:
            return
        toks = [t.toks[k][0] for k in idx]
        low = [_POSSESSIVE_RE.sub("", x).casefold() for x in toks]
        if _PROVINCE_TOKEN.lower() in low or any(w in _INSTITUTION for w in low):
            return
        if any(w in _DEMONYMS for w in low) and len(low) == 1:
            return
        if any(x.isupper() and 2 <= len(x) <= 5 for x in toks) or any(any(c.isdigit() for c in x) for x in toks):
            return
        if via_from and len(toks) >= 2 and low[-1] not in _PLACE_SUFFIX:
            return
        if _known(towns, [_POSSESSIVE_RE.sub("", x) for x in toks]):
            return
        hits.append(Hit(BARE_KIND, _POSSESSIVE_RE.sub("", t.phrase(idx[0], idx[-1]))))

    for i in range(n):
        w = t.low(i)
        if w in _LOCATIVES and i + 1 < n and t.contiguous(i, i + 1):
            j = i + 1
            if w == "outside" and t.low(j) == "of" and j + 1 < n and t.contiguous(j, j + 1):
                j += 1
            idx = phrase_from(j)
            judge(idx, w == "from")
            while idx:
                last = idx[-1]
                nxt = last + 1
                if nxt >= n:
                    break
                gap = t.text[t.toks[last][2]:t.toks[nxt][1]]
                if gap.strip() == ",":
                    j2 = nxt
                elif t.low(nxt) == "and" and nxt + 1 < n and t.contiguous(nxt, nxt + 1) and gap.strip() == "":
                    j2 = nxt + 1
                else:
                    break
                idx2 = phrase_from(j2)
                if not idx2:
                    break
                k = idx2[-1] + 1
                if k < n:
                    gap2 = t.text[t.toks[idx2[-1]][2]:t.toks[k][1]]
                    if not (re.search(r"[.;:)]", gap2) or t.low(k) in _AFTER_OK
                            or t.low(k) == _PROVINCE_TOKEN.lower()):
                        break
                judge(idx2)
                idx = idx2
        # "<Name> area / township / residents"
        if w in _AREA_SUFFIX and i > 0:
            back: list[int] = []
            k = i - 1
            while k >= 0 and len(back) < 3 and okword(k) and t.contiguous(k, k + 1):
                back.insert(0, k)
                k -= 1
            judge(back)
        # "residents of <Name>", "town of <Name>"
        if w in _OF_TRIGGERS and i + 2 < n and t.low(i + 1) == "of" \
                and t.contiguous(i, i + 1) and t.contiguous(i + 1, i + 2):
            judge(phrase_from(i + 2))
    return hits


def _bare_place_field_hits(place: str, towns: Towns) -> list[Hit]:
    text = _PROVINCE_RE.sub(_PROVINCE_TOKEN, place or "")
    hits: list[Hit] = []
    for part in re.split(r"[,;/&()]|\band\b", text):
        toks = _TOKEN_RE.findall(part)
        if not toks:
            continue
        low = [_POSSESSIVE_RE.sub("", x).casefold() for x in toks]
        if _PROVINCE_TOKEN.lower() in low or any(w in _INSTITUTION for w in low):
            continue
        if any(x.isupper() and 2 <= len(x) <= 5 for x in toks):
            continue
        if _known(towns, toks):
            continue
        hits.append(Hit(BARE_KIND, part.strip()))
    return hits


_SLUG_OK = frozenset("""
nw ec wc kzn fs lp mp nc gp sa za saps npa hawks ipid sentence sentences sentenced years year
court bail arrest arrests arrested charged missing persons person body found double triple mass
shooting attack attacks murder murders murdered killed fraud drug drugs cash transit heist theft
poaching rhino arrested update report reports police case cases officer officers suspect suspects
""".split())


def _stem(word: str) -> str:
    word = word.casefold()
    for suf in ("ing", "ions", "ion", "ers", "er", "ly", "ed", "es", "s"):
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            word = word[: -len(suf)]
            break
    return word.rstrip("e")


def _slug_tokens(slug: str) -> list[str]:
    return [x for x in re.split(r"[-_\s]+", _DATE_PREFIX_RE.sub("", (slug or "").strip()).lower()) if x]


def catalog_vocab(catalog: dict) -> set:
    """Stems of words the reviewed catalog uses in lower case: ordinary vocabulary, not names."""
    vocab: set = set()
    for day in (catalog or {}).get("days", []) or []:
        if not isinstance(day, dict):
            continue
        texts = [day.get("summary") or ""]
        for item in day.get("items") or []:
            if isinstance(item, dict):
                texts.extend(s for _p, s in item_text_fields(item))
        for text in texts:
            for m in re.finditer(r"[^\W\d_]{4,}", text):
                if m.group(0)[0].islower():
                    vocab.add(_stem(m.group(0)))
    return vocab


def _bare_slug_hits(slug: str, towns: Towns, text: str, flagged_keys: set,
                    vocab: set | None = None) -> list[Hit]:
    toks = _slug_tokens(slug)
    hits: list[Hit] = []
    used: set = set()
    for width in (3, 2, 1):
        for a in range(len(toks) - width + 1):
            span = range(a, a + width)
            if any(k in used for k in span):
                continue
            key = "".join(toks[a:a + width])
            if len(key) >= 4 and key in flagged_keys:
                hits.append(Hit(SLUG_KIND, " ".join(toks[a:a + width])))
                used.update(span)
    stems = {_stem(w) for w in re.findall(r"[^\W_]+", (text or "").casefold())} | (vocab or set())
    for k, tok in enumerate(toks):
        if k in used or len(tok) < 4 or any(c.isdigit() for c in tok):
            continue
        if tok in towns.words or tok in _SLUG_OK or tok in _STOP or tok in _BREAK:
            continue
        if _stem(tok) in stems or PERSON_RE.match(tok):
            continue
        hits.append(Hit(SLUG_KIND, tok))
    return hits


HEADLINE_KIND = "place name before a person word in a headline subject"
_SUBJECT_WORDS = frozenset("""
woman women man men child children boy boys girl girls teen teens toddler toddlers learner learners
pensioner pensioners mother mothers father fathers villager villagers suspect suspects family families
""".split())


def _headline_hits(text: str, towns: Towns, slug: bool = False) -> list[Hit]:
    """'<Capitalised Name> woman/man/child...' at the start of a headline or inside prose.

    A name on the town list passes. In mixed-case prose the name must be capitalised;
    an id slug is lower case, so every word before the person word is a candidate there.
    """
    t = _Toks(text or "", slug)
    n = len(t.toks)
    hits: list[Hit] = []
    for i in range(1, n):
        if t.low(i) not in _SUBJECT_WORDS:
            continue
        back: list[int] = []
        k = i - 1
        while k >= 0 and len(back) < 3 and t.contiguous(k, k + 1):
            tok = t.toks[k][0]
            low = t.low(k)
            if low in _BREAK or low in _STOP or low in _TITLES or low in _SUBJECT_WORDS:
                break
            if any(c.isdigit() for c in tok):
                break
            if not slug and t.need_caps and not tok[:1].isupper():
                break
            back.insert(0, k)
            k -= 1
        while back and t.low(back[0]) in _CONNECT:
            back.pop(0)
        if not back:
            continue
        toks = [t.toks[j][0] for j in back]
        low = [_POSSESSIVE_RE.sub("", x).casefold() for x in toks]
        if _PROVINCE_TOKEN.lower() in low or any(w in _INSTITUTION or w in _DEMONYMS for w in low):
            continue
        if any(x.isupper() and 2 <= len(x) <= 5 for x in toks):
            continue
        if slug and all(len(x) < 4 or _stem(x) in _SLUG_OK for x in low):
            continue
        if _known(towns, [_POSSESSIVE_RE.sub("", x) for x in toks]):
            continue
        hits.append(Hit(HEADLINE_KIND, _POSSESSIVE_RE.sub("", t.phrase(back[0], back[-1]))))
    return hits


def _drop_overlaps(bare: list[Hit], markers: list[Hit]) -> list[Hit]:
    keys = [squash(m.phrase) for m in markers]
    return [h for h in bare if not any(squash(h.phrase) in k or k in squash(h.phrase) for k in keys)]


# --- allowlist reasons ----------------------------------------------------------

_BASIS_TERMS = frozenset("""
public publicly published cited citing source sources statement court report reported reports
town suburb township city level home victim named official officials figure reviewer reviewers
decision decided station saps outlet outlets police record location scene area municipality
district province redact redaction family child children address private case trial sentenced
judgment briefing minister president wording rule owner journalism naming
""".split())


def reason_problem(reason) -> str | None:
    """None when the reason reads as a real decision basis; otherwise what is wrong."""
    if not isinstance(reason, str):
        return "missing"
    words = re.findall(r"[A-Za-z][A-Za-z’']*", reason)
    if len(words) < MIN_REASON_WORDS:
        return f"fewer than {MIN_REASON_WORDS} words"
    low = [w.casefold() for w in words]
    if len(set(low)) < MIN_REASON_WORDS:
        return "repeats the same words"
    odd = [w for w in low if not re.search(r"[aeiouy]", w) or len(w) > 18
           or re.search(r"[^aeiouy\W\d_]{5,}", w)]
    if len(odd) * 3 > len(low):
        return "does not read as words"
    if len(set(low) & _BASIS_TERMS) < 2:
        return "does not give a decision basis (say what the place is and why it may stay)"
    return None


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


# --- allowlist --------------------------------------------------------------------

REQUIRED_KEYS = ("item", "phrase", "decision", "reviewer", "date", "source_url", "reason")
OPTIONAL_KEYS = ("legacy", "expires")
ALLOWLIST_KEYS = frozenset(REQUIRED_KEYS) | frozenset(OPTIONAL_KEYS)
DECISIONS = frozenset({"keep", "redact-pending"})
_REVIEWER_RE = re.compile(r"(?i)(?:source|critic|independent|privacy) reviewers?|owner")
_BANNED_ALONE = frozenset(squash(w) for w in (
    list(_STRONG_BEFORE) + list(_FARM_WORDS) + list(_STREET_TYPES) + list(_LANDMARKS)
    + list(_SECTION_WORDS) + ["informal settlement", "settlement", "village", "area", "town", "city"]
))
_ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def _parse_date(value):
    from datetime import date
    if not isinstance(value, str) or not _ISO_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def load_allowlist(path: Path = DEFAULT_ALLOWLIST, today=None) -> tuple[list[dict], list[str]]:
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
    return validate_allowlist(entries, today)


def validate_allowlist(entries: list, today=None) -> tuple[list[dict], list[str]]:
    from datetime import date
    today = today or date.today()
    errors: list[str] = []
    good: list[dict] = []
    for idx, entry in enumerate(entries):
        where = f"place allowlist entry {idx}"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        problems: list[str] = []
        extra = set(entry) - ALLOWLIST_KEYS
        if extra:
            problems.append(f"unknown keys {sorted(extra)}")
        missing = [k for k in REQUIRED_KEYS if not entry.get(k)]
        if missing:
            problems.append(f"missing {missing}")
        item, phrase = entry.get("item"), entry.get("phrase")
        if isinstance(item, str) and item:
            if "*" in item or not (re.fullmatch(r"day:\d{4}-\d{2}-\d{2}", item) or "day:" not in item):
                problems.append("item must be an exact item id or day:YYYY-MM-DD, no wildcards")
        elif "item" not in missing:
            problems.append("item must be a string")
        if isinstance(phrase, str) and phrase:
            if not squash(phrase):
                problems.append("phrase is empty")
            elif squash(phrase) in _BANNED_ALONE:
                problems.append("phrase may not be a single marker word; give the exact place phrase")
        elif "phrase" not in missing:
            problems.append("phrase must be a string")
        if entry.get("decision") and entry["decision"] not in DECISIONS:
            problems.append(f"decision must be one of {sorted(DECISIONS)}")
        rev = entry.get("reviewer")
        if rev and not (isinstance(rev, str) and _REVIEWER_RE.fullmatch(rev.strip())):
            problems.append("reviewer must be a role word (source, critic, independent or privacy reviewer(s), or owner)")
        d = _parse_date(entry.get("date")) if entry.get("date") else None
        if entry.get("date") and (d is None or d > today):
            problems.append("date must be an ISO date not in the future")
        url = entry.get("source_url")
        if url and not (isinstance(url, str) and re.match(r"https?://[^\s]+\Z", url)):
            problems.append("source_url must be an http(s) link")
        if entry.get("reason") is not None and "reason" not in missing:
            rp = reason_problem(entry.get("reason"))
            if rp:
                problems.append(f"reason {rp}")
        legacy = entry.get("legacy", False)
        if not isinstance(legacy, bool):
            problems.append("legacy must be true or false")
        needs_expiry = legacy is True or entry.get("decision") == "redact-pending"
        exp = entry.get("expires")
        if needs_expiry and not exp:
            problems.append("a legacy or redact-pending entry needs an expires date")
        if exp:
            e = _parse_date(exp)
            if e is None:
                problems.append("expires must be an ISO date")
            elif not needs_expiry:
                problems.append("expires is only for legacy or redact-pending entries")
            elif e < today:
                problems.append(f"expired on {exp}: redact the wording or renew with a reviewer decision")
        if problems:
            errors.append(f"{where} ({item!r}): " + "; ".join(problems))
        else:
            good.append({**entry, "item": item.strip(), "key": squash(phrase)})
    return good, errors


def _allowed(allow: list[dict], scope_id: str, phrase: str, used: set | None) -> bool:
    key = squash(phrase)
    for entry in allow:
        if entry["item"] == scope_id and entry["key"] == key:
            if used is not None:
                used.add((entry["item"], entry["key"]))
            return True
    return False


def _msg(label: str, field: str, hit: Hit) -> str:
    return (
        f"place_guard {label}: field {field}: sub-town place name ({hit.kind}) "
        f"\"{hit.phrase}\" in an item about a private person; redact it, or add a "
        f"reasoned entry to data/place_allowlist.json"
    )


def _field_hits(text: str, towns: Towns, is_place_field: bool) -> list[Hit]:
    markers = find_hits(text)
    bare = _bare_place_field_hits(text, towns) if is_place_field else _bare_text_hits(text, towns)
    return markers + _drop_overlaps(bare, markers)


def check_item(day: str, item: dict, allow: list[dict] | None = None,
               used: set | None = None, towns: Towns | None = None,
               vocab: set | None = None) -> list[str]:
    """One failure per matched phrase and field for a private-person item."""
    if not isinstance(item, dict):
        return []
    allow = allow or []
    towns = towns or default_towns()
    ident = item.get("id") if isinstance(item.get("id"), str) else "?"
    label = f"{day}/{ident}"
    fields = item_text_fields(item)
    if not item_involves_private_person(item):
        return []
    fails: list[str] = []
    flagged_keys: set = set()
    for field, text in fields:
        hits_here = _field_hits(text, towns, field == "place")
        if field in ("title", "summary"):
            hits_here = hits_here + _drop_overlaps(_headline_hits(text, towns), hits_here)
        for hit in hits_here:
            if hit.kind in (BARE_KIND,):
                flagged_keys.add(squash(hit.phrase))
            if not _allowed(allow, ident, hit.phrase, used):
                fails.append(_msg(label, field, hit))
    if isinstance(item.get("id"), str):
        slug = item["id"]
        markers = find_hits(slug, slug=True)
        blob = " ".join(s for _p, s in fields)
        bare = _drop_overlaps(_bare_slug_hits(slug, towns, blob, flagged_keys, vocab), markers)
        head = _drop_overlaps(_headline_hits(slug, towns, slug=True), markers + bare)
        for hit in markers + bare + head:
            if not _allowed(allow, ident, hit.phrase, used):
                fails.append(_msg(label, "id", hit))
    return fails


def check_day_summary(date: str, summary: str, items: list, allow: list[dict] | None = None,
                      used: set | None = None, towns: Towns | None = None) -> list[str]:
    """The day summary restates items: check it when the day, or the summary, is person-related.

    Allowlist entries for an item do not apply here: the summary needs its own
    entry with item "day:YYYY-MM-DD".
    """
    items = [i for i in (items or []) if isinstance(i, dict)]
    if not (is_person_item(summary) or any(item_involves_private_person(i) for i in items)):
        return []
    towns = towns or default_towns()
    fails = []
    hits_here = _field_hits(summary or "", towns, False)
    hits_here = hits_here + _drop_overlaps(_headline_hits(summary or "", towns), hits_here)
    for hit in hits_here:
        if not _allowed(allow or [], f"day:{date}", hit.phrase, used):
            fails.append(_msg(date, "day summary", hit))
    return fails


def check_catalog(catalog: dict, allow: list[dict] | None = None,
                  report_unused: bool = False, towns: Towns | None = None) -> list[str]:
    """Check every day summary and item. With report_unused, allowlist hygiene is checked too:
    stale entries, unknown items, and a source_url that is not one of the item's own sources."""
    allow = allow or []
    towns = towns or default_towns()
    used: set = set()
    fails: list[str] = list(towns.errors) if report_unused else []
    sources: dict = {}
    vocab = catalog_vocab(catalog)
    for day in (catalog or {}).get("days", []) or []:
        if not isinstance(day, dict):
            continue
        date = day.get("date") or "?"
        items = day.get("items") or []
        sources[f"day:{date}"] = set()
        fails.extend(check_day_summary(date, day.get("summary") or "", items, allow, used, towns))
        for item in items:
            if isinstance(item, dict):
                urls = {s.get("url") for s in (item.get("sources") or []) if isinstance(s, dict)}
                if isinstance(item.get("id"), str):
                    sources[item["id"]] = urls
                sources[f"day:{date}"] |= urls
                fails.extend(check_item(date, item, allow, used, towns, vocab))
    if report_unused:
        for entry in allow:
            known = sources.get(entry["item"])
            if known is None:
                fails.append(f"place allowlist: item {entry['item']!r} is not in the catalog")
            elif (entry["item"], entry["key"]) not in used:
                fails.append(
                    f"place allowlist: entry for {entry['item']!r} phrase "
                    f"{entry['phrase']!r} clears nothing (remove it)"
                )
            elif entry["source_url"] not in known:
                fails.append(
                    f"place allowlist: source_url for {entry['item']!r} is not one of that item's cited sources"
                )
    return fails
