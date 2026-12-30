"""Publishing preserves only the site repository's root configuration files."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "publish_to_site.sh"


@pytest.mark.parametrize("config_name", [".gitignore", ".gitleaks.toml"])
@pytest.mark.parametrize("source_has_gitignore", [False, True])
def test_publish_preserves_root_gitignore(tmp_path: Path, source_has_gitignore: bool, config_name: str) -> None:
    if shutil.which("rsync") is None:
        pytest.skip("rsync is not installed")

    src = tmp_path / "source"
    dst = tmp_path / "destination"
    src.mkdir()
    dst.mkdir()
    (src / "index.html").write_text("updated home page\n", encoding="utf-8")
    site_ignore = "__pycache__/\n*.pyc\n"
    (dst / config_name).write_text(site_ignore, encoding="utf-8")
    (dst / "stale.html").write_text("stale page\n", encoding="utf-8")
    (dst / "old-section").mkdir()
    (dst / "old-section" / config_name).write_text("stale nested ignore file\n", encoding="utf-8")
    (src / "new-section").mkdir()
    (src / "new-section" / config_name).write_text("nested build file\n", encoding="utf-8")
    if source_has_gitignore:
        (src / config_name).write_text("conflicting built ignore file\n", encoding="utf-8")

    for _ in range(2):
        subprocess.run(
            ["/bin/sh", str(SCRIPT), str(src), str(dst)],
            check=True,
            capture_output=True,
            text=True,
        )
        assert (dst / config_name).is_file()
        assert (dst / config_name).read_text(encoding="utf-8") == site_ignore
        assert not (dst / "stale.html").exists()
        assert not (dst / "old-section").exists()
        assert (dst / "new-section" / config_name).read_text(encoding="utf-8") == "nested build file\n"
        assert (dst / "index.html").read_text(encoding="utf-8") == "updated home page\n"
