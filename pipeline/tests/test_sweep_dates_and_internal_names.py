"""RFC-027: masked links show the source's own date, and the public catalog
refuses internal working names. Unit examples are invented."""
import copy
import json
import re

import pytest

import internal_names
import popia_gate
import sweeps

MASKED = {
    "title": "Municipal water notice",
    "place": "Pretoria, Gauteng",
    "summary": "A man was arrested after the notice was issued.",
}
NEUTRAL = {"title": "Quarterly figures", "place": "South Africa", "summary": "The figures were released."}
URL = "https://www.news24.com/example-report"


def link(title, url=URL, **extra):
    return sweeps.source_link_text(MASKED, {"title": title, "url": url, **extra}, "2027-01-01")


@pytest.mark.parametrize("title, expected", [
    ("Example News (@ExampleNews, 31 December 2026)", "Example News (@ExampleNews), 31 December 2026"),
    ("Example News (31 December 2026)", "news24.com, 31 December 2026"),
    ("Example News, 31 Dec 2026", "Example News, 31 December 2026"),
    ("Example News, 18 Nov 2026, 22:57 SAST", "Example News, 18 November 2026"),
    ("Example News (December 31, 2026)", "Example News, 31 December 2026"),
    ("Example News (2026-12-31)", "news24.com, 31 December 2026"),
    ("Example News [3 Sept 2026]", "news24.com, 3 September 2026"),
])
def test_title_date_is_used(title, expected):
    assert link(title) == expected


@pytest.mark.parametrize("field", ["date", "source_date", "published", "published_date", "published_at"])
def test_recorded_date_field_is_used(field):
    assert link("Example News", **{field: "2026-12-30"}) == "Example News, 30 December 2026"


def test_timestamp_and_written_date_fields():
    assert link("Example News", published_at="2026-12-30T23:10:00+02:00") == "Example News, 30 December 2026"
    assert link("Example News", published="30 December 2026") == "Example News, 30 December 2026"


def test_date_precedence():
    dated_url = "https://www.news24.com/2026-12-29-example"
    title = "Example News (31 December 2026)"
    assert link(title, dated_url) == "news24.com, 29 December 2026"
    assert link(title, dated_url, date="2026-12-28") == "news24.com, 28 December 2026"
    assert link(title, date="not a date") == "news24.com, 31 December 2026"


@pytest.mark.parametrize("title", [
    "Example News",
    "Example News (30 February 2027)",
    "Flooding on 3 December 2026 affected several example homes",
])
def test_edition_fallback_only_without_a_source_date(title):
    got = link(title)
    assert got.endswith(", 1 January 2027 edition")


def test_unmasked_and_private_headline_behaviour_is_unchanged():
    src = {"title": "Example News (@ExampleNews, 31 December 2026)", "url": URL}
    assert sweeps.source_link_text(NEUTRAL, src, "2027-01-01") == src["title"]
    got = link("Court hears Jane Example bail appeal (31 December 2026)")
    assert got == "news24.com, 31 December 2026"
    assert "Jane" not in got and "Example bail" not in got


@pytest.mark.parametrize("title, expected", [
    ("Example News (@ExampleNews, undated)", "Example News (@ExampleNews), 1 January 2027 edition"),
    ("Example News (@ExampleNews, 31 December 2026", "Example News (@ExampleNews), 31 December 2026"),
    ("Example News), report", "Example News, 1 January 2027 edition"),
    ("Example News (Regional desk), report", "Example News (Regional desk), 1 January 2027 edition"),
    ("Example News [Regional, report", "Example News [Regional], 1 January 2027 edition"),
    ("((, report", "news24.com, 1 January 2027 edition"),
])
def test_masked_link_brackets_are_balanced(title, expected):
    assert link(title) == expected


# Reversed so the repository does not repeat internal names outside the hashed list.
BLOCKED = [n[::-1] for n in [
    "suvaC",
    "BTK",
    "sunaJ",
    "namrenroC",
    "naissaC",
    "teoBgnaG",
    "hctaWaideM",
    "hctaWeciloP",
    "hctaWodnoZ",
    "tob AS hctaWemirC",
    "toB korG",
]]


