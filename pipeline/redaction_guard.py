"""Redaction guard for wording we write (RFC-012 privacy rule).

The owner's 30 November and 2 December 2026 rule, as amended by the owner on
10 December 2026, and the owner's decision of 15 December 2026 to keep the
10 December public-figure exemption (RFC-021): names and general locations
already published by a cited outlet may be used, with the source link and a fact
label. Everyone who is accused, arrested or granted bail is shown only by
initials or a description, unless they are a public figure such as a politician
or an official. Copied source headlines that name an accused politician or
official stay as published. Junior police officers are not public figures and
stay initials or description only. People convicted by a court may be named
unless that could identify a child victim. Adults who have died may be named;
child victims, including children who died, are never named. Incidental private
people stay redacted: children, home addresses and family members, including
where a cited outlet named them. Organised-crime figures are not named. Source
links are always kept; where an item is about a private person, an accused
person, a child or a child who died, the link text is the outlet and a date
only. The rules are applied through editorial review and independent privacy
review, with automated checks for children's details, addresses, family members
and places; this guard is one of the automated checks and does not itself
detect an accused person's name.

This guard fails closed on wording that:
  - names a child (a child or minor role word next to a personal name);
  - gives a home or street address;
  - names a family member (a family role word next to a personal name, or a
    named person's family member);
  - names an organised-crime figure (an organised-crime role next to a name).

It is applied to titles, places, summaries and display text we write, not to
an external source URL. Like minor_guard, it is necessary but not sufficient:
independent privacy review is still a fail-closed merge condition whenever a
private person is named.
"""
from __future__ import annotations

import re

import minor_guard

# Capitalised words that may follow a role word without being a personal name.
_NOT_A_NAME = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "of", "for", "to",
    "from", "with", "by", "as", "after", "before", "during", "while", "who",
    "were", "was", "are", "is", "had", "have", "has", "said", "says", "this",
    "that", "these", "those", "his", "her", "their", "its", "our",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
    "police", "saps", "npa", "ipid", "hawks", "court", "state", "province",
    "provincial", "national", "minister", "ministry", "department", "government",
    "gauteng", "limpopo", "mpumalanga", "kwazulu-natal", "eastern", "western",
    "northern", "north", "south", "free", "africa", "african", "cape",
    "protection", "services", "unit", "units", "act", "day", "month", "year",
    "years", "olds", "old", "aged", "home", "address", "addresses",
    "taken", "rescued", "being", "without", "involving", "both", "adult", "adults",
    "members", "member", "redacted", "stay", "appear", "appears", "named", "called",
    "killed", "wounded", "found", "abducted", "opened", "reported", "reports",
    "forcibly", "illegal", "initiation", "school", "schools", "cases", "missing",
    "person", "persons", "people", "civilian", "deceased", "victim", "victims",
    "suspect", "suspects", "consent", "parental", "among", "between", "against",
    "into", "under", "over", "about", "than", "then", "also", "only", "not", "no",
    "yes", "all", "some", "any", "many", "few", "more", "most", "other", "such",
    "when", "where", "which", "what", "how", "why", "them", "they", "he", "she",
    "we", "you", "it", "my", "your", "me", "him", "us", "there", "here",
    "been", "be", "do", "did", "does", "done", "can", "could", "will", "would",
    "should", "may", "might", "must", "got", "get", "getting", "went", "go",
    "going", "come", "came", "made", "make", "known", "recorded", "published",
    "charged", "arrested", "granted", "appeared", "sentenced", "convicted",
    "alleged", "suspected", "accused", "according", "following", "including",
    "using", "used", "seen", "left", "held", "hospitalised", "hospitalized",
    "hospital", "custody", "injured", "injuries", "serious", "safe",
})

