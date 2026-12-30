"""Publishing preserves the site repository's workflows and tests while removing stale pages."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "publish_to_site.sh"


def write(root: Path, name: str, body: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def snapshot(root: Path) -> dict[str, tuple | None]:
    result: dict[str, tuple | None] = {}
    for folder in (".github", "tests"):
        base = root / folder
        assert base.is_dir(), folder
        for path in [base, *sorted(base.rglob("*"))]:
            stat = path.stat()
            result[str(path.relative_to(root))] = (
                path.read_bytes() if path.is_file() else None,
                stat.st_mode,
                stat.st_mtime_ns,
            )
    return result


@pytest.mark.parametrize("source_has_site_folders", [False, True])
def test_publish_preserves_site_ci_and_tests(tmp_path: Path, source_has_site_folders: bool) -> None:
    if shutil.which("rsync") is None:
        pytest.skip("rsync is not installed")

    src = tmp_path / "source"
    dst = tmp_path / "destination"
    src.mkdir()
    dst.mkdir()

    write(src, "index.html", "updated home page from the latest build\n")
    write(src, "new-page.html", "new page\n")
    write(dst, "index.html", "old home page\n")
    stale = write(dst, "stale-page.html", "stale page\n")
    nested_stale = write(dst, "old-section/stale.html", "stale nested page\n")

    write(dst, ".github/workflows/check.yml", "site workflow\n")
    write(dst, ".github/CODEOWNERS", "site ownership\n")
    write(dst, "tests/test_site.py", "site test\n")
    write(dst, "tests/fixtures/data.txt", "site fixture\n")
    (dst / "tests" / "empty").mkdir()

    if source_has_site_folders:
        write(src, ".github/workflows/check.yml", "conflicting built workflow\n")
        write(src, ".github/extra.yml", "extra built file\n")
        write(src, "tests/test_site.py", "conflicting built test\n")
        write(src, "tests/extra.py", "extra built test\n")

    for folder in (".github", "tests"):
        base = dst / folder
        for path in [*sorted(base.rglob("*"), reverse=True), base]:
            os.utime(path, (1_600_000_000, 1_600_000_000))
    before = snapshot(dst)

    for _ in range(2):
        subprocess.run(
            ["/bin/sh", str(SCRIPT), str(src), str(dst)],
            check=True,
            capture_output=True,
            text=True,
        )
        assert snapshot(dst) == before
        assert not stale.exists()
        assert not nested_stale.exists()
        assert not (dst / "old-section").exists()
        assert (dst / "index.html").read_text(encoding="utf-8") == "updated home page from the latest build\n"
        assert (dst / "new-page.html").read_text(encoding="utf-8") == "new page\n"
