# CRM Lifecycle ETL

Cleans five CRM extracts, de-duplicates leads, scores them, assigns every clean lead one lifecycle stage,
one team, a priority and a readable reason, and loads a SQLite warehouse plus one queue file per team.

## Run
```bash
pip install -r requirements.txt          # only pytest; the pipeline itself is standard-library Python 3.9+
python -m src.run --as-of 2026-11-16     # "today" is a parameter; the system clock is never read
python -m pytest -q                      # 26 tests
python -m src.run_sql                    # runs sql/analytics.sql and prints each answer (results are also embedded in the .sql file)
```
Outputs: `output/warehouse.db`, `output/queues/<team>.csv` (one per team, header-only if empty),
`output/rejects.csv`. Thresholds and weights live in `config/rules.json` (stamped as `rules_version` on every row).
Re-running the same date gives identical results and no duplicates.

## Layout
`src/clean.py` field rules and quarantine reasons - `src/dedupe.py` email match + id remap -
`src/score.py` lead score - `src/rules.py` lifecycle precedence (pure function) - `src/load.py` warehouse and files -
`src/run.py` orchestration, logging, reconciliation. Docs: `docs/lifecycle_design.md` (Part A),
`docs/decisions.md`, `docs/operations.md` (Part D). SQL answers: `sql/analytics.sql`, results in `sql/analytics_results.md`.

## Row counts for the supplied data (every stage is logged and asserted to reconcile)
| file | input | clean | rejected | merged duplicates |
|---|---|---|---|---|
| leads | 259 | 240 survivors | 9 | 10 |
| activities | 963 | 942 | 15 | 6 |
| opportunities | 99 | 99 | 0 | 0 |
| orders | 68 | 66 | 2 | 0 |
| tickets | 82 | 81 | 1 | 0 |

`input = clean + rejected + merged duplicates` is an `assert` in the run, so a row cannot disappear silently.
