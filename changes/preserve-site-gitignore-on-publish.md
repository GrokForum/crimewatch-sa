# Preserve the site ignore and secret-scan configuration when publishing

Environment: DEV.

Pre-change commit: `3882d2759c5598a1ebc783443619d9c2959db93b`.

## Purpose

Copying a built site into the site repository with `rsync --delete` could delete or overwrite that repository's root `.gitignore` and `.gitleaks.toml`. Publishing now preserves these files, alongside the root `.github/` and `tests/` folders.

## Changed files

- `pipeline/publish_to_site.sh`: add root-anchored exclusions for `/.gitignore` and `/.gitleaks.toml` and update the comment to describe the paths the script currently preserves.
- `pipeline/tests/test_publish_preserves_site_gitignore.py`: add regression tests checking that both root configuration files remain unchanged whether or not the built site contains conflicting files, that nested files with the same names are still synchronised, and that stale files are deleted.
- `pipeline/tests/test_publish_to_site.py`: add the new exclusions to the exact list of expected exclusions.
- `changes/preserve-site-gitignore-on-publish.md`: this record.

## Unchanged behaviour

All previous exclusions remain. The script still uses `--delete` without `--delete-excluded`. Nested files named `.gitignore` or `.gitleaks.toml` are synchronised as before. Site content and indexing settings are unchanged.

## Verification

Run the full test suite, the privacy gate, build the site, run the site gate and run the repository checks. The regression tests for each protected configuration file fail without the corresponding exclusion and pass with it. Dry runs against the site repository, both before and with the proposed cache and secret-scan changes, delete no files with this change and leave all repository-only files unchanged.

## Rollback

Revert this change in new commits to restore the publishing script and tests as they were at `3882d2759c5598a1ebc783443619d9c2959db93b`, or leave the branch unmerged.

## Ledger

30 Dec 2026 | Preserve site ignore file when publishing | DEV | Implemented in development | Rollback to `3882d2759c5598a1ebc783443619d9c2959db93b`

30 Dec 2026 | Also preserve site secret-scan configuration when publishing | DEV | Implemented in development | Rollback to `7a9d63a61acc22b5055563d38adcf1795112cb80`
