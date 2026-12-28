# How the directory works

[Update Bounties](/.github/workflows/update-bounties.yml) checks for a successful publication at 02:17 and 14:17 UTC. The first successful run each UTC day publishes the directory. A missed run, failed scan, unavailable PR history or missing quote for a supported reward triggers another attempt at the next scheduled check. A manual dispatch forces a refresh. The scanner reads public issues and PRs without posting to any target repository.

## What gets listed

1. Read [individual repositories](/src/config/tracked_repos.json) and [organizations](/src/config/tracked_orgs.json). Skip archived, disabled and private organization repositories and deduplicate names without regard to case.
2. Fetch open issues. The GitHub issues API returns PRs too, so the scanner excludes those entries.
3. Count only issues that carry a bounty label, such as `bounty`, `B-100 ERG`, `Bounty - 100 SigUSD` or `500 RSN Bounty`. Use the explicit amount label first. With only a plain `bounty` label, look for an explicit reward in the issue title, then its description. A contributor's title alone cannot advertise a reward. [Proposals](/data/proposals.md) appear separately.
4. Show the target project's assignees and [status labels](reviewer-guide.md). Projects can change them at any time. The next scan removes issues that are closed, paid, cancelled or no longer carry a bounty label.
5. Read each issue's GitHub timeline. Show open and merged PRs that cross-reference that exact issue from the same repository. Exclude duplicate references, closed unmerged PRs and cross-project links. A failed check is marked unavailable and retried on the next scan.

## Reading the numbers

The [summary](/data/summary.md) totals labelled open issues, including assigned work and [possible partial fixes](/data/possibly-resolved.md). The unassigned view excludes locked issues and those with assignees or claim status labels. Issues with a verified timeline and no open or merged PR references appear first. A locked discussion has a **View issue** link. The [scan report](/data/status.md) counts unassigned issues with linked work. The action opens the discussion first if there are comments, PR references, a status, an assignee, unclear terms or an unavailable history check.

## Conversion estimates

The [currency summary](/data/summary.md#currencies) counts every listed issue once. Identical reward labels collapse. Different labels may describe tiers or alternatives, so the scan shows each amount and excludes that issue from the ERG estimate. Unclear amounts and currencies without a usable price also stay out of rankings. [Check the exclusions](/data/status.md#conversion-estimates) and confirm terms with the project.

For each [rate](/data/currency_prices.md), the scanner reads a specific unspent box from [Ergo Explorer](https://docs.ergoplatform.com/dev/stack/explorer/). It retries through [ErgoScan](https://ergoscan.me/) if needed. The [configured IDs](/src/api/currency_client.py) identify the pool or oracle. The transaction must contain the box and have a recent timestamp.

- **SigUSD, GORT and RSN** use the ERG reserve divided by the token reserve, adjusted for decimals. This is an indicative price before fees or slippage. The directory accepts pool updates up to seven days old.
- **Gold** uses the [gold oracle](https://github.com/ergoplatform/oracle-core/blob/8cc0ab8d0ec1186b107fcd23feb8d3c08994fce5/core/src/datapoint_source/erg_xau.rs#L39-L69). Divide nanoERG per kilogram by 10¹² to get ERG per gram.
- **BENE** retains the directory's assumption of one US dollar per token. The [ERG/USD oracle](https://github.com/ergoplatform/eips/blob/master/eip-0015.md) supplies the dollar conversion. Verify the value with the project. Both oracle quotes expire after 24 hours.

The high-value page includes estimates strictly above 1,000 ERG. All estimates include assigned issues and work with related PRs. They do not establish a payout or reserve funds.

## Earlier submissions

The [legacy index](/submissions/triage.md) preserves the original project links for 30 requests plus the 22 submissions reported in [#196](https://github.com/ErgoDevs/Ergo-Bounties/issues/196). It stays available after the directory PRs close. The target project records decisions. The [scan report](/data/status.md) replaces the weekly ops issue.

See the [maintainer runbook](maintainer-runbook.md) for validation, retries and local commands.
