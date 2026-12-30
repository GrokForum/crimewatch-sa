"""RFC-016: the in-repo publish rsync must keep changes/ and must not use --delete-excluded."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "publish_to_site.sh"

# Mirrors the CrimeWatch deploy rsync (changes/ and _config.yml) plus licence files
# and the other site-repo paths a --delete must not remove.
PRESERVED_SITE_ROOT = (
    "CNAME",
    "README.md",
    "LICENSE",
    "LICENSE-DATA",
    "COMMERCIAL.md",
    "STATUS.md",
    "_config.yml",
)
PRESERVED_RSYNC_EXCLUDES = (".git",) + PRESERVED_SITE_ROOT + ("changes/", "/.github", "/tests", "/.gitignore", "/.gitleaks.toml")


def publish_rsync_argv() -> list[str]:
    """The single rsync command in publish_to_site.sh, split the same way the shell would."""
    lines = []
    buf = []
    for ln in SCRIPT.read_text(encoding="utf-8").splitlines():
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if buf:
            buf.append(stripped.rstrip("\\").strip())
            if not stripped.endswith("\\"):
                lines.append(" ".join(buf))
                buf = []
            continue
        if stripped.startswith("exec rsync") or stripped.startswith("rsync"):
            if stripped.endswith("\\"):
                buf = [stripped[5:].rstrip("\\").strip() if stripped.startswith("exec ") else stripped.rstrip("\\").strip()]
            else:
                cmd = stripped[5:].strip() if stripped.startswith("exec ") else stripped
                lines.append(cmd)
    assert len(lines) == 1, lines
    return shlex.split(lines[0])


def rsync_exclude_patterns(argv: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == "--exclude" and i + 1 < len(argv):
            out.append(argv[i + 1])
            i += 2
        elif argv[i].startswith("--exclude="):
            out.append(argv[i].split("=", 1)[1])
            i += 1
        else:
            i += 1
    return out


def test_publish_rsync_excludes_changes_and_never_uses_delete_excluded() -> None:
    argv = publish_rsync_argv()
    assert argv[0] == "rsync"
    assert "-a" in argv
    assert "--delete" in argv
    assert "--delete-excluded" not in argv
    excludes = rsync_exclude_patterns(argv)
    assert "changes/" in excludes
    assert "_config.yml" in excludes
    assert excludes == list(PRESERVED_RSYNC_EXCLUDES)
    # Paths are the script's SRC/ and DEST/ arguments, not hard-coded box paths.
    assert argv[-2:] == ["$src/", "$dst/"]


def test_publish_rsync_keeps_a_preexisting_changes_file(tmp_path: Path) -> None:
    if shutil.which("rsync") is None:
        pytest.skip("rsync is not installed")
    argv = publish_rsync_argv()
    src = tmp_path / "built"
    dest = tmp_path / "site-repo"

    dest.mkdir()
    (dest / ".git").mkdir()
    (dest / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    tokens = {
        "CNAME": "crimewatch.grokforum.site\n",
        "README.md": "SITE README TOKEN-README\n",
        "LICENSE": "SITE LICENSE TOKEN-LICENSE\n",
        "LICENSE-DATA": "SITE LICENSE-DATA TOKEN-DATA\n",
        "COMMERCIAL.md": "SITE COMMERCIAL TOKEN-COMMERCIAL\n",
        "STATUS.md": "SITE STATUS TOKEN-STATUS\n",
        "_config.yml": "exclude:\n  - changes/\n",
    }
    for name, body in tokens.items():
        (dest / name).write_text(body, encoding="utf-8")
    (dest / "changes").mkdir()
    keep = dest / "changes" / "RFC-KEEP.md"
    keep.write_text("SITE CHANGES TOKEN-CHANGES\n", encoding="utf-8")
    (dest / "index.html").write_text("OLD HOME\n", encoding="utf-8")
    (dest / "stale-page.html").write_text("DELETE ME\n", encoding="utf-8")

    preserved = [dest / ".git" / "HEAD", *(dest / n for n in PRESERVED_SITE_ROOT), keep]
    past = time.time() - 3600
    for path in preserved:
        os.utime(path, (past, past))
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in preserved}

    src.mkdir()
    (src / "index.html").write_text("NEW HOME FROM THIS BUILD\n", encoding="utf-8")
    (src / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (src / "_config.yml").write_text("FROM THE BUILD — must not land\n", encoding="utf-8")
    (src / "LICENSE").write_text("FROM THE BUILD — must not land\n", encoding="utf-8")

    cmd = argv[:-2] + [str(src) + "/", str(dest) + "/"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)

    for path, (data, mtime_ns) in before.items():
        assert path.read_bytes() == data
        assert path.stat().st_mtime_ns == mtime_ns
    assert (dest / "index.html").read_text(encoding="utf-8") == "NEW HOME FROM THIS BUILD\n"
    assert (dest / "robots.txt").read_text(encoding="utf-8") == "User-agent: *\nDisallow: /\n"
    assert not (dest / "stale-page.html").exists()
    assert (dest / "changes" / "RFC-KEEP.md").read_text(encoding="utf-8") == "SITE CHANGES TOKEN-CHANGES\n"
    assert (dest / "_config.yml").read_text(encoding="utf-8") == tokens["_config.yml"]
    assert (dest / "LICENSE").read_text(encoding="utf-8") == tokens["LICENSE"]


def test_publish_script_runs_the_same_rsync(tmp_path: Path) -> None:
    if shutil.which("rsync") is None:
        pytest.skip("rsync is not installed")
    src = tmp_path / "built"
    dest = tmp_path / "site-repo"
    src.mkdir()
    dest.mkdir()
    (dest / "changes").mkdir()
    (dest / "changes" / "RFC-KEEP.md").write_text("KEEP\n", encoding="utf-8")
    (src / "index.html").write_text("NEW\n", encoding="utf-8")
    subprocess.run(["/bin/sh", str(SCRIPT), str(src), str(dest)], check=True, capture_output=True, text=True)
    assert (dest / "index.html").read_text(encoding="utf-8") == "NEW\n"
    assert (dest / "changes" / "RFC-KEEP.md").read_text(encoding="utf-8") == "KEEP\n"
