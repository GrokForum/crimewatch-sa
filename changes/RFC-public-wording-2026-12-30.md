# RFC-public-wording-2026-12-30: Use reader-facing wording on the site and in documentation

- **Environment:** DEV (branch `rfc/public-wording-2026-12-30`)
- **Pre-change commit:** `e4fa8748009d1141f02d16775ff6977c20b00370`
- **Result:** Implemented in development; awaiting approval. Merge and publication each require approval.

## Goal
This change fixes internal process wording found on 30 Dec 2026.
Remove wording about development stages and working arrangements from the generated site and its documentation. Keep the explanation of how facts and figures are derived, including AI assistance and arithmetic.

## Files
- `geo-ref.lock.json`: remove a development label from the descriptive comment; all pins stay unchanged.
- `pipeline/site_content.py`: replace process descriptions on the method page with factual sourcing and correction information; update the method date and fingerprint.
- `README.md`, `pipeline/README.md`: corresponding documentation edits; `README.md` also makes clear that content updates are published after automatic checks and reviews, and that any content naming a private person receives an independent privacy review before publication.
- `pipeline/build_site.py`, `pipeline/saps_mdb_crosswalk.py`, `pipeline/shared_groundwork.py`, `pipeline/tests/test_shared_groundwork.py`: remove the same development label from comments and docstrings.
- `pipeline/tests/test_fresh_pages.py`: update the expected privacy sentence; the privacy protection is unchanged.
- `pipeline/tests/test_public_wording_regression.py`: tests that the corrected wording does not return in any generated text file, including when markup or encoded characters split it, and that factual methodology and privacy rules remain.
- `changes/RFC-public-wording-2026-12-30.md` and `STATUS.md`: record this change.

## What stays
All figures, cited source content, geography pins, privacy protections and the ten numbered privacy rules. Indexing remains off by default. Existing files in `changes/`, workflows and publishing behaviour are unchanged.

## Verification
Run the full test suite, the data privacy check, a site build with indexing disabled, the site check and the repository wording and privacy scan. Regression tests must fail on the previous wording and pass on the corrected wording. Compare builds before and after the change.

## Rollback
Revert the merged change with a new commit, or leave this branch unmerged. The pre-change commit is recorded above.

## Other existing wording left unchanged
Historical records in `changes/` and `STATUS.md`, and some descriptive metadata in `data/`, still contain process terminology. They remain for a separate documentation change. Comments in several pipeline files also refer to earlier privacy-rule amendments; those comments were left unchanged.
