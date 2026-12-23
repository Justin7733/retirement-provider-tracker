# Retirement Plan Provider Tracker

Which companies run America's workplace retirement plans, and who is winning and losing them?

Every year, retirement plans file a public report (Form 5500) with the U.S. Labor Department. This project
downloads those files, cleans up the thousands of ways providers write their names, and compares each plan
from one year to the next.

## What it found (2023 to 2024 filings)

- **54,464** larger plans named a recordkeeper (the company that tracks everyone's balances) in both years.
- **1,250** switched provider. Another **409** only looked like switches: they were part of a mass move, such as
  a merger, and are counted separately.
- Largest mass move: 324 of the 397 plans at Securian (which includes Minnesota Life) went to The Standard, which
  [bought that business](https://standard.com/get-to-know-standard/newsroom/press-releases/standard-closes-acquisition-securian-financials).
- Fidelity gained the most plans, net (+280). Ascensus had the largest net loss (-63).

## How it works

```mermaid
flowchart LR
  A[Labor Dept files] --> B[Raw tables]
  A -. optional .-> S[(AWS S3 copy)]
  B --> C[Clean filings]
  C --> D[Match provider names]
  D --> E[Compare years]
  E --> F{10 checks}
  F -- pass --> G[Published tables and report]
  F -- fail --> H[Stop, keep the old tables]
```

| File | What it does |
|---|---|
| `pipeline.py` | Downloads, loads and runs the SQL steps in order |
| `sql/01_tables.sql` | Raw tables, load log, name-cleaning functions |
| `sql/02_clean.sql` | One filing per plan and year, real dates and numbers |
| `sql/03_match_providers.sql` | Decides which rows are the same provider |
| `sql/04_provider_history.sql` | Stayed, switched, mass move, scorecard |
| `sql/05_checks.sql` | Data checks; the serious ones block publishing |
| `sql/06_publish.sql` | Swaps the new tables in, all at once |
| `sql/07_report.sql` | The answers, plus five spreadsheets in `reports/` |
| `sql/08_measure_matching.sql` | Tests the name matching on hidden tax IDs |
| `seeds/provider_families.csv` | Which names belong to one parent company, and why |
| `cloud/` | Optional AWS S3 storage |
| `tests/` | 18 tests on made-up filings |
| `.github/workflows/weekly.yml` | Runs the whole pipeline on GitHub every Monday |
| `tools/alert.sh` | Opens a GitHub issue when that run fails, naming the failed checks |

## Run it (Windows PowerShell)

    .\run          download, load, check, publish
    .\step 7       the report
    .\step         type your own SQL (\q to leave)
    .\test         every test
    .\stop         stop the database

Steps 2 to 6 only work together, so use `.\run` for them. `.\step` can run 1, 7 and 8 alone.
More years: `.\run --years 2022 2023 2024` (only 2023 and 2024 have been tried).

The database program is not in git. On a new computer, put the PostgreSQL 17 "binaries" zip contents in
`tools/pgsql`, or set `PGHOST`, `PGPORT`, `PGUSER` and `PGPASSWORD` to use your own server.

## Weekly run and failure alert

Every Monday GitHub runs the whole pipeline against a fresh, temporary database. If a download, load or serious data
check fails, it opens an issue that names the problem, which GitHub can email to me. To prove the alert works, choose
**Actions > weekly pipeline > Run workflow** and tick the box that adds one bad row on purpose.

GitHub pauses scheduled runs in a public project after 60 days without activity. Runs on my own PC do not send alerts.

## Decisions worth explaining

- **Raw first.** Everything loads as text, so one odd value cannot break a load. Cleaning happens afterwards.
- **Safe to run twice.** Each file has a fingerprint (sha256). Unchanged files are skipped, and a corrected file
  replaces its old rows in one transaction, all or nothing.
- **Tax ID first, exact cleaned name second.** With tax IDs hidden, the name rule guessed 60.5% of 213,662 rows
  and was right 97.8% of the time. Near-matches were right only about 80 to 85% of the time in testing, so they go
  to a list for a person to review.
- **A failed check publishes nothing.** Yesterday's correct tables beat today's broken ones.

## Limits

- Provider details come from Schedule C, which covers larger plans and providers paid $5,000 or more.
- Filings are self-reported. "Recordkeeper" here means service code 15 or 64, and plans use codes differently.
- "Unclear" plans filed again but named no recordkeeper, so losses are undercounted, for Nationwide especially.
- 3,776 rows report negative payments, mostly Fidelity's. They are kept as filed; the reason is not in the data.
- The company families are my own list and can be wrong or out of date.
- 2024 can still change: the government refreshes these files as late and corrected filings arrive.
- The S3 copy has run on a real AWS account (December 23, 2026): 8 files uploaded, then skipped as unchanged on the
  next run. The database I query lives on one PC, not in the cloud. The tests run on GitHub after every change
