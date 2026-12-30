# Preserve site workflows and tests when publishing

Environment: DEV.

Pre-change commit: `e4fa8748009d1141f02d16775ff6977c20b00370`.

## Purpose

Copying a built site into the site repository with `rsync --delete` could delete or overwrite that repository's top-level `.github/` and `tests/` folders. Publishing now excludes both folders on the source and destination sides.

## Changed files

- `pipeline/publish_to_site.sh`: add root-anchored exclusions for `/.github` and `/tests`.
- `pipeline/tests/test_publish_preserves_site_ci.py`: add a regression test using temporary source and destination directories. It checks that both folders remain unchanged whether or not the source contains conflicting files, that ordinary pages are copied, and that stale published files are deleted.
- `pipeline/tests/test_publish_to_site.py`: add the two exclusions to the exact list of expected exclusions.
- `changes/preserve-site-ci-and-tests-on-publish.md`: this record.

## Unchanged behaviour

All previous exclusions remain. The script still uses `--delete` without `--delete-excluded`. Nested directories with the same names below the top level are synchronised as before. Site content, index settings and deployment approvals are unchanged.

## Verification

Run the full test suite, build the site with `CW_INDEXABLE` unset, run the site gate and run the repository checks.

## Rollback

Revert this change in a new commit to restore the publishing script as it was at `e4fa8748009d1141f02d16775ff6977c20b00370`.