def catalog_with(field=None, value=None):
    item = {
        "id": "2027-01-01-water-notice",
        "kind": "news",
        "title": "Municipal water notice",
        "place": "Pretoria, Gauteng",
        "summary": "A man was arrested after the water notice was issued.",
        "sources": [{"title": "Example News (31 December 2026)", "url": URL}],
    }
    day = {
        "date": "2027-01-01",
        "compiled_sast": "2027-01-01 06:00",
        "summary": "A municipal water notice was issued.",
        "items": [item],
    }
    catalog = {"version": 1, "disclaimer": sweeps.DISCLAIMER, "days": [day]}
    if field in {"title", "summary", "place"}:
        item[field] = value
    elif field == "day":
        day["summary"] = value
    elif field == "source":
        item["sources"][0]["title"] = value
    elif field == "link_text":
        item["link_text"] = value
    return catalog


def name_fails(fails):
    return [f for f in fails if internal_names.MESSAGE in f]


def test_every_required_name_is_listed():
    import hashlib
    hashes, _ = internal_names.load_rules()
    assert hashes == {hashlib.sha256(n.casefold().encode()).hexdigest() for n in BLOCKED}
    assert sweeps.validate(catalog_with()) == []


@pytest.mark.parametrize("name", BLOCKED)
@pytest.mark.parametrize("field", ["title", "summary", "place", "day", "source", "link_text"])
def test_internal_names_are_refused_in_public_fields(name, field):
    for variant in (name, name.lower(), name.upper()):
        fails = sweeps.validate(catalog_with(field, f"Reported by ({variant}), with details."))
        found = name_fails(fails)
        assert found, field
        assert all(name.casefold() not in f.casefold() for f in found)


@pytest.mark.parametrize("text", [
    ", ".join(w[::-1] for w in [
        "tuocS", "eriW", "yvaeH", "rotuT", "reppihS", "rotadilaV", "stegguN",
    ]) + " and empty notices.",
    "CrimeWatch SA publishes the figures.",
    "The media watched the police station.",
])
def test_ordinary_words_and_public_product_name_are_allowed(text):
    assert not name_fails(sweeps.validate(catalog_with("summary", text)))


def test_matching_uses_whole_words():
    name = BLOCKED[0]
    assert not internal_names.contains_internal_name("pre" + name + "post")
    assert not internal_names.contains_internal_name(name + "ian")
    assert internal_names.contains_internal_name(name + "'s report")
    assert internal_names.contains_internal_name("example-" + name + "-item")
    assert internal_names.contains_internal_name("example_" + name)


def test_encoded_names_and_links_are_checked():
    name = BLOCKED[0]
    encoded = "".join(f"&#{ord(ch)};" for ch in name)
    assert name_fails(sweeps.validate(catalog_with("summary", encoded)))
    zero = name[:2] + "\u200b" + name[2:]
    assert name_fails(sweeps.validate(catalog_with("title", zero)))
    multi = BLOCKED[-1].replace(" ", "\n  ")
    assert name_fails(sweeps.validate(catalog_with("place", multi)))
    c = catalog_with()
    c["days"][0]["items"][0]["sources"][0]["url"] = "https://www.news24.com/%" + format(ord(name[0]), "02X") + name[1:]
    assert name_fails(sweeps.validate(c))
    c = catalog_with()
    c["days"][0]["items"][0]["id"] = name
    found = name_fails(sweeps.validate(c))
    assert found
    assert all(name.casefold() not in f.casefold() for f in found)


@pytest.mark.parametrize("allowed", internal_names.load_rules()[1])
def test_exact_public_method_reference_is_allowed(allowed):
    assert not name_fails(sweeps.validate(catalog_with("source", allowed)))
    extra = allowed + " and " + BLOCKED[6]
    assert name_fails(sweeps.validate(catalog_with("summary", extra)))
    assert name_fails(sweeps.validate(catalog_with("summary", BLOCKED[6] + " published a report")))


def test_privacy_gate_also_checks_the_catalog(tmp_path):
    path = tmp_path / "sweeps.json"
    path.write_text(json.dumps(catalog_with()), encoding="utf-8")
    assert popia_gate.check_sweep_internal_names(tmp_path) == []
    path.write_text(json.dumps(catalog_with("summary", "Seen by " + BLOCKED[1])), encoding="utf-8")
    assert name_fails(popia_gate.check_sweep_internal_names(tmp_path))


