"""Refuse internal working names in the public daily-sweep catalog (RFC-027).

The list stores hashes, like the site gate's list. Errors name the field, never
the matched term.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote

LIST_PATH = Path(__file__).resolve().parent / "catalog_internal_names.json"
TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
SEPARATOR_RE = re.compile(r"[\s_-]+")
MESSAGE = "internal name is not for the public catalog"


class InternalNamesError(ValueError):
    pass


def load_rules(path: Path | None = None) -> tuple[set[str], list[str]]:
    path = Path(path) if path is not None else LIST_PATH
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InternalNamesError("internal-names list is missing or unreadable") from exc
    if not isinstance(doc, dict):
        raise InternalNamesError("internal-names list is not an object")
    hashes = doc.get("blocked_sha256")
    allowed = doc.get("allowed_public_method_references")
    if (not isinstance(hashes, list) or not hashes
            or not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes)
            or not isinstance(allowed, list)
            or not all(isinstance(a, str) and a.strip() for a in allowed)):
        raise InternalNamesError("internal-names list has an invalid format")
    return set(hashes), allowed


def normalise(text: str) -> str:
    t = text if text.isascii() else unicodedata.normalize("NFKC", text)
    for _ in range(3):
        decoded = t
        if "&" in decoded:
            decoded = html.unescape(decoded)
        if "%" in decoded:
            decoded = unquote(decoded)
        if not decoded.isascii():
            decoded = unicodedata.normalize("NFKC", decoded)
        if decoded == t:
            break
        t = decoded
    if t.isascii():
        return t
    return "".join(ch for ch in t if unicodedata.category(ch) != "Cf")


def _word_char(ch: str) -> bool:
    return bool(ch) and ch.isalnum()


def contains_internal_name(text: str, rules: tuple[set[str], list[str]] | None = None) -> bool:
    hashes, allowed = rules if rules is not None else load_rules()
    t = normalise(text)
    for phrase in allowed:
        p = normalise(phrase)
        start = 0
        while True:
            i = t.find(p, start)
            if i < 0:
                break
            end = i + len(p)
            before = t[i - 1] if i else ""
            after = t[end] if end < len(t) else ""
            if not _word_char(before) and not _word_char(after):
                t = t[:i] + " | " + t[end:]
                start = i + 3
            else:
                start = i + 1
    folded = t.casefold()
    tokens = list(TOKEN_RE.finditer(folded))
    for i, tok in enumerate(tokens):
        words = [tok.group()]
        for j in range(i, len(tokens)):
            if j > i:
                between = folded[tokens[j - 1].end():tokens[j].start()]
                # Only short runs can form a listed phrase.
                if j - i >= 3 or not SEPARATOR_RE.fullmatch(between):
                    break
                words.append(tokens[j].group())
            phrase = " ".join(words)
            if hashlib.sha256(phrase.encode("utf-8")).hexdigest() in hashes:
                return True
    return False


def check_catalog(catalog: dict) -> list[str]:
    """Check every text value in the catalog, plus the link text readers see."""
    try:
        rules = load_rules()
    except InternalNamesError as exc:
        return [str(exc)]
    fails: list[str] = []
    seen: dict[str, bool] = {}

    def found(text: str) -> bool:
        if text not in seen:
            seen[text] = contains_internal_name(text, rules)
        return seen[text]

    def walk(value, label):
        if isinstance(value, str):
            if found(value):
                fails.append(f"{label}: {MESSAGE}")
        elif isinstance(value, dict):
            for key, child in value.items():
                safe = str(key)
                if found(safe):
                    safe = "?"
                    fails.append(f"{label}: {MESSAGE}")
                walk(child, f"{label}.{safe}")
        elif isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, f"{label}[{i}]")

    walk(catalog, "sweeps.json")
    if not isinstance(catalog, dict) or not isinstance(catalog.get("days"), list):
        return fails

    import sweeps
    for di, day in enumerate(catalog["days"]):
        if not isinstance(day, dict) or not isinstance(day.get("items"), list):
            continue
        for ii, item in enumerate(day["items"]):
            if not isinstance(item, dict) or not isinstance(item.get("sources"), list):
                continue
            for si, src in enumerate(item["sources"]):
                if not isinstance(src, dict):
                    continue
                if not isinstance(src.get("title"), str) or not isinstance(src.get("url"), str):
                    continue
                text = sweeps.source_link_text(item, src, day.get("date"))
                if found(text):
                    fails.append(
                        f"sweeps.json.days[{di}].items[{ii}].sources[{si}].link_text: {MESSAGE}"
                    )
    return fails