# Ordinary crime-reporting verbs and similar wording, applied only when the
# token after a child role is entirely lowercase. Title-case names such as
# "Child Rose" still fail closed; "children rose" and "a boy died" do not.
_LOWERCASE_NAME_STOP = frozenset({
    "rose", "rise", "rises", "risen", "rising",
    "fell", "fall", "falls", "fallen", "falling",
    "dropped", "drop", "drops", "dropping",
    "increased", "increase", "increases", "increasing",
    "decreased", "decrease", "decreases", "decreasing",
    "declined", "decline", "declines", "declining",
    "climbed", "climb", "climbs", "climbing",
    "jumped", "jump", "jumps", "jumping",
    "surged", "surge", "surges", "surging",
    "grew", "grow", "grows", "grown", "growing",
    "survived", "survive", "survives", "surviving",
    "recovered", "recover", "recovers", "recovering",
    "escaped", "escape", "escapes", "escaping",
    "fled", "flee", "flees", "fleeing",
    "returned", "return", "returns", "returning",
    "sustained", "sustain", "sustains", "sustaining",
    "suffered", "suffer", "suffers", "suffering",
    "stayed", "stays", "staying",
    "lived", "lives", "living", "live",
    "attended", "attend", "attends", "attending",
    "appeared", "appear", "appears", "appearing",
    "testified", "testify", "testifies", "testifying",
    "needed", "need", "needs", "needing",
    "received", "receive", "receives", "receiving",
    "went", "gone", "goes",
    "leaves", "leaving", "leave",
    "comes", "coming",
    "became", "become", "becomes", "becoming",
    "remained", "remain", "remains", "remaining",
    "died", "die", "dies", "dying", "dead",
    "stabbed", "shot", "beaten", "assaulted", "raped", "kidnapped",
    "murdered", "attacked", "abused", "burned", "burnt", "drowned",
    "identified", "treated", "admitted", "discharged", "transferred",
    "referred", "confirmed", "announced", "stated",
    "stood", "stand", "stands", "standing",
    "sat", "sit", "sits", "sitting",
    "ran", "run", "runs", "running",
    "walked", "walk", "walks", "walking",
    "waited", "wait", "waits", "waiting",
    "asked", "ask", "asks", "asking",
    "told", "tell", "tells", "telling",
    "gave", "give", "gives", "given", "giving",
    "took", "take", "takes", "taking",
    "tried", "try", "tries", "trying", "attempted", "attempt", "attempts",
    "wanted", "want", "wants", "wanting",
    "helped", "help", "helps", "helping",
    "started", "start", "starts", "starting",
    "stopped", "stop", "stops", "stopping",
    "continued", "continue", "continues", "continuing",
    "happened", "happen", "happens", "occurred", "occur", "occurs",
    "included", "include", "includes", "including",
    "showed", "show", "shows", "shown", "showing",
    "later", "still", "now", "again", "today", "yesterday",
    "currently", "eventually", "subsequently", "already", "yet",
})

_NAME = r"(?P<name>[A-Z][a-z’'\-]+)"
# Child names also allow lowercase, ALL CAPS, and initials (e.g. "the boy sipho",
# "BOY SIPHO", "a girl, T. Nkosi"). Stopwords in _NOT_A_NAME, and for
# lowercase tokens _LOWERCASE_NAME_STOP, keep ordinary wording such as
# "children, home addresses", "21 children were rescued" or "children rose".
_CHILD_NAME = (
    r"(?P<name>(?:[A-Za-z]\.\s*)+[A-Za-z][A-Za-z’'\-]*|[A-Za-z][A-Za-z’'\-]+)"
)
_CHILD_ROLE = (
    r"child|children|kid|kids|boy|boys|girl|girls|baby|babies|toddler|toddlers|"
    r"infant|infants|minor|minors|learner|learners|pupil|pupils|schoolboy|"
    r"schoolboys|schoolgirl|schoolgirls|teen|teens|teenager|teenagers|initiate|initiates"
)
_FAMILY_ROLE = (
    r"wife|wives|husband|husbands|son|sons|daughter|daughters|stepson|stepdaughter|"
    r"mother|mothers|father|fathers|mom|mum|dad|parent|parents|brother|brothers|"
    r"sister|sisters|sibling|siblings|cousin|cousins|nephew|nephews|niece|nieces|"
    r"uncle|uncles|aunt|aunts|aunty|grandmother|grandfather|grandparent|grandparents|"
    r"grandson|grandsons|granddaughter|granddaughters|grandchild|grandchildren|"
    r"fiancé|fiancée|fiance|fiancee|girlfriend|boyfriend|partner|widow|widower|"
    r"relative|relatives|family"
)
_ORG_ROLE = (
    r"gang\s+(?:boss|bosses|leader|leaders|kingpin|kingpins|lord|lords|general|generals)|"
    r"kingpin|kingpins|crime\s+boss|crime\s+bosses|mob\s+boss|mob\s+bosses|"
    r"underworld\s+(?:figure|figures|boss|bosses|kingpin|kingpins)|"
    r"syndicate\s+(?:boss|bosses|leader|leaders|kingpin|kingpins)|"
    r"drug\s*lord|drug\s*lords|hitman|hitmen|gangster|gangsters|"
    r"mafia\s+(?:boss|bosses|don|dons)|cartel\s+(?:boss|bosses|leader|leaders)"
)
_GAP = r"(?:\s*,\s*|\s+(?:named|called)\s+|\s+\(\s*|\s+)"

