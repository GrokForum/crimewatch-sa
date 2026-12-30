"""Repository files stay in the repositories and out of the website; every page has one footer notice."""
import html
import os
import re
import shutil
import subprocess

import pytest

import build_site as bs
import site_gate as sg

ROOT = bs.ROOT
REPOSITORY_FILES = ("LICENSE", "LICENSE-DATA", "COMMERCIAL.md", "README.md")
EXCLUDES = ("README.md", "changes/", "STATUS.md", "tests/", "LICENSE", "LICENSE-DATA", "COMMERCIAL.md")
ADDR = "privacy@" + "grokforum.site"
NOTICE = (
    '<p><abbr title="Errors and omissions excepted">E&amp;OE</abbr>. '
    'Findings are subject to the source data. Our methodology is published on the '
    '<a href="/method/">Method</a> page. Report errors to '
    f'<a href="mailto:{ADDR}">{ADDR}</a>; confirmed errors will be retracted.</p>'
)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    return bs.build(tmp_path_factory.mktemp("repository-files") / "site")


@pytest.fixture
def site_copy(site, tmp_path):
    dst = tmp_path / "site"
    shutil.copytree(site, dst)
    return dst


def check(site):
    return sg.check_site(site, private_names=[])


def test_generated_config_excludes_repository_files(site):
    lines = (site / "_config.yml").read_text(encoding="utf-8").splitlines()
    entries = [line[4:] for line in lines if line.startswith("  - ")]
    assert "exclude:" in lines
    assert sorted(entries) == sorted(EXCLUDES)
    for name in REPOSITORY_FILES:
        assert (ROOT / name).is_file(), name
        assert not (site / name).exists(), name


@pytest.mark.parametrize("name", EXCLUDES)
def test_exclusion_reader_requires_each_exact_entry(site, name):
    original = (site / "_config.yml").read_text(encoding="utf-8")
    entry = f"  - {name}\n"
    assert entry in original
    assert sg.jekyll_excludes(original) == set(EXCLUDES)
    # A comment naming the file must not count as an exclusion.
    assert name not in sg.jekyll_excludes(original.replace(entry, f"# {name}\n"))


def test_gate_reports_missing_license_even_when_data_license_remains(site_copy):
    cfg = site_copy / "_config.yml"
    original = cfg.read_text(encoding="utf-8")
    cfg.write_text(original.replace("  - LICENSE\n", ""), encoding="utf-8")
    assert "  - LICENSE-DATA\n" in cfg.read_text(encoding="utf-8")
    assert [f for f in check(site_copy) if f.startswith("_config.yml")] == ["_config.yml: must exclude LICENSE"]


@pytest.mark.parametrize("mutation", [
    lambda c: "",
    lambda c: c.replace("exclude:\n", "include:\n"),
    lambda c: c + "exclude: []\n",
    lambda c: c + "exclude:\n",
    lambda c: c + "include:\n  - LICENSE\n",
    lambda c: c + '"exclude": []\n',
    lambda c: c.replace("  - LICENSE\n", "  - LICENSE.bak\n"),
])
def test_exclusion_reader_rejects_configurations_that_do_not_exclude(site, mutation):
    original = (site / "_config.yml").read_text(encoding="utf-8")
    assert "LICENSE" not in sg.jekyll_excludes(mutation(original))


@pytest.mark.parametrize("conflicting_source", [False, True])
def test_dry_run_publish_keeps_repository_files(site_copy, tmp_path, monkeypatch, conflicting_source):
    if shutil.which("rsync") is None:
        pytest.skip("rsync is not installed")
    dest = tmp_path / "dest"
    dest.mkdir()
    for name in REPOSITORY_FILES:
        (dest / name).write_text(f"repository copy of {name}\n", encoding="utf-8")
        if conflicting_source:
            (site_copy / name).write_text("different copy\n", encoding="utf-8")
    shutil.copyfile(site_copy / "_config.yml", dest / "_config.yml")
    before = {p.name: p.read_bytes() for p in dest.iterdir()}

    # Pass every call through rsync in dry-run mode.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    wrapper = bindir / "rsync"
    real = shutil.which("rsync")
    wrapper.write_text(f'#!/bin/sh\nexec "{real}" --dry-run --itemize-changes "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ.get("PATH", ""))
    result = subprocess.run(
        ["sh", str(ROOT / "pipeline" / "publish_to_site.sh"), str(site_copy), str(dest)],
        check=True, capture_output=True, text=True,
    )
    assert "index.html" in result.stdout
    for line in result.stdout.splitlines():
        item = line.split(maxsplit=1)[-1] if line.strip() else ""
        assert item not in REPOSITORY_FILES + ("_config.yml",), line
    assert {p.name: p.read_bytes() for p in dest.iterdir()} == before


def footer_failures(site):
    pages = sorted(site.rglob("*.html"))
    fails = []
    if not (site / "404.html").is_file():
        fails.append("404.html: missing")
    for path in pages:
        rel = path.relative_to(site).as_posix()
        text = path.read_text(encoding="utf-8")
        footers = re.findall(r"<footer\b[^>]*>(.*?)</footer>", text, flags=re.S)
        decoded = html.unescape(text)
        if (text.count(NOTICE) != 1
                or decoded.count("E&OE") != 1
                or decoded.count("Findings are subject to the source data.") != 1
                or sum(f.count(NOTICE) for f in footers) != 1):
            fails.append(rel)
    return pages, fails


def test_every_generated_page_has_one_exact_footer_notice(site):
    pages, fails = footer_failures(site)
    assert site / "404.html" in pages
    assert site / "index.html" in pages
    assert fails == []


@pytest.mark.parametrize("change", ["duplicate", "missing", "old wording", "extra page"])
def test_footer_check_detects_incorrect_notices(site_copy, change):
    page = site_copy / "404.html"
    text = page.read_text(encoding="utf-8")
    assert NOTICE in text
    if change == "duplicate":
        page.write_text(text.replace(NOTICE, NOTICE + NOTICE), encoding="utf-8")
    elif change == "missing":
        page.write_text(text.replace(NOTICE, ""), encoding="utf-8")
    elif change == "old wording":
        page.write_text(text.replace(">Method</a> page.", ">Method and sources</a> page."), encoding="utf-8")
    else:
        (site_copy / "extra.html").write_text("<html><body></body></html>", encoding="utf-8")
    _, fails = footer_failures(site_copy)
    assert fails == ["extra.html" if change == "extra page" else "404.html"]
