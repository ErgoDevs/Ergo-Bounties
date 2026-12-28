# Directory maintenance

The target project handles each [bounty decision](reviewer-guide.md). Normal operation needs no approvals in Ergo-Bounties.

## Unattended operation

[Update Bounties](https://github.com/ErgoDevs/Ergo-Bounties/actions/workflows/update-bounties.yml) runs on `main` at 02:17 and 14:17 UTC. The second run skips the scan when `data/all.md` and `data/status.md` both carry today's matching UTC timestamp. Manual dispatch always scans. No separate token, issue, reviewer or submission PR is required.

The workflow checks the generated output and runs the test suite before publishing only `data/` and `README.md`. A failed scan leaves the previous publication intact. A competing push cannot be overwritten. Missing PR histories and fallback exchange rates are listed in [directory status](/data/status.md). Verify terms on the target issue.

If both attempts fail, inspect the [runs](https://github.com/ErgoDevs/Ergo-Bounties/actions/workflows/update-bounties.yml). Check GitHub API availability, quota and repository Actions permissions. After recovery, dispatch a refresh on `main` or let the next scheduled attempt run. If Actions has been disabled, a repository administrator must restore it.

The [request index](/submissions/triage.md) is a fixed record. No job creates an ops issue, overwrites the archive or reviews historical claims. The local ops command only prints its report.

## Unmonitored intake

If nobody will review public submissions, keep the repository and its history public. Under **Settings → General → Features**, set both [Issues](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/disabling-issues) and [Pull requests](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/disabling-pull-requests) to **Collaborators only**. Keep both features enabled so contributors can still read their original requests. This is a repository setting, separate from the refresh workflow.

Before retiring the old queue, verify a successful refresh on `main` and check that the [request index](/submissions/triage.md) links to each original PR, target issue and work PR. Close only the reviewed directory items. Keep the original branches and leave payment, assignment and review decisions to the target project.

## Verify locally

Use Python 3.10 or newer and Ruby for workflow syntax checks.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./test.sh
```

For live reads, set `GITHUB_TOKEN` in the environment. Keep credentials out of logs. These commands write only local files or standard output.

```bash
./scripts/run_live_update.sh
python scripts/triage_submission_prs.py --dry-run --write-dashboard /tmp/ergo-triage.md --exit-zero
python scripts/update_ops_issue.py --dry-run
```

## Investigate a discrepancy

- Check the target issue's current labels, assignments and PR references. The issue may have changed since the timestamp in `data/all.md`.
- Check the project scope in `src/config/tracked_orgs.json` and `src/config/tracked_repos.json`. Fix scan inputs or generators and rerun the update. Generated tables do not control claims.
- For a legacy submission, run `python scripts/triage_submission_prs.py --dry-run --pr NUMBER`. The reader retries transient downloads and falls back to authenticated GitHub Contents at the head repository and exact commit. Unavailable files or API checks are deferred. Only actual JSON decoding failures count as invalid JSON.
- Keep existing PR history and archived records. Resolve ownership, eligibility or payment questions on the target issue. A local check never reopens a PR.
