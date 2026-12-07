"""Weekday check of the official SAPS crime-statistics release page (RFC-019).

Fetches https://www.saps.gov.za/services/crimestats.php over HTTPS, verified
against the reviewed CA bundle (never disabled). Records the check date on
`data/manifest.json` `quarterly_release_check.last_checked`. If a newer
official quarter than the pinned workbook is listed, sets
`newer_quarter_seen` and prints a FLAG line. It never retargets the workbook
pin, never rewrites `data/high_profile.json` or `data/media_gap.json`, and
never edits official-derived CSVs.

A weekday sweep run should invoke this script and include any
`last_checked` / `newer_quarter_seen` change on that day's sweep branch.
A new official quarter still needs a dedicated reviewed pin-bump change
and a named owner GO.

Usage: python pipeline/check_saps_release.py [--manifest PATH]
           [--html-file PATH] [--today YYYY-MM-DD] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import urllib.request

import fetch_official as fo
import fresh_pages as F
import verify_workbook as vw

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "data" / "manifest.json"
RELEASE_PAGE_URL = "https://www.saps.gov.za/services/crimestats.php"
SAST = ZoneInfo("Africa/Johannesburg")

# Financial-year quarterly pack, e.g. 2026-2027_-_2nd_Quarter_WEB.xlsx.
# Also accepts the typo "3nd" seen on an older SAPS filename.
QUARTER_RE = re.compile(
    r"(?P<y1>20\d{2})-(?P<y2>20\d{2})"
    r"[^/\s\"']*?"
    r"(?P<q>[1-4])(?:st|nd|rd|th)?"
    r"[_-]*Quarter",
    re.IGNORECASE,
)
PACK_EXT = (".xlsx", ".xlsm", ".xls", ".pdf", ".pptx", ".ppt")
EXIT_OK = 0
EXIT_NEWER = 10


class CheckError(Exception):
    """The release-page check could not be completed."""


@dataclass(frozen=True)
class QuarterRef:
    year_start: int
    year_end: int
    quarter: int
    url: str

    @property
    def key(self) -> tuple[int, int]:
        return (self.year_start, self.quarter)

    def label(self) -> str:
        return f"{self.year_start}-{self.year_end} Q{self.quarter}"


@dataclass
class CheckResult:
    today: date
    last_checked: str
    newer_quarter_seen: str | None
    newest: QuarterRef | None
    pinned: QuarterRef | None
    flagged: bool
    message: str
    manifest: dict


class _HrefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "a":
            return
        for name, value in attrs:
            if name.lower() == "href" and value:
                self.hrefs.append(value.strip())


def current_sast_date() -> date:
    """Calendar date in Africa/Johannesburg. Tests may replace this."""
    return F.current_sast_date()


def parse_quarter(url: str) -> QuarterRef | None:
    """Return a quarter reference if `url` looks like a SAPS quarterly pack."""
    if not isinstance(url, str) or not url.strip():
        return None
    path = urlparse(url).path
    match = QUARTER_RE.search(path)
    if not match:
        return None
    suffix = Path(path).suffix.lower()
    if suffix not in PACK_EXT:
        return None
    y1 = int(match.group("y1"))
    y2 = int(match.group("y2"))
    if y2 != y1 + 1:
        return None
    return QuarterRef(y1, y2, int(match.group("q")), url)


def extract_hrefs(html: str, base_url: str = RELEASE_PAGE_URL) -> list[str]:
    parser = _HrefParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception as exc:  # noqa: BLE001 - fail closed on unreadable markup
        raise CheckError(f"release page HTML could not be parsed: {exc}") from exc
    out = []
    seen: set[str] = set()
    for href in parser.hrefs:
        absolute = urljoin(base_url, href)
        if absolute not in seen:
            seen.add(absolute)
            out.append(absolute)
    return out


def listed_quarters(html: str, base_url: str = RELEASE_PAGE_URL) -> list[QuarterRef]:
    found: dict[tuple[int, int, str], QuarterRef] = {}
    for href in extract_hrefs(html, base_url):
        ref = parse_quarter(href)
        if ref is None:
            continue
        found[(ref.year_start, ref.quarter, ref.url)] = ref
    return sorted(found.values(), key=lambda r: (r.key, r.url))


def newest_quarter(refs: list[QuarterRef]) -> QuarterRef | None:
    if not refs:
        return None
    return max(refs, key=lambda r: r.key)


def fetch_release_page(
    url: str = RELEASE_PAGE_URL,
    cafile: Path = fo.DEFAULT_CAFILE,
    log_path: Path = fo.LOG_PATH,
    opener=None,
    timeout: int = 60,
) -> str:
    """Return the release-page body, or raise CheckError after logging a failure."""
    open_fn = urllib.request.urlopen if opener is None else opener
    try:
        with open_fn(url, context=fo.ssl_context(cafile), timeout=timeout) as resp:
            raw = resp.read()
    except Exception as exc:  # noqa: BLE001 - every failure is logged
        if fo._is_tls_error(exc):
            fo.log_failure("TLS", url, exc, log_path)
            raise CheckError(f"TLS error fetching {url}: {exc}") from exc
        fo.log_failure("download", url, exc, log_path)
        raise CheckError(f"download error fetching {url}: {exc}") from exc
    if not raw:
        raise CheckError(f"release page was empty: {url}")
    return raw.decode("utf-8-sig", errors="replace")


def load_manifest(path: Path | None = None) -> dict:
    target = DEFAULT_MANIFEST if path is None else path
    return vw.load_manifest(target)


def apply_check(
    html: str,
    manifest: dict,
    today: date | None = None,
    base_url: str = RELEASE_PAGE_URL,
) -> CheckResult:
    """Inspect release-page HTML and return an updated manifest copy.

    Does not write files. The workbook pin is left unchanged.
    """
    cap = today if today is not None else current_sast_date()
    q0 = manifest.get("quarterly_release_check") if isinstance(manifest, dict) else None
    period = q0.get("pinned_period") if isinstance(q0, dict) else ""
    if not isinstance(period, str) or not period.strip():
        raise CheckError("manifest quarterly_release_check is missing pinned_period")
    # Consistency with official layer period is enforced at site build time.
    # Here the recorded pin must stay internally consistent with the workbook.
    fails = F.validate_quarterly_check(manifest, period, today=cap)
    if fails:
        raise CheckError("manifest quarterly_release_check failed checks:\n" + "\n".join(fails))

    q = dict(manifest["quarterly_release_check"])
    pinned_url = q["workbook_url"]
    pinned = parse_quarter(pinned_url)
    if pinned is None:
        raise CheckError(f"pinned workbook URL is not a quarterly pack: {pinned_url}")

    refs = listed_quarters(html, base_url)
    if not refs:
        raise CheckError(
            "no SAPS quarterly pack links were found on the release page; "
            "last_checked was not moved"
        )

    newest = newest_quarter(refs)
    flagged = bool(newest and newest.key > pinned.key)
    previous = q.get("newer_quarter_seen")
    if flagged:
        seen = (
            f"{newest.label()} listed by SAPS"
        )
        # Once set, a later parse miss must not clear the flag (handled because
        # flagged is true here). Keep a previous description if it already
        # names this same quarter.
        if isinstance(previous, str) and newest.label() in previous:
            seen = previous
        message = (
            f"FLAG: a newer official SAPS quarter is listed: {newest.label()} "
            f"({newest.url}). Do not retarget the workbook pin on a sweep "
            "branch. A dedicated reviewed pin-bump change and a named owner "
            "GO are required. High-profile and media-vs-official pages were "
            "not rewritten."
        )
    else:
        # Do not auto-clear a previously recorded flag: a parse miss or a
        # temporary page change must not hide that a newer quarter was seen.
        if isinstance(previous, str) and previous.strip():
            seen = previous
            flagged = True
            message = (
                "FLAG: a newer official SAPS quarter was already recorded "
                f"({previous}); it is still on file. The pin is unchanged. "
                "High-profile and media-vs-official pages were not rewritten."
            )
        else:
            seen = None
            message = (
                "no newer official quarter listed; "
                f"newest pack on the page is {newest.label() if newest else 'none'}"
            )

    last_checked = cap.isoformat()
    existing = F.parse_date(q.get("last_checked"))
    if existing and existing > cap:
        raise CheckError(
            "recorded last_checked is after today in Africa/Johannesburg; "
            "refusing to move the stamp"
        )

    q["last_checked"] = last_checked
    q["newer_quarter_seen"] = seen
    # Pin fields stay exactly as they were.
    updated = json.loads(json.dumps(manifest))  # deep copy via JSON types
    updated["quarterly_release_check"] = q
    if updated["workbook"] != manifest["workbook"]:
        raise CheckError("internal error: check would retarget the workbook pin")
    if q["workbook_url"] != manifest["workbook"]["url"]:
        raise CheckError("internal error: check would retarget the workbook pin")
    if q["pinned_period"] != manifest["quarterly_release_check"]["pinned_period"]:
        raise CheckError("internal error: check would change the pinned period")

    return CheckResult(
        today=cap,
        last_checked=last_checked,
        newer_quarter_seen=seen,
        newest=newest,
        pinned=pinned,
        flagged=flagged,
        message=message,
        manifest=updated,
    )


def write_manifest(path: Path, manifest: dict) -> None:
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def format_report(result: CheckResult, written: bool) -> str:
    lines = [
        f"SAPS release check {result.today.isoformat()} (Africa/Johannesburg)",
        f"Release page: {RELEASE_PAGE_URL}",
        f"Pinned workbook: {result.pinned.url if result.pinned else '(unknown)'}",
        f"Newest quarter listed: {result.newest.label() if result.newest else '(none)'}",
        result.message,
        f"Recorded last_checked: {result.last_checked}"
        + ("" if written else " (not written)"),
        f"newer_quarter_seen: {result.newer_quarter_seen!r}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--html-file", type=Path, default=None,
                        help="Read this HTML file instead of fetching the live page")
    parser.add_argument("--today", default=None, help="Override the SAST date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="Print the result without writing")
    args = parser.parse_args(argv)

    today = None
    if args.today is not None:
        today = F.parse_date(args.today)
        if today is None:
            print("FAIL today is not a YYYY-MM-DD date", file=sys.stderr)
            return 1

    try:
        manifest = load_manifest(args.manifest)
        if args.html_file is not None:
            html = args.html_file.read_text(encoding="utf-8-sig")
        else:
            html = fetch_release_page()
        result = apply_check(html, manifest, today=today)
    except (CheckError, vw.WorkbookError, OSError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1

    written = False
    if not args.dry_run:
        write_manifest(args.manifest, result.manifest)
        written = True
    print(format_report(result, written=written))
    return EXIT_NEWER if result.flagged else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
