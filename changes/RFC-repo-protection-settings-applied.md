# Repository protection settings applied on 30 Dec 2026

- **Repository:** `GrokForum/crimewatch-sa`
- **Environment:** repository settings (applied); DEV documentation branch `chg/repo-protection-settings-applied`
- **Base commit for this record:** `3882d2759c5598a1ebc783443619d9c2959db93b`
- **Result:** SUCCEEDED. The settings were applied after the pull-request check was merged (`6e70a0aaca91aec86694126442b183ac9fb8af6e`) and were verified through the GitHub API on 30 Dec 2026 (South African Standard Time).
- **Follows:** [RFC-pull-request-ci-protection.md](RFC-pull-request-ci-protection.md)

This pull request adds only this record.

## Settings

| Setting | Before | Applied on 30 Dec 2026 |
|---|---|---|
| Workflow runs from fork pull requests | Approval required for first-time contributors (`first_time_contributors`) | Approval required for all external contributors (`all_external_contributors`) |
| Required status check on `main` | None | New active ruleset [30875178](https://github.com/GrokForum/crimewatch-sa/rules/30875178): `pr-check / build-and-test`, provided by GitHub Actions (integration 15368) |
| Force pushes and deletion of `main` | No ruleset | New active ruleset [30875181](https://github.com/GrokForum/crimewatch-sa/rules/30875181): blocks both |
| Classic branch protection | None | None (unchanged) |

Both rulesets apply only to `refs/heads/main`, with no excluded branches.

The required check does not require the pull-request branch to be up to date with `main` before merging (`strict_required_status_checks_policy: false`), and `do_not_enforce_on_create` is false. Repository administrators may bypass ruleset 30875178 only when merging pull requests (`pull_request` mode). Ruleset 30875181 has no bypass actors.

A read-only check of these settings shows that the GrokForum administrator account can merge a pull request normally once the required check passes. The check runs for pull requests to `main`, squash merging is enabled, and no approving review is required. No test merge was made.

## Exception for the published site

`GrokForum/crimewatch-site` has no required status check on `main`. Its pull-request check still runs, but it is not a merge or push requirement. Publishing currently writes directly to `crimewatch-site` `main`, and a required check would block those direct pushes. This temporary exception continues until publishing goes through pull requests, matching the exception approved for another website.

## Unchanged

No approving reviews are required. Repository visibility (public), default workflow permissions, workflows and site content are unchanged. Earlier change records are unchanged.

## Rollback

Delete rulesets 30875178 and 30875181 from `GrokForum/crimewatch-sa`, and restore fork pull-request workflow approval to `first_time_contributors`. This returns the repository to its previous state, which had no rulesets and no classic branch protection.

The documentation can be removed by reverting the commit that adds this record; reverting that commit does not change repository settings.