_CHILD_NAMED_RE = re.compile(rf"\b(?:{_CHILD_ROLE})\b{_GAP}{_CHILD_NAME}", re.IGNORECASE)
_FAMILY_NAMED_RE = re.compile(rf"\b(?:{_FAMILY_ROLE})\b{_GAP}{_NAME}", re.IGNORECASE)
_FAMILY_OF_RE = re.compile(rf"\b(?:{_FAMILY_ROLE})\s+of\s+(?P<rest>[^.,;:()]{{0,80}})", re.IGNORECASE)
_POSSESSIVE_FAMILY_RE = re.compile(
    rf"\b[A-Z][a-z’'\-]+(?:’s|'s|’|')\s+(?:(?:late|young|eldest|youngest|older|younger)\s+)?(?:{_FAMILY_ROLE}|{_CHILD_ROLE})\b"
)
_ORG_NAMED_RE = re.compile(rf"\b(?:{_ORG_ROLE})\b{_GAP}{_NAME}", re.IGNORECASE)
_NAMED_ORG_RE = re.compile(
    rf"\b[A-Z][a-z’'\-]+(?:\s+[A-Z][a-z’'\-]+)*\s*,\s*(?:(?:an|a|the)\s+)?"
    rf"(?i:(?:(?:alleged|reputed|suspected|notorious|feared)\s+)?(?:{_ORG_ROLE}))\b",
)
_STREET_TYPE = (
    r"(?:Street|St|Str|Road|Rd|Avenue|Ave|Drive|Dr|Lane|Ln|"
    r"Crescent|Cres|Close|Way|Place|Pl|Boulevard|Blvd|"
    r"Terrace|Court|Ct|Complex|Cplx)\.?"
)
_STREET_RE = re.compile(
    r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Za-z][A-Za-z’'\-]+\s+){1,3}"
    + _STREET_TYPE + r"\b",
    re.IGNORECASE,
)
_UNIT_COMPLEX_RE = re.compile(
    r"\b(?:unit|flat|apartment|apt|suite)\s*(?:no\.?|number)?\s*\d+[A-Za-z]?\b"
    r"(?:\s*,)?\s+(?:[A-Za-z][A-Za-z’'\-]+\s+){0,3}"
    r"(?:complex|cplx|estate|flats|apartments)\b",
    re.IGNORECASE,
)
_ADDRESS_WORDS_RE = re.compile(
    r"(?i)\b(?:(?:lives|lived|living|resides|resided|residing)\s+at\s+(?:number\s+|no\.?\s*)?\d"
    r"|home\s+address\s*(?:is|was|:)"
    r"|erf\s*(?:no\.?\s*)?\d+"
    r"|stand\s+(?:no\.?|number)\s*\d+)"
)


def _named(match: re.Match) -> bool:
    name = match.group("name")
    return bool(name) and name[0].isupper() and name.casefold() not in _NOT_A_NAME


def _looks_like_person_name(name: str) -> bool:
    """True for a personal name, including lowercase, ALL CAPS, or initials.

    A purely lowercase token is not a name when it is an ordinary
    crime-reporting verb or similar wording ("children rose", "a boy died").
    Title-case or ALL-CAPS tokens still use only _NOT_A_NAME, so "Child Rose"
    and "BOY SIPHO" stay flagged.
    """
    if not name:
        return False
    tokens = re.findall(r"[A-Za-z][A-Za-z’'\-]*", name)
    if not tokens:
        return False
    lowercase_only = all(t.islower() for t in tokens) and "." not in name
    stop = _NOT_A_NAME | (_LOWERCASE_NAME_STOP if lowercase_only else frozenset())
    meaningful = [t for t in tokens if t.casefold() not in stop]
    if not meaningful:
        return False
    if all(len(t) == 1 for t in meaningful) and "." not in name:
        return False
    return True


def _any_named(rx: re.Pattern, text: str) -> bool:
    return any(_named(m) for m in rx.finditer(text))


def names_child(text: str) -> bool:
    return any(_looks_like_person_name(m.group("name")) for m in _CHILD_NAMED_RE.finditer(text))


def names_family(text: str) -> bool:
    if _POSSESSIVE_FAMILY_RE.search(text):
        return True
    if _any_named(_FAMILY_NAMED_RE, text):
        return True
    for m in _FAMILY_OF_RE.finditer(text):
        for word in m.group("rest").split()[:3]:
            word = word.strip("’'\"")
            if word[:1].isupper() and word.casefold() not in _NOT_A_NAME:
                return True
    return False


def gives_home_address(text: str) -> bool:
    return bool(_STREET_RE.search(text) or _UNIT_COMPLEX_RE.search(text) or _ADDRESS_WORDS_RE.search(text))


def names_organised_crime_figure(text: str) -> bool:
    return _any_named(_ORG_NAMED_RE, text) or bool(_NAMED_ORG_RE.search(text))


def scan_redactions(label: str, *parts: str) -> list[str]:
    """Return one failure per kind of redaction breach found in wording we wrote."""
    fails = []
    checks = (
        ("names a child", names_child),
        ("gives a home or street address", gives_home_address),
        ("names a family member", names_family),
        ("names an organised-crime figure", names_organised_crime_figure),
    )
    for what, fn in checks:
        for part in parts:
            text = minor_guard.normalise_separators(part or "")
            if text and fn(text):
                fails.append(f"{label}: {what} (redact under the privacy rule)")
                break
    return fails
