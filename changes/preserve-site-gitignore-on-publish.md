# Preserve the site ignore file when publishing

Environment: DEV.

Pre-change commit: `3882d2759c5598a1ebc783443619d9c2959db93b`.

## Purpose

Copying a built site into the site repository with `rsync --delete` could delete or overwrite that repository's root `.gitignore`. Publishing now preserves this file, alongside the root `.github/` and `tests/` folders.

## Changed files

- `pipeline/publish_to_site.sh`: add a root-anchored exclusion for `/.gitignore` and update the comment to describe the paths the script currently preserves.
- `pipeline/tests/test_publish_preserves_site_gitignore.py`: add a regression test checking that the root ignore file remains unchanged whether or not the built site contains a conflicting file, that nested ignore files are still synchronised, and that stale files are deleted.
- `pipeline/tests/test_publish_to_site.py`: add the new exclusion to the exact list of expected exclusions.
- `changes/preserve-site-gitignore-on-publish.md`: this record.

## Unchanged behaviour

All previous exclusions remain. The script still uses `--delete` without `--delete-excluded`. Nested files named `.gitignore` are synchronised as before. Site content and indexing settings are unchanged.

## Verification

Run the full test suite, the privacy gate, build the site, run the site gate and run the repository checks. The two new regression tests fail with the previous publishing script and pass with this change.

## Rollback

Revert this change in a new commit to restore the publishing script and tests as they were at `3882d2759c5598a1ebc783443619d9c2959db93b`, or leave the branch unmerged.

## Ledger

30 Dec 2026 | Preserve site ignore file when publishing | DEV | Implemented in development | Rollback to `3882d2759c5598a1ebc783443619d9c2959db93b`

## Seen, not touched

The site repository's proposed root `.gitleaks.toml` is not preserved by this script. Adding protection for that file would be a separate change.
