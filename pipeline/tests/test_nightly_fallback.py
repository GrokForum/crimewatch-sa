"""Nightly SAPS workbook timeout -> pinned Q2 CSV fallback (opt-in flag)."""
import io
import json
import shutil
import ssl
import urllib.error
from pathlib import Path

import pytest

import fetch_official as fo

ROOT = fo.ROOT
URL = "https://www.saps.gov.za/services/downloads/2026/2026-2027_-_2nd_Quarter_WEB.xlsx"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Isolated logs/marker and a copy of the committed data/ directory."""
    data = tmp_path / "repo" / "data"
    shutil.copytree(ROOT / "data", data)
    monkeypatch.setattr(fo, "LOG_PATH", tmp_path / "logs" / "collector.log")
    monkeypatch.setattr(fo, "FALLBACK_MARKER", tmp_path / "logs" / "saps_q2_fallback")
    monkeypatch.setattr(fo, "ROOT", tmp_path / "repo")
    return tmp_path


def _opener(exc=None, payload=b""):
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(url, context=None, timeout=None):
        if exc is not None:
            raise exc
        return Resp(payload)
    return opener


def _run_main(monkeypatch, argv, opener):
    real_fetch = fo.fetch

    def fetch(url, dest, **kw):
        kw.setdefault("opener", opener)
        kw.setdefault("log_path", fo.LOG_PATH)
        return real_fetch(url, dest, **kw)
    monkeypatch.setattr(fo, "fetch", fetch)
    return fo.main(argv)


@pytest.mark.parametrize("exc", [
    TimeoutError("The read operation timed out"),
    urllib.error.URLError(TimeoutError("The read operation timed out")),
    ConnectionResetError("connection reset by peer"),
])
def test_timeout_falls_back_to_pinned_csv_and_logs(env, monkeypatch, capsys, exc):
    dest = env / "dl" / "wb.xlsx"
    code = _run_main(monkeypatch, ["fetch_official.py", "workbook", str(dest), "--fallback-pinned-csv"],
                     _opener(exc))
    out = capsys.readouterr()
    assert code == 0
    text = out.out + out.err
    assert "FALLBACK" in text
    assert URL in text
    assert "data/saps_q2_2026_27_long.csv" in text
    fallback_lines = [ln for ln in text.splitlines() if ln.startswith("FALLBACK")]
    assert fallback_lines and "The read operation timed out" in fallback_lines[0] or \
        fallback_lines and "connection reset" in fallback_lines[0]
    assert "::warning title=Collector fallback to pinned Q2 CSV::" in out.out
    assert "FAIL download error fetching" in out.err  # original failure still visible
    recs = [json.loads(line) for line in fo.LOG_PATH.read_text().splitlines()]
    assert [r["kind"] for r in recs] == ["download", "fallback"]
    assert recs[1]["url"] == URL
    assert "data/saps_q2_2026_27_long.csv" in recs[1]["reused"]
    assert fo.FALLBACK_MARKER.is_file()
    assert not dest.exists()


@pytest.mark.parametrize("damage, expect", [
    ("missing", "missing"),
    ("empty", "empty"),
    ("unreadable", "unreadable"),
    ("tampered", "does not match manifest pin"),
])
def test_bad_pinned_csv_fails_closed_on_timeout(env, monkeypatch, capsys, damage, expect):
    target = fo.ROOT / "data" / "saps_q2_2026_27_long.csv"
    if damage == "missing":
        target.unlink()
    elif damage == "empty":
        target.write_bytes(b"")
    elif damage == "unreadable":
        target.chmod(0)
    elif damage == "tampered":
        target.write_bytes(target.read_bytes() + b"x\n")
    try:
        code = _run_main(monkeypatch, ["fetch_official.py", "workbook", str(env / "wb.xlsx"),
                                      "--fallback-pinned-csv"],
                         _opener(TimeoutError("The read operation timed out")))
    finally:
        if target.exists():
            target.chmod(0o644)
    err = capsys.readouterr().err
    assert code == fo.EXIT_DOWNLOAD == 1
    assert "FAIL fallback after download failure" in err
    assert expect in err
    assert not fo.FALLBACK_MARKER.exists()


def test_tls_error_never_falls_back(env, monkeypatch, capsys):
    code = _run_main(monkeypatch, ["fetch_official.py", "workbook", str(env / "wb.xlsx"),
                                  "--fallback-pinned-csv"],
                     _opener(ssl.SSLCertVerificationError(1, "certificate verify failed")))
    assert code == fo.EXIT_TLS == 2
    assert not fo.FALLBACK_MARKER.exists()


def test_without_flag_timeout_still_fails(env, monkeypatch):
    code = _run_main(monkeypatch, ["fetch_official.py", "workbook", str(env / "wb.xlsx")],
                     _opener(TimeoutError("The read operation timed out")))
    assert code == fo.EXIT_DOWNLOAD == 1
    assert not fo.FALLBACK_MARKER.exists()


def test_normal_fetch_with_flag_is_unchanged(env, monkeypatch, capsys, tmp_path):
    local = ROOT / json.loads((ROOT / "data" / "manifest.json").read_text())["workbook"]["path"]
    if not local.is_file():
        pytest.skip("official workbook not present")
    dest = env / "wb.xlsx"
    code = _run_main(monkeypatch, ["fetch_official.py", "workbook", str(dest), "--fallback-pinned-csv"],
                     _opener(payload=local.read_bytes()))
    out = capsys.readouterr()
    assert code == 0
    assert dest.read_bytes() == local.read_bytes()
    assert "downloaded" in out.out and "PASS workbook pin" in out.out
    assert "FALLBACK" not in out.out + out.err
    assert not fo.FALLBACK_MARKER.exists()


def test_downloaded_workbook_off_pin_still_fails_with_flag(env, monkeypatch):
    with pytest.raises(SystemExit, match="pin mismatch"):
        _run_main(monkeypatch, ["fetch_official.py", "workbook", str(env / "wb.xlsx"),
                                "--fallback-pinned-csv"],
                  _opener(payload=b"PK\x03\x04forged"))
    assert not fo.FALLBACK_MARKER.exists()


def test_nightly_workflow_uses_flag_and_skips_ingest_on_fallback():
    wf = (ROOT / ".github" / "workflows" / "nightly.yml").read_text()
    assert "python pipeline/fetch_official.py workbook --fallback-pinned-csv" in wf
    assert "if [ -f logs/saps_q2_fallback ]; then" in wf
    assert "python pipeline/ingest_saps_xlsx.py" in wf
    assert "git diff --exit-code -- data/" in wf
