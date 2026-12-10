# Generate and reconcile the monthly Mithya Retail Fund hedging report

**Source branch** `codex/monthly-hedging-report`

**Target branch** `main`

## Change

Fund Accounting can select a month, upload one approved transfer-agent workbook and download a reconciled report. The [December workbook](outputs/hedging_report_2026-12.xlsx) is included for review. The [README](README.md) covers startup, month-end use, corrections and tests. The [AI session transcript](AI_SESSION.md) records the assignment and the assistant's user-facing work updates.

## Inputs and calculation

Flask serves a loopback-only form. Both the form and CLI use the same generator. PyMySQL connects as the repository's `readonly` user and reads the MRF posting periods, cumulative journal detail and a separate fund-level NAV sum in one read-only snapshot. The exact-period check runs before the upload is opened. A missing period and an unavailable MySQL server produce distinct errors.

The application reads **Transactions** directly by header. It preserves signed details, including class transfers, and checks the vendor's footer totals against the detail for the vendor period. December's £4,643,648.85 subscriptions footer covers November and December. The December Report cell D8 uses £3,244,270.13 for December alone.

The generator opens the November template afresh so Finance retains its familiar four sheets, formatting and formulas. It replaces the two detail tables, updates the Rollup and Report references, then evaluates the formulas stored in the serialized workbook. It writes Excel-readable formula results and compares the saved Report totals against independent decimal source totals. This approach supports a local installation without Excel and leaves formulas available for inspection and recalculation. A failed run cannot replace a previously reconciled report.

## Verification

| Check | Result |
| --- | --- |
| Fresh checkout | Cloned the feature branch, created a new Python virtual environment, installed the requirements, passed all 13 tests and regenerated November and December with the CLI. |
| Portal seed and permissions | Verified one MRF fund, four investors, 95 batches, 117 transactions and 1,836 posted journal lines. The reporting user has SELECT on `fund_accounting`. |
| November parity | Matched every class cell and the three totals. Compared the populated values of all four tabs, including all 1,658 raw GL lines, against the supplied report. |
| December calculation | All 15 expected Report figures matched. Microsoft Excel opened the delivered workbook read-only and performed a full calculation rebuild. An unsaved £1 cash adjustment increased Class A NAV and the fund total by £1. |
| Detail and formula ranges | October contributes 178 additional GL lines. Rollup formulas reach row 1,839. The December upload contributes 14 rows, including four TRF lines. |
| Corrected upload | An additional £3.14 Class B subscription moved the transfer-agent formula end to row 18. The class and total increased by £3.14. An invalid footer preserved the last successful file. Rerunning the original upload restored its rows and totals. |
| Missing period and connection failure | January 2027 returns the exact missing November 2026 ledger message before reading the upload. An unavailable portal returns a separate HTTP 503 error. |
| Local screen | Chrome downloaded November and December from the clean checkout. The form was checked at desktop and mobile widths. A January run also displayed the correct missing-ledger error with JavaScript disabled. |

**Container verification remains open.** The host had neither Docker nor WSL, so `docker compose up -d` could not run. An isolated native MySQL 8.0.45 instance loaded the unmodified schema and seed scripts in filename order for the live queries and tests. On a Docker-capable host, run the startup, health and read-only seed checks in the README against the supplied MySQL 8.4 image.

## Finance sign-off

- Identify the approved transfer-agent file version, the dealing cutoff and the person who authorizes replacement files.
- Identify the controller or close record that confirms the NAV accounting period is closed, including the treatment of late postings. The app verifies posted lines in that period.
- Name the owner and approver for the class mapping in `config.py`. Confirm B uses portal investor `0103` and C uses `0102`, together with their corresponding transfer-agent codes.

## Submission

The supplied checkout had an unborn `main` and no Git remote. The local base commit records the seven supplied files. The feature branch contains the implementation and deliverables. Submission requires the assignment repository URL and branch-push access. Confirm its `main` baseline, publish the feature branch and open a draft merge request targeting `main` with this description.
