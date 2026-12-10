"""Generate the monthly MRF report from the local portal and one approved upload."""

import argparse
import os
import re
import sys
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from flask import Flask, render_template, request, send_file

from config import CLASSES
from ledger import LedgerUnavailable, MissingLedger, load_ledger
from transfer_agent import TransferAgentError, read_transfer_agent
from workbook import WorkbookError, build_workbook

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "data" / "hedging_report_2026-11.xlsx"
app = Flask(__name__)
app.config["OUTPUT_DIR"] = ROOT / "outputs"


def periods(selection):
    """Return the first days of the report, redemption and NAV months."""
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", selection or ""):
        raise ValueError("Choose a report month and year.")
    try:
        report = date.fromisoformat(selection + "-01")
        redemption = (report - timedelta(days=1)).replace(day=1)
        nav = (redemption - timedelta(days=1)).replace(day=1)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Choose a report month with two preceding calendar months.") from exc
    return report, redemption, nav


def generate(selection, get_upload, output_dir):
    report, redemption, nav = periods(selection)
    ledger = load_ledger(nav)
    # Defer access to the multipart body (or CLI file) until the ledger is available.
    source, filename = get_upload()
    if not filename or Path(filename).suffix.lower() != ".xlsx":
        raise TransferAgentError("Select one transfer-agent workbook in .xlsx format.")
    rows = read_transfer_agent(source, report, [code for _, _, code in CLASSES])
    content = build_workbook(TEMPLATE, report, nav, redemption, ledger.rows, rows, ledger.nav_total)

    target = Path(output_dir) / f"hedging_report_{selection}.xlsx"
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".hedging-", delete=False) as pending:
        temp_path = Path(pending.name)
    try:
        temp_path.write_bytes(content)
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return target, content


def uploaded_workbook():
    uploads = request.files.getlist("upload")
    if len(uploads) != 1:
        raise TransferAgentError("Select one transfer-agent workbook in .xlsx format.")
    return uploads[0].stream, uploads[0].filename


def screen(selection, error=None, status=200):
    return render_template("index.html", selection=selection, error=error), status


@app.get("/")
def index():
    return screen(request.args.get("month", date.today().strftime("%Y-%m")))


@app.post("/generate")
def download():
    selection = request.args.get("month", "")
    try:
        target, content = generate(selection, uploaded_workbook, app.config["OUTPUT_DIR"])
    except LedgerUnavailable as exc:
        return screen(selection, str(exc), 503)
    except (MissingLedger, TransferAgentError, WorkbookError, ValueError) as exc:
        return screen(selection, str(exc), 422)
    except OSError:
        return screen(selection, "Could not read the template or save the report. Check file access and close any open output workbook.", 500)
    response = send_file(
        BytesIO(content), as_attachment=True, download_name=target.name,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response.cache_control.no_store = True
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="open the local reporting service")
    serve.add_argument("--port", type=int, default=5000)
    run = commands.add_parser("generate", help="save a workbook from the command line")
    run.add_argument("--month", required=True, metavar="YYYY-MM")
    run.add_argument("--upload", required=True, type=Path)
    run.add_argument("--output-dir", type=Path, default=app.config["OUTPUT_DIR"])
    args = parser.parse_args()
    if args.command == "serve":
        app.run(host="127.0.0.1", port=args.port, debug=False)
        return 0
    try:
        path, _ = generate(args.month, lambda: (args.upload, args.upload.name), args.output_dir)
    except (LedgerUnavailable, MissingLedger, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
