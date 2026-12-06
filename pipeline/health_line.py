"""Site-wide data-refresh health line (RFC-016).

The visible time comes from the latest daily-sweep compilation in
``data/sweeps.json`` (the edition date plus the parsed ``compiled_sast``
clock), not from the site-build date or the deploy clock.
"""
from __future__ import annotations

import re
from datetime import datetime
from html import escape as e
from zoneinfo import ZoneInfo

SAST = ZoneInfo("Africa/Johannesburg")
CADENCE = "weekday-daily"
DUE_HOUR = 18
GRACE_HOURS = 0
EXPECTED_TEXT = "Expected every weekday."
STALE_NOTE = "This is past the expected refresh."
SCRIPT_SRC = "/assets/health-line.js"
COMPILED_RE = re.compile(r"(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*SAST")


class HealthLineError(ValueError):
    """The sweep catalog does not yield a usable refresh time."""


def parse_compiled_sast(day_date: str, compiled_sast: str) -> datetime:
    """Combine a catalog date with a compiled_sast clock into a SAST datetime."""
    if not isinstance(day_date, str) or not day_date:
        raise HealthLineError("sweep day is missing a date")
    if not isinstance(compiled_sast, str) or not compiled_sast.strip():
        raise HealthLineError(f"{day_date}: missing compiled_sast")
    match = COMPILED_RE.search(compiled_sast)
    if not match:
        raise HealthLineError(
            f"{day_date}: compiled_sast is not a SAST time: {compiled_sast!r}"
        )
    hour = int(match.group("hour"))
    minute = int(match.group("minute"))
    if hour > 23 or minute > 59:
        raise HealthLineError(
            f"{day_date}: compiled_sast time is out of range: {compiled_sast!r}"
        )
    try:
        day = datetime.fromisoformat(day_date).date()
    except ValueError as exc:
        raise HealthLineError(f"sweep date is not YYYY-MM-DD: {day_date!r}") from exc
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=SAST)


def latest_sweep_refresh(catalog: dict, now: datetime | None = None) -> datetime:
    days = catalog.get("days") if isinstance(catalog, dict) else None
    if not days:
        raise HealthLineError("sweeps catalog has no days")
    now = now or datetime.now(SAST)
    stamps = []
    for day in days:
        when = parse_compiled_sast(day.get("date"), day.get("compiled_sast"))
        if when > now:
            raise HealthLineError(
                f"{when.date().isoformat()}: sweep compilation is in the future"
            )
        stamps.append(when)
    return max(stamps)


def iso_sast(when: datetime) -> str:
    return when.astimezone(SAST).isoformat(timespec="seconds")


def format_sast(when: datetime) -> str:
    local = when.astimezone(SAST)
    return f"{local.day} {local.strftime('%B %Y')}, {local.strftime('%H:%M')} SAST"


def markup(
    when: datetime,
    *,
    cadence: str = CADENCE,
    expected: str = EXPECTED_TEXT,
    due_hour: int = DUE_HOUR,
    grace_hours: int = GRACE_HOURS,
) -> str:
    iso = iso_sast(when)
    display = format_sast(when)
    bits = [
        f'<p class="health-line" id="data-health" role="status" data-refreshed="{e(iso)}"',
        f' data-cadence="{e(cadence)}"',
        f' data-due-hour="{due_hour}"' if cadence == "weekday-daily" else "",
        f' data-grace-hours="{grace_hours}">',
        '<span class="health-line-label">Data last refreshed</span> ',
        f'<time datetime="{e(iso)}">{e(display)}</time>.',
        f" {e(expected)}" if expected else "",
        f' <span class="health-line-stale-note">{e(STALE_NOTE)}</span></p>',
    ]
    return "".join(bits)


def script_tag() -> str:
    return f'<script src="{SCRIPT_SRC}" defer></script>'
