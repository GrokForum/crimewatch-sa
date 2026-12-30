# RFC: Publish the CrimeWatch site through pull requests

**Status:** Proposed for change advisory board (CAB) approval.
**Date:** 30 Dec 2026 (SAST).
**Environment:** DEV. This proposal adds documentation only.
**Pre-change SHA:** `e4fa8748009d1141f02d16775ff6977c20b00370` (`origin/main`).

## Goal

Every publication to `GrokForum/crimewatch-site` goes through a pull request to its `main` branch, so that the site's read-only pull-request check runs before anything is merged and served by GitHub Pages. Today the daily publication pushes directly to `crimewatch-site` `main`.

## Current state and dependencies

- `pipeline/publish_to_site.sh`, introduced with RFC-016, copies a built tree into a site checkout with `rsync -a --delete`. It removes stale generated files and preserves the site repository's own files. It does not commit or push.
- [crimewatch-sa #64](https://github.com/GrokForum/crimewatch-sa/pull/64) (reviewed head `10a6d39455b303007a9695961786d2287fb42942`) adds root-anchored exclusions for `/.github` and `/tests`. The release coordinator's ruling is that every CrimeWatch publication copies files with `pipeline/publish_to_site.sh` at #64 or a later version that keeps those protections. No one runs `rsync` by hand.
- [crimewatch-site #6](https://github.com/GrokForum/crimewatch-site/pull/6) (reviewed head `fc0bfebc52542076dc1488bb7fce8270b0e25221`) adds the read-only check `pr-check / build-and-test`, which runs on pull requests to `main`. It checks for local-only files, runs the tests, builds the site with Jekyll, and checks the DRAFT banner, noindex and manifest hashes.

Both must be merged before this proposal is implemented. #64 must merge before any publication after crimewatch-site #6, because the earlier copy script would delete the site's `.github/` and `tests/` folders.

## Approval and roles

- Daily content and data editions are ITIL standard changes. They publish automatically once their existing gates and reviews pass. No owner approval is needed for each edition.
- Code, method, rule and configuration changes are normal changes and go through CAB. This proposal, its implementation tooling and any change to publishing rules fall into that category.
- The publisher prepares the build, branch, commit and pull request.
- The **release coordinator** role performs every merge, including merges of rollback pull requests. For a daily edition, the release coordinator's merge is automated under the CAB-approved tooling.

## Proposed flow

Only one publication is in progress at a time.

1. **Build.** Build from a known merged commit of `GrokForum/crimewatch-sa` with `CW_INDEXABLE` unset. Run the site gate, the privacy gate and the existing content checks. Record the source commit in the publication description.
2. **Copy.** Fetch `GrokForum/crimewatch-site` and create a fresh branch, for example `publish/<date>-<source-commit>`, from the current site `main` in a clean checkout. Record that site commit as the base. Copy the built tree only with `pipeline/publish_to_site.sh`. If the copy produces no change, stop without creating a commit or pull request.
3. **Commit.** Check the diff and confirm that every preserved site path is unchanged and that no file that must remain unpublished is present. Commit as `GrokForum <319833888+GrokForum@users.noreply.github.com>`.
4. **Push the branch.** Push with an explicit refspec to that new branch in `https://github.com/GrokForum/crimewatch-site.git`. Never push to `main`, and never force-push.
5. **Open a pull request.** Open a pull request against `crimewatch-site` `main`. Its description names the source commit, the site base commit, the head commit and the change type, so the release coordinator can merge a daily edition without further approval.
6. **Wait for the check.** Wait, for a bounded time, until `pr-check / build-and-test` from GitHub Actions reports success on the exact head commit of the pull request.
7. **Merge.** The release coordinator confirms that the site `main` is still the recorded base, that the pull request head is the commit that passed, and, for a normal change, that approval by the CAB applies to that content. The release coordinator then squash-merges with `gh pr merge <number> --repo GrokForum/crimewatch-site --squash --match-head-commit <head-sha>`, without `--delete-branch`. The branch is kept.
8. **Verify.** Confirm that the merged tree is identical to the tree that passed the check. Wait, for a bounded time, for the GitHub Pages deployment of the merged commit to succeed. Then check the live site at https://crimewatch.grokforum.site/: the live `manifest.json` and a sample of changed and unchanged files match the merged files, removed files are no longer served, and the DRAFT banner, noindex and `robots.txt` restrictions remain.

## Temporary exception before implementation

Until publishing through pull requests is implemented, the required status check `pr-check / build-and-test` is held on `GrokForum/crimewatch-site` only, because daily publications still push directly to its `main`. This matches the exception already approved for PoliticianWatch.

The exception does not apply to `GrokForum/crimewatch-sa`, which gets its required check as planned. It also does not delay the other protections on either repository: approval of all fork pull-request workflow runs, and rules preventing force pushes and deletion of `main`. During this period, every copy still uses `pipeline/publish_to_site.sh` at #64 or later. The exception ends when the required check is enabled as described below.

## Failure handling

If any step before the merge fails, the publication stops, stays unmerged and is reported as failed to the release coordinator. There is no fallback to a direct push or to an administrator bypass.

- **Build, gate, copy or diff failure:** do not push. Correct the cause through the appropriate standard or normal change.
- **Wrong repository, dirty checkout or attempt to use `main`:** refuse before copying or pushing. Do not discard unrelated work in a dirty checkout.
- **Push or pull-request creation failure:** check the remote state first. If the branch was pushed but the pull request was not created, open the pull request for that existing branch. Otherwise, leave the failed branch in place and start again on a new branch.
- **Failed, cancelled, skipped or missing check, or a timeout:** do not merge. A failure with a clear transient cause may be rerun once on the same head. Otherwise close the pull request, keep its branch, and prepare a corrected publication.
- **Pull request head changes:** any new head must pass the check itself before merging.
- **Site `main` changes before the merge:** do not merge the stale pull request. Close it, keep its branch, and recreate the publication from the new site `main`.
- **Merge result is unclear:** read the pull request and site `main` before taking any further action, to avoid a duplicate merge.
- **Pages deployment or live verification fails after merging:** report the publication as failed and pause further publications. If the deployment is only delayed, recheck once within the time limit. If the deployment failed or the live content is wrong, use a revert pull request. A bad published update is recorded as an incident and a problem record, and the gate is fixed through CAB.
- Waiting ends at a fixed limit. There is no continuous or overnight polling.

## Rollback

A published change is undone with a revert pull request. The publisher creates a fresh branch from the current site `main`, runs `git revert` on the squash commit of the publication, pushes that branch and opens a pull request. The pull request must pass `pr-check / build-and-test` on its exact head. The release coordinator squash-merges it with `--match-head-commit`, keeps the branch, and verifies the Pages deployment and the live site as in step 8.

The revert must not remove or alter the site's `.github/`, `tests/` or `changes/` folders. If the revert conflicts with later changes, stop and prepare a corrected publication through the normal flow. Never force-push or delete branches to roll back. A daily edition that published bad content is reverted first, then recorded as an incident. The underlying defect in the source repository is corrected before the next edition, so that edition does not publish the same content again.

## Implementation and planned files

After approval by the CAB, implement this proposal in a separate pull request.

- `GrokForum/crimewatch-sa`: add the branch, pull request, check and verification steps around `pipeline/publish_to_site.sh`, add tests, and update `pipeline/README.md` and the daily publication procedure.
- `pipeline/publish_to_site.sh`, lines 18–19: reword the comment that begins "This mirrors the CrimeWatch deploy rsync". Proposed text: "Every publication copies its build with this script. It excludes changes/ and _config.yml and also preserves licence files, CNAME, README.md, STATUS.md, .git, and the root .github/ and tests/ folders." This removes the reference to a separate deployment copy. Update the similar comment on line 16 of `pipeline/tests/test_publish_to_site.py` at the same time. These are comment-only edits.
- `GrokForum/crimewatch-site`: record the later settings change in a new file under `changes/`.

This document changes none of those files.

## What stays

- The copy behaviour of `pipeline/publish_to_site.sh`: `--delete` without `--delete-excluded`, and every existing exclusion, including `changes/`, `_config.yml`, and the root `.github/` and `tests/` folders.
- Existing content, privacy and source gates, and the two reviews required for normal changes.
- GitHub Pages continues to serve `crimewatch-site` from `main`. The pull-request workflow remains read-only and never deploys.
- `CW_INDEXABLE` stays unset, and the site keeps its DRAFT banner, noindex and robots restrictions.

## Tests to add when implementing

Use temporary local Git repositories and a fake GitHub interface, with no network access.

- A successful publication creates a new branch from the current site `main`, commits with the required identity, pushes with an explicit refspec, opens a pull request, and merges only after a successful check, using squash and `--match-head-commit`, and keeps the branch.
- The only copy operation calls `pipeline/publish_to_site.sh`, and an older copy script without the `.github/` and `tests/` exclusions is refused.
- Existing publish tests still pass with `rsync` installed: `changes/`, `_config.yml`, licence and repository files, and the root `.github/` and `tests/` folders remain unchanged, while stale generated files are deleted.
- The flow refuses to push to `main`, to force-push, to use another remote, or to use a dirty checkout.
- No change after copying produces no commit and no pull request.
- A failed build or privacy gate prevents copying and pushing.
- Failed, cancelled, skipped, missing and timed-out checks, and a successful check on a different commit or from a different application, all prevent merging.
- A changed site `main` or a changed pull-request head prevents merging, as does a concurrent second publication.
- A daily edition that passes its gates proceeds without per-edition approval; a normal change without approval by the CAB does not merge.
- A merged-tree mismatch, a failed Pages deployment, a missing live file or a live hash mismatch marks the publication as failed.
- A revert pull request restores the previous content, preserves the site's own folders, and passes through the same check and merge steps. Run this rollback test before the first production use.
- Disable each new guard in turn and confirm that at least one test fails.

## Settings change after implementation

The first publication through the new flow is verified before the setting changes. After the implementation has two passing reviews on the same head, approval by the CAB, and a successful first publication verified on the live site, the release coordinator applies the ruleset already proposed in crimewatch-site #6 to `GrokForum/crimewatch-site` `main`:

- Require the status check `pr-check / build-and-test` from GitHub Actions (integration 15368).
- Require no approving pull-request review, so the single repository account can still merge. Publishing instructions prohibit direct pushes to `main`.
- Keep the existing rules preventing force pushes and deletion, and keep fork pull-request approval set to `all_external_contributors`.

Read back the active rules for `main` through the GitHub API, confirm that the next normal publication merges and deploys, and record the actual settings in a new change record. From then on, the temporary exception no longer applies.

## Success criteria

All tests above pass. A publication and a revert both complete through pull requests. The live site serves exactly the content that passed the check. The required check is active on `crimewatch-site` `main`, and daily editions still publish without per-edition approval.

## Rollback of this change

Leave this documentation pull request unmerged, or revert its merge with a forward commit, to return to the content at `e4fa8748009d1141f02d16775ff6977c20b00370`.

If the implemented flow later needs to be withdrawn, pause publications. The release coordinator removes the site's required check and pull-request requirement only with approval by the CAB, records that settings change, and then reverts the implementation through a pull request. The root `.github/` and `tests/` exclusions, and the protection against force pushes and deletion, remain.
