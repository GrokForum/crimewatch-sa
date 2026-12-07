"""RFC-019: weekday SAPS quarterly-release re-check."""
import copy
import json
from datetime import date
from pathlib import Path

import pytest

import check_saps_release as csr
import fresh_pages as F
import verify_workbook as vw

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "saps_release"
MANIFEST = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
HP_TEXT = (ROOT / "data" / "high_profile.json").read_text(encoding="utf-8")
MG_TEXT = (ROOT / "data" / "media_gap.json").read_text(encoding="utf-8")
TODAY = date(2026, 12, 7)


def _html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _copy_tree(tmp_path: Path) -> tuple[Path, Path, Path]:
    manifest = tmp_path / "manifest.json"
    hp = tmp_path / "high_profile.json"
    mg = tmp_path / "media_gap.json"
    manifest.write_text(json.dumps(MANIFEST, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    hp.write_text(HP_TEXT, encoding="utf-8")
    mg.write_text(MG_TEXT, encoding="utf-8")
    return manifest, hp, mg


def test_parse_quarter_from_pinned_and_variants():
    pinned = MANIFEST["workbook"]["url"]
    ref = csr.parse_quarter(pinned)
    assert ref is not None
    assert ref.key == (2026, 2)
    assert csr.parse_quarter(
        "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_3rd_Quarter_WEB.xlsx"
    ).key == (2026, 3)
    # Typo seen on an older SAPS filename.
    assert csr.parse_quarter(
        "https://www.saps.gov.za/services/downloads/2023-2024_-_3nd_Quarter_WEB.pdf"
    ).key == (2023, 3)
    assert csr.parse_quarter(
        "https://www.saps.gov.za/services/downloads/2026/Postponement-of-crime-statistics-release-for-the-first-quarter-letter.pdf"
    ) is None
    assert csr.parse_quarter("https://www.saps.gov.za/services/crimestats.php") is None
    assert csr.parse_quarter("") is None


def test_current_page_moves_last_checked_only(tmp_path):
    manifest_path, hp, mg = _copy_tree(tmp_path)
    hp_before = hp.read_bytes()
    mg_before = mg.read_bytes()
    pin_before = copy.deepcopy(MANIFEST["workbook"])
    result = csr.apply_check(_html("current.html"), MANIFEST, today=TODAY)
    assert result.flagged is False
    assert result.last_checked == "2026-12-07"
    assert result.newer_quarter_seen is None
    assert result.newest.key == (2026, 2)
    assert "FLAG:" not in result.message
    csr.write_manifest(manifest_path, result.manifest)
    written = vw.load_manifest(manifest_path)
    assert written["workbook"] == pin_before
    assert written["quarterly_release_check"]["last_checked"] == "2026-12-07"
    assert written["quarterly_release_check"]["newer_quarter_seen"] is None
    assert written["quarterly_release_check"]["workbook_url"] == pin_before["url"]
    assert written["quarterly_release_check"]["pinned_period"] == "Jul–Sep 2026"
    assert hp.read_bytes() == hp_before
    assert mg.read_bytes() == mg_before
    assert F.validate_quarterly_check(written, "Jul–Sep 2026", today=TODAY) == []


def test_newer_quarter_is_flagged_and_does_not_retarget(tmp_path):
    manifest_path, hp, mg = _copy_tree(tmp_path)
    hp_before = hp.read_bytes()
    mg_before = mg.read_bytes()
    result = csr.apply_check(_html("newer.html"), MANIFEST, today=TODAY)
    assert result.flagged is True
    assert result.last_checked == "2026-12-07"
    assert result.newest.key == (2026, 3)
    assert "FLAG:" in result.message
    assert "not rewritten" in result.message
    assert "2026-2027 Q3" in result.newer_quarter_seen
    csr.write_manifest(manifest_path, result.manifest)
    written = vw.load_manifest(manifest_path)
    assert written["workbook"] == MANIFEST["workbook"]
    assert written["workbook"]["sha256"] == MANIFEST["workbook"]["sha256"]
    assert written["workbook"]["url"] == MANIFEST["workbook"]["url"]
    assert written["quarterly_release_check"]["workbook_url"] == MANIFEST["workbook"]["url"]
    assert written["quarterly_release_check"]["pinned_period"] == "Jul–Sep 2026"
    assert written["quarterly_release_check"]["newer_quarter_seen"] == result.newer_quarter_seen
    assert hp.read_bytes() == hp_before
    assert mg.read_bytes() == mg_before


def test_empty_page_fails_closed_and_does_not_write(tmp_path):
    manifest_path, hp, mg = _copy_tree(tmp_path)
    before = manifest_path.read_bytes()
    with pytest.raises(csr.CheckError, match="no SAPS quarterly pack links"):
        csr.apply_check(_html("empty.html"), MANIFEST, today=TODAY)
    assert manifest_path.read_bytes() == before
    assert hp.read_text(encoding="utf-8") == HP_TEXT
    assert mg.read_text(encoding="utf-8") == MG_TEXT


def test_cli_dry_run_does_not_write(tmp_path):
    manifest_path, _, _ = _copy_tree(tmp_path)
    before = manifest_path.read_bytes()
    code = csr.main([
        "--manifest", str(manifest_path),
        "--html-file", str(FIXTURES / "current.html"),
        "--today", "2026-12-07",
        "--dry-run",
    ])
    assert code == csr.EXIT_OK
    assert manifest_path.read_bytes() == before


def test_cli_writes_and_flags_newer(tmp_path, capsys):
    manifest_path, hp, mg = _copy_tree(tmp_path)
    hp_before = hp.read_bytes()
    code = csr.main([
        "--manifest", str(manifest_path),
        "--html-file", str(FIXTURES / "newer.html"),
        "--today", "2026-12-07",
    ])
    assert code == csr.EXIT_NEWER
    out = capsys.readouterr().out
    assert "FLAG:" in out
    written = vw.load_manifest(manifest_path)
    assert written["quarterly_release_check"]["last_checked"] == "2026-12-07"
    assert written["workbook"] == MANIFEST["workbook"]
    assert hp.read_bytes() == hp_before
    assert mg.read_text(encoding="utf-8") == MG_TEXT


def test_cli_current_page_exit_ok(tmp_path, capsys):
    manifest_path, _, _ = _copy_tree(tmp_path)
    code = csr.main([
        "--manifest", str(manifest_path),
        "--html-file", str(FIXTURES / "current.html"),
        "--today", "2026-12-07",
    ])
    assert code == csr.EXIT_OK
    out = capsys.readouterr().out
    assert "FLAG:" not in out
    assert "2026-12-07" in out


def test_existing_flag_is_not_cleared_on_current_page():
    m = copy.deepcopy(MANIFEST)
    m["quarterly_release_check"]["last_checked"] = "2026-12-04"
    m["quarterly_release_check"]["newer_quarter_seen"] = "2026-2027 Q3 listed by SAPS"
    result = csr.apply_check(_html("current.html"), m, today=TODAY)
    assert result.flagged is True
    assert result.newer_quarter_seen == "2026-2027 Q3 listed by SAPS"
    assert result.manifest["workbook"] == MANIFEST["workbook"]
    assert "FLAG:" in result.message


def test_future_today_is_rejected(tmp_path):
    manifest_path, _, _ = _copy_tree(tmp_path)
    before = manifest_path.read_bytes()
    with pytest.raises(csr.CheckError, match="future|after today"):
        csr.apply_check(_html("current.html"), MANIFEST, today=date(2026, 12, 1))
    code = csr.main([
        "--manifest", str(manifest_path),
        "--html-file", str(FIXTURES / "current.html"),
        "--today", "not-a-date",
    ])
    assert code == 1
    assert manifest_path.read_bytes() == before


def test_fetch_failures_are_logged(tmp_path):
    log_path = tmp_path / "collector.log"

    def boom(_url, context=None, timeout=None):
        raise ConnectionError("refused")

    with pytest.raises(csr.CheckError, match="download error"):
        csr.fetch_release_page(opener=boom, log_path=log_path)
    assert "download" in log_path.read_text(encoding="utf-8")


def test_idempotent_rewrite_matches_json_dumps(tmp_path):
    manifest_path, _, _ = _copy_tree(tmp_path)
    result = csr.apply_check(_html("current.html"), MANIFEST, today=TODAY)
    csr.write_manifest(manifest_path, result.manifest)
    first = manifest_path.read_text(encoding="utf-8")
    csr.write_manifest(manifest_path, result.manifest)
    assert manifest_path.read_text(encoding="utf-8") == first
    # Running the check again on the already-updated manifest is a no-op on pin fields.
    again = csr.apply_check(_html("current.html"), result.manifest, today=TODAY)
    assert again.manifest["workbook"] == MANIFEST["workbook"]
    assert again.last_checked == "2026-12-07"
