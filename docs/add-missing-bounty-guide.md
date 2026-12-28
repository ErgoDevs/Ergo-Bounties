# Propose work or report a missing listing

## Start with the target repository

Search that project's issues and PRs. If the work already has an issue, ask the maintainer there. Otherwise, open one issue in the repository where you would contribute.

Start the title with `[Bounty Proposal]`. Describe the problem, scope, verification steps and any related PR. Ask whether the project has funding, who will review the work and what reward terms apply. Keep payment details private.

The next daily scan lists proposals from tracked projects on the [proposals page](/data/proposals.md). A suggested price stays out of the advertised total. A [project maintainer](reviewer-guide.md) can publish the bounty by adding a bounty label.

## If the listing is missing

- Check that the issue is public, open and labelled, and that it is an issue rather than a work PR.
- Check [tracked organizations](/src/config/tracked_orgs.json) and [individual repositories](/src/config/tracked_repos.json). New repositories in tracked organizations are discovered automatically.
- Check the [latest scan](/data/status.md) against the time the project added the label. If the data is old, use the original issue and check the [refresh workflow](https://github.com/ErgoDevs/Ergo-Bounties/actions/workflows/update-bounties.yml).
- For a project outside the scan, keep claim and payment discussions on the project's issue. Directory inclusion is optional.
- Keep using the target issue even if a listing is missing. Directory collaborators can [record a scanner bug](https://github.com/ErgoDevs/Ergo-Bounties/issues/new?template=missing-bounty.yml) with the source URL. The directory is unmonitored.