@pytest.mark.parametrize("content", [None, "not json", "{}", '{"blocked_sha256": [], "allowed_public_method_references": []}'])
def test_missing_or_invalid_list_fails_closed(tmp_path, monkeypatch, content):
    path = tmp_path / "list.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(internal_names, "LIST_PATH", path)
    fails = sweeps.validate(catalog_with())
    assert any("internal-names list" in f for f in fails)


def balanced(text):
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for ch in text:
        if ch in pairs.values():
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack


def test_current_catalog_passes_names_check_and_uses_source_dates():
    """Dependency test on the real committed catalog."""
    catalog = json.loads(sweeps.DEFAULT_CATALOG.read_text(encoding="utf-8"))
    original = copy.deepcopy(catalog)
    assert internal_names.check_catalog(catalog) == []
    assert sweeps.validate(catalog) == []
    assert popia_gate.check_sweep_internal_names(sweeps.DEFAULT_CATALOG.parent) == []

    months = ("January February March April May June July August September October November December").split()
    month_pattern = "|".join(sorted({m for m in months} | {m[:3] for m in months} | {"Sept"}, key=len, reverse=True))
    date_pattern = re.compile(rf"\b(\d{{1,2}}) ({month_pattern}) (20\d{{2}})\b")
    lookup = {}
    for i, m in enumerate(months, 1):
        lookup[m] = lookup[m[:3]] = i
    lookup["Sept"] = 9

    def recorded(src):
        for key in ("date", "source_date", "published", "published_date", "published_at"):
            value = src.get(key)
            if isinstance(value, str) and re.match(r"20\d\d-\d\d-\d\d", value):
                return tuple(int(x) for x in value[:10].split("-"))
        url = src["url"]
        for pattern in (r"(?<!\d)(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?!\d)",
                        r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)"):
            m = re.search(pattern, url)
            if m:
                return tuple(int(x) for x in m.groups())
        m = date_pattern.search(src["title"])
        if m:
            return int(m.group(3)), lookup[m.group(2)], int(m.group(1))
        return None

    payload = sweeps.payload(catalog)
    shown_payload = {
        (d["date"], it["id"], i): s["title"]
        for d in payload["days"] for it in d["items"] for i, s in enumerate(it["sources"])
    }
    checked = 0
    for day in catalog["days"]:
        y, mo, d = (int(x) for x in day["date"].split("-"))
        edition = f"{d} {months[mo - 1]} {y} edition"
        for item in day["items"]:
            for i, src in enumerate(item["sources"]):
                shown = sweeps.source_link_text(item, src, day["date"])
                assert shown == shown_payload[(day["date"], item["id"], i)]
                assert not internal_names.contains_internal_name(shown), item["id"]
                if not sweeps.masks_link_text(item):
                    assert shown == src["title"], item["id"]
                    continue
                checked += 1
                assert balanced(shown), item["id"]
                own = recorded(src)
                if own is not None:
                    assert not shown.endswith(" edition"), item["id"]
                    expected = f"{own[2]} {months[own[1] - 1]} {own[0]}"
                    assert shown.endswith(", " + expected), item["id"]
                else:
                    assert shown.endswith(", " + edition), item["id"]
    assert checked > 0
    assert catalog == original

    # The same catalog, with one invented parenthesis case added to a copy.
    extra = copy.deepcopy(catalog)
    item = {
        **MASKED,
        "id": "invented-parenthesis-case",
        "kind": "x-pulse",
        "sources": [{"title": "SAPS (@SAPoliceService, 31 December 2026)",
                     "url": "https://x.com/SAPoliceService/status/1"}],
    }
    extra["days"][0]["items"].append(item)
    assert internal_names.check_catalog(extra) == []
    rendered = sweeps.payload(extra)["days"][0]["items"][-1]["sources"][0]
    assert rendered == {
        "title": "SAPS (@SAPoliceService), 31 December 2026",
        "url": "https://x.com/SAPoliceService/status/1",
    }
    assert balanced(rendered["title"])
