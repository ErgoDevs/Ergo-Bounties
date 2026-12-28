# Propose work or report a missing listing

## Start with the target repository

Search that project's issues and PRs. If the work already has an issue, ask the maintainer there. Otherwise, open one issue in the repository where you would contribute.

Start the title with `[Bounty Proposal]`. Describe the problem, scope, verification steps and any related PR. Ask whether the project has funding, who will review the work and what reward terms apply. Keep payment details private.

The next daily scan lists proposals from tracked projects on the [proposals page](/data/proposals.md). A suggested price stays out of the advertised total. A [project maintainer](reviewer-guide.md) can publish the bounty by adding a bounty label.

## If the listing is missing

- Check that the issue is public, open and labelled, and that it is an issue rather than a work PR.
- Check [tracked organizations](/src/config/tracked_orgs.json) and [individual repositories](/src/config/tracked_repos.json). New repositories in tracked organizations are discovered automatically.
- If a labelled issue is still missing after the daily refresh, [report a directory bug](https://github.com/ErgoDevs/Ergo-Bounties/issues/new?template=missing-bounty.yml) with the source URL.
- For a project outside the scan, a directory configuration PR can add `{"owner": "org", "repo": "project"}` to `src/config/tracked_repos.json`. The target issue supplies all bounty details.
