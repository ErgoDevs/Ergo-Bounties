# Directory maintenance

The target project handles each [bounty decision](reviewer-guide.md). Normal operation needs no approvals in Ergo-Bounties.

## Scheduled jobs

- At 00:00 UTC, `update-bounties.yml` reads target issues and timelines. It validates and publishes `data/` and the README badges.
- At 09:00 UTC, `triage-submission-prs.yml` runs in dry-run mode and publishes only `submissions/triage.md`. It needs read access to PRs and issues. Scheduled runs never label, comment on or close PRs.
- On Mondays at 09:30 UTC, `ops-status.yml` refreshes the directory's own ops issue. Health counts include only PRs that add or change submission JSON.

All three jobs support manual dispatch. Directory publication and legacy tracking share a concurrency group to avoid simultaneous pushes.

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
