"""Pull-request workflow checks a fresh checkout without deploying."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PR = ROOT / ".github" / "workflows" / "pr-check.yml"
GUARD = "      - name: Check that local-only files are absent\n"
BLOCKED = [
    ("-iname '*.local.*'", "nested/file.local.txt"),
    ("-iname '*.env'", ".env"),
    ("-iname '*.env.*'", "nested/.env.production"),
    ("-iname 'drafts-local'", "nested/drafts-local/file.txt"),
    ("-iname '*private-evidence*'", "nested/private-evidence.txt"),
    ("-iname '*private_evidence*'", "private_evidence/file.txt"),
    ("-iname '*private evidence*'", "private evidence.txt"),
    ("-iname 'secrets'", "secrets/file.txt"),
]


def workflow():
    return PR.read_text(encoding="utf-8")


def guard_script():
    lines = workflow().split(GUARD, 1)[1].splitlines()
    assert lines[0] == "        run: |"
    out = []
    for line in lines[1:]:
        if not line.startswith("          "):
            break
        out.append(line[10:])
    return "\n".join(out) + "\n"


def run_guard(root, script=None):
    return subprocess.run(
        ["bash", "-e", "-c", guard_script() if script is None else script],
        cwd=root, capture_output=True, text=True,
    )


def test_triggers_and_limits():
    raw = workflow()
    on = raw.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert on.strip() == "pull_request:\n    branches: [main]\n  workflow_dispatch:"
    assert "    name: pr-check / build-and-test\n" in raw
    assert "    timeout-minutes: 20\n" in raw
    expression = "$" + "{{ github.event.pull_request.number || github.ref }}"
    assert re.findall(r"[$][{][{].*?\}\}", raw) == [expression]
    assert f"concurrency:\n  group: pr-check-{expression}\n  cancel-in-progress: true\n" in raw


def test_read_only_and_never_deploys():
    raw = workflow()
    assert "\npermissions:\n  contents: read\n" in raw
    assert "\n    permissions:\n      contents: read\n" in raw
    assert len(re.findall(r"^\s*permissions:", raw, re.M)) == 2
    actions = re.findall(r"^\s*(?:- )?uses: (\S+)", raw, re.M)
    assert actions == ['actions/checkout@11d5960a326750d5838078e36cf38b85af677262', 'actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065']
    assert all(re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", a) for a in actions)
    assert "persist-credentials: false" in raw
    for forbidden in (
        "write", "id-token", "secrets.", "upload-artifact", "upload-pages-artifact",
        "deploy-pages", "pull_request_target", "continue-on-error", "environment:",
        "CW_INDEXABLE", "git push", "    if:",
    ):
        assert forbidden not in raw, forbidden


def test_build_and_tests():
    raw = workflow()
    previous = -1
    for expected in ['Check that local-only files are absent', 'python-version: "3.13"', 'pip install -r requirements.txt', 'python -m pytest -q', 'python pipeline/dq_check.py data/saps_q2_2026_27_long.csv', 'python pipeline/popia_gate.py data', 'python pipeline/build_site.py build/site', 'python pipeline/site_gate.py build/site']:
        position = raw.find(expected)
        assert position > previous, expected
        previous = position
    nightly = (ROOT / ".github" / "workflows" / "nightly.yml").read_text(encoding="utf-8")
    start = nightly.index("      - name: Install\n")
    end = nightly.index("      - name: Download official SAPS Q2 workbook\n")
    assert nightly[start:end] in raw
    assert raw.endswith(nightly[nightly.index("      - name: Tests\n"):])
    for action in ['actions/checkout@11d5960a326750d5838078e36cf38b85af677262', 'actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065']:
        assert action in nightly
    assert 'python-version: "3.13"' in nightly

def test_github_directory_owner():
    owners = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert owners.strip() == "/.github/ @GrokForum"


def test_local_only_guard_accepts_clean_checkout(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "ignored.env").write_text("synthetic")
    (tmp_path / "public.txt").write_text("synthetic")
    for root in (tmp_path, ROOT):
        result = run_guard(root)
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("pattern,name", BLOCKED)
def test_local_only_guard_rejects_files(tmp_path, pattern, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("synthetic-content-not-for-logs")
    result = run_guard(tmp_path)
    assert result.returncode != 0
    assert "Unexpected local-only files" in result.stdout
    assert "synthetic-content-not-for-logs" not in result.stdout + result.stderr

    script = guard_script()
    assert script.count(pattern) == 1
    if pattern == BLOCKED[0][0]:
        mutated = script.replace(pattern + " -o ", "", 1)
    else:
        mutated = script.replace(" -o " + pattern, "", 1)
    assert run_guard(tmp_path, mutated).returncode == 0


def test_local_only_guard_rejects_dangling_symlink(tmp_path):
    (tmp_path / "broken.env").symlink_to(tmp_path / "missing")
    assert run_guard(tmp_path).returncode != 0


@pytest.mark.parametrize("pattern,name", BLOCKED)
@pytest.mark.parametrize("case", ["upper", "mixed"])
def test_local_only_guard_rejects_case_variants(tmp_path, pattern, name, case):
    if case == "upper":
        name = name.upper()
    else:
        name = "".join(c.upper() if i % 2 == 0 else c.lower() for i, c in enumerate(name))
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("synthetic-content-not-for-logs")
    result = run_guard(tmp_path)
    assert result.returncode != 0
    assert "Unexpected local-only files" in result.stdout
    assert "synthetic-content-not-for-logs" not in result.stdout + result.stderr


@pytest.mark.parametrize("name", [
    "key.pem",
    "a/b/key.pem",
    "a/b/key.PEM",
    "a/b/key.PeM",
    ".pem",
    "ci/certs/other.pem",
    "CI/certs/saps-chain.pem",
    "ci/certs/saps-chain.PEM",
    "ci/Certs/saps-chain.PeM",
    "nested/ci/certs/saps-chain.pem",
    "data/private/evidence.txt",
    "data/private/nested/evidence.txt",
    "DATA/PRIVATE/evidence.txt",
    "Data/Private/evidence.txt",
    "nested/deeper/data/private/evidence.txt",
    "nested/DATA/pRiVaTe/evidence.txt",
])
def test_local_only_guard_rejects_pem_and_private_data(tmp_path, name):
    cert = tmp_path / "ci" / "certs" / "saps-chain.pem"
    cert.parent.mkdir(parents=True)
    cert.write_text("synthetic public certificate")
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("synthetic-content-not-for-logs")
    result = run_guard(tmp_path)
    assert result.returncode != 0
    assert "Unexpected local-only files" in result.stdout
    listed = result.stdout.splitlines()[1:]
    assert "./" + name in listed or any(
        ("./" + name).startswith(item + "/") for item in listed
    ), result.stdout
    assert "./ci/certs/saps-chain.pem" not in listed
    assert "synthetic-content-not-for-logs" not in result.stdout + result.stderr


@pytest.mark.parametrize("name", [
    "ci/certs/saps-chain.pem",
    "data/public/file.txt",
    "data/private-summary.txt",
    "assets/private/file.txt",
    "notes.pem.txt",
])
def test_local_only_guard_accepts_public_certificate_and_other_files(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("synthetic")
    result = run_guard(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("kind", ["pem", "symlink", "private", "empty-private"])
def test_new_local_only_patterns_fail_detection_when_removed(tmp_path, kind):
    script = guard_script()
    pem = """ -o '(' -iname '*.pem' ! '(' -path './ci/certs/saps-chain.pem' -type f ')' ')'"""
    private = """ -o -ipath './data/private' -o -ipath '*/data/private'"""
    if kind == "pem":
        (tmp_path / "key.PEM").write_text("synthetic")
    elif kind == "symlink":
        (tmp_path / "key.pem").symlink_to(tmp_path / "missing")
    elif kind == "private":
        (tmp_path / "nested" / "data" / "private").mkdir(parents=True)
        (tmp_path / "nested" / "data" / "private" / "file.txt").write_text("synthetic")
    else:
        (tmp_path / "data" / "PRIVATE").mkdir(parents=True)
    remove = pem if kind in ("pem", "symlink") else private
    assert script.count(remove) == 1
    assert run_guard(tmp_path).returncode != 0
    assert run_guard(tmp_path, script.replace(remove, "", 1)).returncode == 0


def test_certificate_exception_does_not_allow_symlink(tmp_path):
    cert = tmp_path / "ci" / "certs" / "saps-chain.pem"
    cert.parent.mkdir(parents=True)
    cert.symlink_to(tmp_path / "missing")
    assert run_guard(tmp_path).returncode != 0
