"""RFC-016: site-wide data-refresh health line."""
from __future__ import annotations

from datetime import datetime

import hashlib
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_site as bs
import health_line as H
import site_gate as sg
import sweeps as sw

ROOT = bs.ROOT
JS = ROOT / "site_assets" / "health-line.js"
PAGES = [
    "index.html",
    "heat-map/index.html",
    "trends/index.html",
    "stations/index.html",
    "high-profile/index.html",
    "media-gap/index.html",
    "daily-sweeps/index.html",
    "method/index.html",
    "privacy/index.html",
    "404.html",
]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("health-site") / "site")


def test_parse_compiled_sast_accepts_about_prefix():
    got = H.parse_compiled_sast("2026-12-04", "about 06:00 SAST")
    assert H.iso_sast(got) == "2026-12-04T06:00:00+02:00"
    assert H.format_sast(got) == "4 December 2026, 06:00 SAST"


def test_parse_compiled_sast_fails_closed_on_bad_input():
    with pytest.raises(H.HealthLineError):
        H.parse_compiled_sast("2026-12-04", "late morning")
    with pytest.raises(H.HealthLineError):
        H.parse_compiled_sast("2026-12-04", "")
    with pytest.raises(H.HealthLineError):
        H.parse_compiled_sast("04/12/2026", "06:00 SAST")
    with pytest.raises(H.HealthLineError):
        H.parse_compiled_sast("2026-12-04", "about 25:00 SAST")


def test_latest_sweep_is_the_newest_catalog_day_not_list_order():
    catalog = {
        "days": [
            {"date": "2026-12-04", "compiled_sast": "about 06:00 SAST"},
            {"date": "2026-12-05", "compiled_sast": "about 05:56 SAST"},
            {"date": "2026-11-20", "compiled_sast": "about 17:25 SAST"},
        ]
    }
    now = datetime(2026, 12, 5, 12, 0, tzinfo=H.SAST)
    got = H.latest_sweep_refresh(catalog, now=now)
    assert H.iso_sast(got) == "2026-12-05T05:56:00+02:00"


def test_latest_sweep_fails_when_catalog_empty():
    with pytest.raises(H.HealthLineError):
        H.latest_sweep_refresh({"days": []})


