# Part D - Running this nightly

**Schedule.** A cron or Airflow task at about 02:00 runs `python -m src.run --as-of $(date +%F)`. The date is passed in, so a missed
night is repaired by re-running that date; the load replaces that date's snapshot and run_log row, and the other tables are rebuilt in one
transaction, so a retry is always safe. A failed run leaves the previous warehouse intact (the transaction rolls back).

**Detecting a bad run.** `run_log` stores row counts per stage as JSON for every date. After each run, compare with the previous date and alert on:
- input rows down more than ~20% or an empty file (extract failure);
- reject rate above a tolerance (today 27 of 1,471 rows, about 1.8%) or any new reject reason;
- the reconciliation `assert` failing (the run stops);
- any team queue moving more than ~30% day on day, or a queue going empty;
- stage transitions in `lead_stage_snapshot` that should not happen (a customer becoming a Subscriber).

**Changing a rule without rewriting history.** Thresholds live in `config/rules.json` and the version is written to every
`lead_lifecycle` and `lead_stage_snapshot` row. Snapshots are keyed `(snapshot_date, lead_id)` and are append-only across dates, so changing
"SQL from 60 to 70" means bumping `rules_version` to 1.1 and running forward: yesterday's rows keep 1.0 and today's carry 1.1. To compare, run
the new rules over the same date into a scratch warehouse and diff; do not backfill silently. Past rows can be reclassified only
deliberately, with the new version tag attached.
