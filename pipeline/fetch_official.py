"""Collector for official files listed in data/manifest.json.

Downloads over HTTPS with certificate verification against a reviewed CA
bundle (never disabled). Any certificate or TLS failure is logged visibly:

  * a GitHub Actions error annotation and a plain line on stderr, and
  * one JSON line appended to logs/collector.log (the run log),

and the step exits 2 (TLS) or 1 (other download failure). Nothing is retried
silently. After download the file is checked against the manifest pin.

Usage: python pipeline/fetch_official.py [entry] [dest] [--fallback-pinned-csv]

--fallback-pinned-csv (nightly only, workbook entry): if the download itself
fails with a non-TLS error such as a read timeout, reuse the pinned Q2 CSVs
already committed under data/ instead of failing. The fallback is logged as a
GitHub Actions warning, a FALLBACK line on stderr and a JSON line in
logs/collector.log, the marker logs/saps_q2_fallback is written, and the step
exits 0. It fails closed (exit 1) if any pinned derived CSV is missing, empty,
unreadable, not valid UTF-8 CSV, or does not match its manifest pin. TLS
errors and a downloaded workbook that fails its pin never fall back.
"""
import csv
import hashlib
import io
import json
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import verify_workbook as vw

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CAFILE = ROOT / "ci" / "certs" / "saps-chain.pem"
LOG_PATH = ROOT / "logs" / "collector.log"
EXIT_TLS = 2
EXIT_DOWNLOAD = 1
FALLBACK_FLAG = "--fallback-pinned-csv"
FALLBACK_MARKER = ROOT / "logs" / "saps_q2_fallback"
PINNED_CSVS = (
    "data/saps_q2_2026_27_long.csv",
    "data/stations_q2_2026_27_layers.csv",
    "data/districts_q2_2026_27_layers.csv",
)


def _is_tls_error(exc: BaseException) -> bool:
    if isinstance(exc, ssl.SSLError):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, ssl.SSLError)


def log_failure(kind: str, url: str, exc: BaseException, log_path: Path = LOG_PATH) -> None:
    message = f"{kind} error fetching {url}: {exc}"
    # Visible in the Actions UI as an annotation, and plain on stderr.
    print(f"::error title=Collector {kind} failure::{message}", file=sys.stderr)
    print(f"FAIL {message}", file=sys.stderr)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,
        "url": url,
        "error": f"{type(exc).__name__}: {exc}",
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def ssl_context(cafile: Path = DEFAULT_CAFILE) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(cafile))
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def fetch(url: str, dest: Path, cafile: Path = DEFAULT_CAFILE, log_path: Path = LOG_PATH,
          opener=urllib.request.urlopen, timeout: int = 120) -> int:
    try:
        with opener(url, context=ssl_context(cafile), timeout=timeout) as resp:
            data = resp.read()
    except Exception as exc:  # noqa: BLE001 - every failure is logged and fails the step
        if _is_tls_error(exc):
            log_failure("TLS", url, exc, log_path)
            return EXIT_TLS
        log_failure("download", url, exc, log_path)
        return EXIT_DOWNLOAD
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    print(f"downloaded {len(data)} bytes from {url}")
    return 0


def check_pinned_csvs(root: Path = ROOT, manifest=None):
    """Return (ok, problems, checked) for the pinned derived Q2 CSVs."""
    manifest = manifest if manifest is not None else vw.load_manifest()
    derived = manifest.get("derived") if isinstance(manifest, dict) else None
    derived = derived if isinstance(derived, dict) else {}
    problems = []
    checked = []
    for rel in PINNED_CSVS:
        path = Path(root) / rel
        pin = derived.get(rel)
        if not isinstance(pin, dict) or "sha256" not in pin or "size" not in pin:
            problems.append(f"{rel}: no manifest pin")
            continue
        if not path.is_file():
            problems.append(f"{rel}: missing")
            continue
        try:
            data = path.read_bytes()
            rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            problems.append(f"{rel}: unreadable ({type(exc).__name__}: {exc})")
            continue
        if not data.strip() or len(rows) < 2:
            problems.append(f"{rel}: empty")
            continue
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != pin["size"] or digest != pin["sha256"]:
            problems.append(f"{rel}: does not match manifest pin")
            continue
        checked.append(rel)
    return (not problems), problems, checked


def _append_log(record: dict, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def fallback_to_pinned_csv(url: str, dest: Path, log_path=None,
                          marker=None, root=None,
                          manifest=None) -> int:
    """After a non-TLS download failure, reuse the pinned Q2 CSVs or fail closed."""
    # Never leave a partial or stale download for the ingest step.
    try:
        Path(dest).unlink()
    except OSError:
        pass
    log_path = LOG_PATH if log_path is None else Path(log_path)
    marker = FALLBACK_MARKER if marker is None else Path(marker)
    root = ROOT if root is None else Path(root)
    ok, problems, checked = check_pinned_csvs(root, manifest)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not ok:
        msg = (f"FAIL fallback after download failure for {url}: pinned Q2 CSV unusable: "
               + "; ".join(problems))
        print(f"::error title=Collector fallback refused::{msg}", file=sys.stderr)
        print(msg, file=sys.stderr)
        _append_log({"time_utc": stamp, "kind": "fallback-refused", "url": url,
                     "problems": problems}, log_path)
        return EXIT_DOWNLOAD
    reused = ", ".join(checked)
    reason = "unknown download error"
    try:
        last = json.loads(log_path.read_text(encoding="utf-8").strip().splitlines()[-1])
        if last.get("kind") == "download" and last.get("url") == url:
            reason = last.get("error", reason)
    except (OSError, IndexError, ValueError, AttributeError):
        pass
    msg = (f"FALLBACK saps.gov.za download failed for {url} ({reason}); reusing pinned Q2 CSV "
           f"files already in the repository: {reused} (all match their manifest pins). "
           "The workbook ingest step is skipped for this run.")
    print(f"::warning title=Collector fallback to pinned Q2 CSV::{msg}")
    print(msg, file=sys.stderr)
    _append_log({"time_utc": stamp, "kind": "fallback", "url": url, "error": reason, "reused": checked},
                log_path)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(reused + "\n", encoding="utf-8")
    return 0


def main(argv) -> int:
    argv = list(argv)
    fallback = FALLBACK_FLAG in argv[1:]
    argv = [a for a in argv if a != FALLBACK_FLAG]
    entry = argv[1] if len(argv) > 1 else "workbook"
    try:
        FALLBACK_MARKER.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass
    manifest = vw.load_manifest()
    meta = manifest.get(entry)
    if not isinstance(meta, dict) or "url" not in meta:
        print(f"FAIL manifest has no fetchable entry {entry!r}", file=sys.stderr)
        return EXIT_DOWNLOAD
    dest = Path(argv[2]) if len(argv) > 2 else ROOT / meta["path"]
    code = fetch(meta["url"], dest)
    if code == EXIT_DOWNLOAD and fallback and entry == "workbook":
        return fallback_to_pinned_csv(meta["url"], dest)
    if code:
        return code
    if entry == "workbook":
        vw.verify(dest, manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
