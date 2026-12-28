# How the directory works

[Update Bounties](/.github/workflows/update-bounties.yml) checks for a successful publication at 02:17 and 14:17 UTC. The first successful run each UTC day publishes the directory. If a run fails or is missed, the next scheduled run tries again. A manual dispatch forces a refresh. The scanner reads public issues and PRs without posting to any target repository.

## What gets listed

1. Read [individual repositories](/src/config/tracked_repos.json) and [organizations](/src/config/tracked_orgs.json). Skip archived, disabled and private organization repositories and deduplicate names without regard to case.
2. Fetch open issues. The GitHub issues API returns PRs too, so the scanner excludes those entries.
3. Count only issues that carry a bounty label, such as `bounty`, `B-100 ERG`, `Bounty - 100 SigUSD` or `500 RSN Bounty`. Extract the value from the label first, then the issue title and description. A contributor's title alone cannot advertise a reward. [Proposals](/data/proposals.md) appear separately.
4. Show the target project's assignees and [status labels](reviewer-guide.md). Projects can change them at any time. The next scan removes issues that are closed, paid, cancelled or no longer carry a bounty label.
5. Read each issue's GitHub timeline. Show open and merged PRs that cross-reference that exact issue from the same repository. Exclude duplicate references, closed unmerged PRs and cross-project links. A failed check is marked unavailable and retried on the next scan.

## Reading the numbers

The [summary](/data/summary.md) totals labelled open issues, including assigned work and [possible partial fixes](/data/possibly-resolved.md). Unassigned means no assignment or claim label was found. The [scan report](/data/status.md) counts unassigned issues with linked work. The action opens the discussion first if there are comments, PR references, a status, an assignee or an unavailable history check.

Values in ERG are estimates. The generator uses [conversion rates](/data/currency_prices.md) and configured fallback rates when a price source is unavailable. Confirm the actual amount and currency with the project.

## Earlier submissions

The [legacy index](/submissions/triage.md) preserves the original project links for 30 requests plus the 22 submissions reported in [#196](https://github.com/ErgoDevs/Ergo-Bounties/issues/196). It stays available after the directory PRs close. The target project records decisions. The [scan report](/data/status.md) replaces the weekly ops issue.

See the [maintainer runbook](maintainer-runbook.md) for validation, retries and local commands.
