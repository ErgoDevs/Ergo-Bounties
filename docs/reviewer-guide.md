# Manage a bounty in your project

Use the issue in the repository that owns the work. The scheduled scan reads public GitHub activity. You do not need to install a bot or grant Ergo-Bounties write access.

| Your action on the issue | What the directory shows after refresh |
|---|---|
| Leave a `[Bounty Proposal]` request unlabelled or use `bounty:proposal` | A separate [proposal](/data/proposals.md), excluded from totals |
| Add `bounty` with the amount in the issue, or use an amount label such as `B-100 ERG` or `Bounty - 100 SigUSD` | A listing that links directly to your issue |
| Assign the contributor | Assigned, with the GitHub username |
| Add `Reserved`, `claimed`, `in progress`, `bounty:claimed` or `bounty:in-progress` | In progress, including on projects that cannot assign external contributors |
| Add `bounty:review` or `bounty:approved` | In review or approved |
| Close the issue, remove the bounty label, or add `bounty:paid` or `bounty:cancelled` | Removed from open listings and totals |

Use one amount label for a single reward. When the amount changes, replace the old label. If you use multiple amount labels, the directory shows all amounts and leaves the issue out of the ERG estimate. Describe any tiers or alternatives on the issue.

Keep the bounty label alongside any optional status label. Remove superseded status labels when work changes hands. To reopen a claim, clear assignments and status labels and keep the issue open with its bounty label.

## Reviewing work

Confirm scope, deadline, amount and currency on the issue. Ask the contributor to reference the issue in a PR in the same repository. GitHub cross-references let the directory show open and merged work. A merged reference is a prompt to check remaining scope. It cannot approve a payment or close the listing.

When paying, confirm the recipient and transfer through your project's usual process. Record completion on the issue. Ergo-Bounties neither collects payout details nor sends funds. [Earlier records](/submissions/README.md) are historical.