def test_health_line_uses_latest_sweep_not_build_date(site, monkeypatch, tmp_path):
    monkeypatch.setenv("CW_BUILD_DATE", "2026-01-15")
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    built = bs.build(tmp_path / "dated")
    refreshed = H.latest_sweep_refresh(sw.load())
    iso = H.iso_sast(refreshed)
    expected = H.markup(refreshed)
    assert iso != "2026-01-15T00:00:00+02:00"
    manifest = json.loads((built / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["data_refreshed_sast"] == iso
    assert manifest["data_cadence"] == "weekday-daily"
    assert manifest["last_updated"] == "15 January 2026 (SAST)"
    for rel in PAGES:
        html = (built / rel).read_text(encoding="utf-8")
        assert expected in html
        assert f'data-refreshed="{iso}"' in html
        assert "15 January 2026" in html  # banner last-updated is the build date
        assert iso in html
        assert H.script_tag() in html
        assert 'data-cadence="weekday-daily"' in html
        assert "Expected every weekday." in html


def test_generated_site_health_line_matches_catalog(site):
    refreshed = H.latest_sweep_refresh(sw.load())
    expected = H.markup(refreshed)
    for rel in PAGES:
        html = (site / rel).read_text(encoding="utf-8")
        assert expected in html
        assert H.script_tag() in html
    css = (site / "assets" / "site.css").read_text(encoding="utf-8")
    assert ".health-line--stale" in css
    js = (site / "assets" / "health-line.js").read_text(encoding="utf-8")
    assert js == JS.read_text(encoding="utf-8")
    assert "fetch(" not in js
    assert "XMLHttpRequest" not in js
    assert "https://" not in js


def test_gate_fails_if_health_line_missing_or_wrong_time(site, tmp_path):
    dst = tmp_path / "copy"
    shutil.copytree(site, dst)
    assert sg.check_health_line(dst) == []
    html = (dst / "index.html").read_text(encoding="utf-8")
    (dst / "index.html").write_text(html.replace(H.markup(H.latest_sweep_refresh(sw.load())), ""), encoding="utf-8")
    fails = sg.check_health_line(dst)
    assert any("index.html: missing or incorrect site-wide health line" in f for f in fails), fails
    # Restore, then tamper the timestamp to a build-clock-like value.
    shutil.rmtree(dst)
    shutil.copytree(site, dst)
    html = (dst / "index.html").read_text(encoding="utf-8")
    iso = H.iso_sast(H.latest_sweep_refresh(sw.load()))
    (dst / "index.html").write_text(html.replace(iso, "2026-01-15T00:00:00+02:00"), encoding="utf-8")
    fails = sg.check_health_line(dst)
    assert any("latest sweep compilation time" in f for f in fails), fails


def test_latest_sweep_rejects_a_future_dated_entry():
    now = datetime(2026, 12, 5, 22, 0, tzinfo=H.SAST)
    catalog = {
        "days": [
            {"date": "2026-12-04", "compiled_sast": "about 06:00 SAST"},
            {"date": "2026-12-06", "compiled_sast": "about 06:00 SAST"},
        ]
    }
    with pytest.raises(H.HealthLineError, match="future"):
        H.latest_sweep_refresh(catalog, now=now)
    later_today = {
        "days": [{"date": "2026-12-05", "compiled_sast": "about 22:01 SAST"}]
    }
    with pytest.raises(H.HealthLineError, match="future"):
        H.latest_sweep_refresh(later_today, now=now)


def test_check_site_runs_check_health_line(tmp_path, monkeypatch):
    """Removing the check_health_line call from check_site must fail this test."""
    sentinel = "SENTINEL-HEALTH-LINE-MISSING"
    seen = {}

    def fake(site):
        seen["site"] = Path(site)
        return [sentinel]

    monkeypatch.setattr(sg, "check_health_line", fake)
    fails = sg.check_site(tmp_path, private_names=[])
    assert seen.get("site") == tmp_path
    assert sentinel in fails


def test_jekyll_config_still_excludes_changes(site):
    cfg = (site / "_config.yml").read_text(encoding="utf-8")
    assert "changes/" in cfg
    assert "tests/" in cfg


def test_health_line_js_cadence(tmp_path):
    runner = tmp_path / "run.js"
    runner.write_text(
        """
const fs = require("fs");
const vm = require("vm");
const context = { window: {}, document: undefined, globalThis: undefined };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), context);
const H = context.WatchHealthLine;
function sast(y, m, d, h, min) { return H.fromSast(y, m - 1, d, h, min); }
const fri = sast(2026, 12, 4, 6, 0);
const cases = [
  ["Fri 18:00", sast(2026, 12, 4, 18, 0), false],
  ["Sat 18:00", sast(2026, 12, 5, 18, 0), false],
  ["Sun 18:00", sast(2026, 12, 6, 18, 0), false],
  ["Mon 17:59", sast(2026, 12, 7, 17, 59), false],
  ["Mon 18:00", sast(2026, 12, 7, 18, 0), true],
];
for (const [name, now, want] of cases) {
  const got = H.isStale(fri, "weekday-daily", 18, 0, now);
  if (got !== want) {
    console.error(name, "got", got, "want", want);
    process.exit(1);
  }
}
const pw = new Date("2026-12-05T11:19:42+02:00");
if (H.isStale(pw, "nightly", 18, 6, new Date("2026-12-06T17:19:41+02:00"))) process.exit(2);
if (!H.isStale(pw, "nightly", 18, 6, new Date("2026-12-06T17:19:42+02:00"))) process.exit(3);
if (H.isStale(fri, "", 18, 0, new Date("2027-01-01T00:00:00+02:00"))) process.exit(4);
console.log("ok");
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["node", str(runner), str(JS)],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "ok" in result.stdout


HEALTH_LINE_JS_SHA256 = "13b0de885e0c6d225c07789da19987e960b9334fb62203344ffebf167d85c7e4"

LIMITED_JS_BAN = (
    "fetch(",
    "XMLHttpRequest",
    "WebSocket",
    "sendBeacon",
    "localStorage",
    "sessionStorage",
    "indexedDB",
    "document.cookie",
    "cookieStore",
    "import(",
)
ALLOWED_JS = {
    "assets/health-line.js",
    "assets/map.js",
    "assets/map-data.js",
    "assets/sweeps.js",
    "assets/sweeps-data.js",
    "assets/trends.js",
    "assets/trends-data.js",
    "assets/stations.js",
    "assets/stations-data.js",
}


def _visible(markup: str) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", markup, flags=re.I | re.S)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


def test_health_line_js_is_limited(site):
    """Health-line JS stays limited: one self-hosted file, no network/cookies/storage, date visible with JS off.

    CrimeWatch already ships map and daily-sweep scripts; those stay on their
    allowlist. This test fails if a further JS file is added or if health-line.js
    gains network, cookie or storage use.
    """
    js_files = {p.relative_to(site).as_posix() for p in site.rglob("*.js") if p.is_file()}
    assert js_files == ALLOWED_JS
    js_bytes = (site / "assets" / "health-line.js").read_bytes()
    assert hashlib.sha256(js_bytes).hexdigest() == HEALTH_LINE_JS_SHA256
    js = js_bytes.decode("utf-8")
    for token in LIMITED_JS_BAN:
        assert token not in js, token
    assert "https://" not in js
    for rel in PAGES:
        page = (site / rel).read_text(encoding="utf-8")
        assert H.script_tag() in page
        assert page.lower().count("<script") >= 1
        for m in re.finditer(r"<script\b[^>]*>", page, flags=re.I):
            tag = m.group(0)
            assert "src=" in tag.lower()
            assert "http://" not in tag and "https://" not in tag
        vis = _visible(page)
        assert "Data last refreshed" in vis, rel
        times = re.findall(r"<time\b[^>]*>(.*?)</time>", page, flags=re.I | re.S)
        assert times, rel
        for stamp in times:
            stamp = html.unescape(re.sub(r"<[^>]+>", "", stamp)).strip()
            if "SAST" in stamp:
                assert stamp in vis, (rel, stamp)
    method = (site / "method" / "index.html").read_text(encoding="utf-8")
    assert "one self-hosted script that only shows how fresh the page is; it makes no network calls and sets no cookies or storage; the date shows without it." in _visible(method)
    css = (site / "assets" / "site.css").read_text(encoding="utf-8")
    assert re.search(r"\.health-line\s*\{[^}]*display\s*:\s*none", css) is None
