# Mithya Retail Fund monthly hedging report

Fund Accounting can generate the four-sheet MRF hedging workbook from a report month, the local accounting portal and one transfer-agent export. The December deliverable is [outputs/hedging_report_2026-12.xlsx](outputs/hedging_report_2026-12.xlsx).

## Start the portal

Use Python 3.11 or newer and Docker with Compose. Run these commands at the checkout root.

```sh
docker compose up -d
docker compose ps
```

Wait for `mysql` to show `healthy`. On first startup with an empty data directory, the supplied MySQL 8.4 image entrypoint executes `01_schema.sql` and then `02_data.sql`. The image creates the database, loads the seed and grants `readonly` SELECT access. An existing initialized volume retains its data across restarts.

Check the seeded posting periods with the reporting account. At the password prompt enter the development password from the final lines of [01_schema.sql](db/init/01_schema.sql).

```sh
docker compose exec mysql mysql -u readonly -p fund_accounting -e "SELECT b.period_code, COUNT(*) AS posted_lines FROM fund f JOIN journal_batch b ON b.fund_id=f.fund_id JOIN journal_transaction t ON t.batch_id=b.batch_id JOIN journal_line l ON l.transaction_id=t.transaction_id WHERE f.fund_code='MRF' AND b.status='POSTED' GROUP BY b.period_code ORDER BY b.period_code"
```

The seed has ten posted periods from January through October 2026, including 178 October lines and 1,836 lines in total. The app connects over TCP to `127.0.0.1:13306/fund_accounting` as `readonly`. If port 13306 is occupied, set `PORT` in the shell used for **both** Compose and the app, for example `$env:PORT = '23306'` in PowerShell. The web app has its own `--port` option.

## Install and launch

From PowerShell on Windows, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py serve
```

On macOS or Linux, create the environment with `python3 -m venv .venv` and use `.venv/bin/python` for the remaining commands. Open [the reporting screen](http://127.0.0.1:5000/). The service binds to loopback. All input files, database queries and generated reports stay local. Stop the app with Ctrl+C in its terminal. To stop the supplied portal, use `docker compose stop`.

## Monthly use and corrections

1. Select the report month and year. The screen shows the NAV, redemption and subscription months. For December these are October, November and December 2026 respectively.
2. Choose the approved transfer-agent `.xlsx` covering the preceding and selected months. For December, select only `data/transfer_agent_2026-12.xlsx`.
3. Select **Generate and download**. A successful run saves `outputs/hedging_report_YYYY-MM.xlsx` and downloads that same workbook. Open **Report** for the class figures, **Rollup** for the eight signed balances per class, and the final two tabs for the detail.
4. For a correction, close any open copy of the output, select the same month, choose the complete corrected upload and generate again. The app reloads the November template, refreshes the ledger and rebuilds the transfer-agent detail. It atomically replaces the saved monthly file after reconciliation. A failed rerun preserves the last successful file.

For the same operation from a terminal, run the generator directly.

```powershell
.\.venv\Scripts\python.exe app.py generate --month 2026-12 --upload data/transfer_agent_2026-12.xlsx
```

The CLI also accepts `--output-dir`. A validation or connection failure prints the message to stderr and exits with status 1.

## Calculation and controls

- The first query checks for a posted MRF batch **with journal lines** in the exact NAV accounting period. The export joins the fund, batch, transaction, line, investor and account tables and includes all posted accounting periods through that month. It preserves the signed amounts and text identifiers. A separate SQL sum determines NAV across the fund in the same read-only, repeatable-read snapshot.
- The upload reader locates four named headers on **Transactions**. It reads signed amounts and dates, retains in-window rows in vendor order, and derives the month from the date. It checks each supplied footer over the period in the vendor title, or over the file detail when there is no stated period. Unknown in-scope class or type codes and invalid detail identify the offending row. The transfer-agent file stays outside MySQL.
- `config.py` owns the class ordering and codes. Rollup formulas match investor, account and, for investment balances, sub-account. Report formulas link the four NAV subtotals and use class, type and month for activity. The raw sheets retain transfers and all GL account types. Redemptions reverse the signed RED sum for the preceding month. Subscriptions use the signed SUB sum for the report month.
- The generator starts with the supplied workbook on every run. It writes formulas with ranges ending at the newly generated last rows. It evaluates the saved template's SUMIFS, SUM and direct references using decimal arithmetic and stores the results alongside the live Excel formulas. It reopens the saved bytes and reconciles all three totals against the independent portal and upload totals before publishing. Excel recalculates on open.

## Test the checkout

With the seeded portal running, execute the suite and the two historical runs from the checkout root.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py generate --month 2026-11 --upload data/transfer_agent_2026-11.xlsx
.\.venv\Scripts\python.exe app.py generate --month 2026-12 --upload data/transfer_agent_2026-12.xlsx
.\.venv\Scripts\python.exe app.py generate --month 2027-01 --upload data/transfer_agent_2026-12.xlsx
```

The last command should exit with `General ledger transactions are not given for November 2026.` A connection error has its own message and HTTP 503 status. The tests use temporary output directories, compare every populated November sheet to the template, check all December class values, and exercise corrected, longer and invalid uploads.

| Report | NAV (GBP) | Redemptions (GBP) | Subscriptions (GBP) |
| --- | ---: | ---: | ---: |
| November 2026 | 104,884,999.11 | 1,836,978.74 | 1,399,378.72 |
| December 2026 | 105,023,029.21 | 2,607,795.32 | 3,244,270.13 |

**Verification environment.** The development machine lacked Docker and WSL. Application and workbook checks used an isolated native MySQL 8.0.45 instance initialized with the two supplied SQL files in order. Container startup, the MySQL 8.4 entrypoint and Compose health remain to be verified on a Docker host. Microsoft Excel independently recalculated the delivered December workbook and reproduced all 15 expected figures.

## Finance review

Before release, record the approved transfer-agent file version and cutoff, including how late corrections are authorized. Confirm the NAV period's close and posting cutoff against the controller's close record. The portal exposes posted batches and lines but has no period-close flag. Assign an owner and approver for changes to the class mappings in `config.py`, particularly the B and C investor codes.
