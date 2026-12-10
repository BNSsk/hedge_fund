"""Read signed MRF investor activity from a transfer-agent export."""

import re
from collections import defaultdict
from collections.abc import Collection, Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import BinaryIO, NamedTuple
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


class TransferAgentError(ValueError):
    """An upload problem that Fund Accounting can correct."""


class TransferRow(NamedTuple):
    date: date
    share_class: str
    transaction_type: str
    amount: Decimal
    month: str


HEADERS = ("date", "share class", "transaction type", "amount (gbp)")
FOOTERS = {"total subscriptions (gbp)": "SUB", "total redemptions (gbp)": "RED"}
VENDOR_NOTE = "transfers between classes are not included in the totals."
TITLE_DATES = re.compile(
    r"\((\d{1,2} [A-Za-z]+)(?: (\d{4}))? to (\d{1,2} [A-Za-z]+ \d{4})\)",
    re.IGNORECASE,
)


def _label(value: object) -> str:
    return " ".join(value.split()).casefold() if isinstance(value, str) else ""


def _coverage(title: str) -> tuple[date, date] | None:
    match = TITLE_DATES.search(title)
    if not match:
        return None
    start_day, start_year, end_day = match.groups()
    try:
        end = datetime.strptime(end_day, "%d %B %Y").date()
        start = datetime.strptime(f"{start_day} {start_year or end.year}", "%d %B %Y").date()
        if not start_year and start > end:
            start = start.replace(year=end.year - 1)
        if start > end:
            raise ValueError
    except ValueError as exc:
        raise TransferAgentError(f"Invalid date range in the transfer-agent title: {match[0]}.") from exc
    return start, end


def _header(rows: Iterator) -> tuple[list[int], tuple[date, date] | None]:
    coverage = None
    for number, row in rows:
        labels = [_label(value) for value in row]
        if all(header in labels for header in HEADERS):
            if any(labels.count(header) > 1 for header in HEADERS):
                raise TransferAgentError(f"Transactions row {number} has a duplicate required header.")
            return [labels.index(header) for header in HEADERS], coverage
        for label in labels:
            if label.startswith("transfer agent transaction report"):
                coverage = _coverage(label)
    raise TransferAgentError(
        "Unrecognized Transactions layout. Expected Date, Share class, Transaction type and Amount (GBP)."
    )


def _amount(value: object, number: int) -> Decimal:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            raise InvalidOperation
    except InvalidOperation as exc:
        raise TransferAgentError(f"Transactions row {number} needs a numeric GBP amount.") from exc
    return amount


def _date(value: object, number: int) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise TransferAgentError(f"Transactions row {number} needs an Excel date or YYYY-MM-DD in Date.")


def _read_rows(sheet, report_month: date, class_codes: Collection[str]) -> list[TransferRow]:
    # Some producers leave the worksheet dimension at its size before new rows were appended.
    sheet.reset_dimensions()
    rows = enumerate(sheet.values, start=1)
    columns, coverage = _header(rows)
    current = report_month.replace(day=1)
    previous = (current - timedelta(days=1)).replace(day=1)
    result = []
    footer_values = {}
    file_totals = defaultdict(Decimal)

    for number, row in rows:
        filled = [value for value in row if value is not None and value != ""]
        if not filled:
            continue
        if len(filled) == 1 and (
            _label(filled[0]) == VENDOR_NOTE or _label(filled[0]).startswith(("note:", "notes:"))
        ):
            continue

        footer = next((value for value in filled if _label(value) in FOOTERS), None)
        if footer is not None:
            kind = FOOTERS[_label(footer)]
            amounts = [value for value in filled if _label(value) not in FOOTERS]
            if len(filled) != 2 or len(amounts) != 1 or kind in footer_values:
                raise TransferAgentError(f"Transactions row {number} has an invalid or duplicate {kind} footer.")
            footer_values[kind] = (_amount(amounts[0], number), number)
            continue

        raw_date, share_class, kind, value = (row[i] if i < len(row) else None for i in columns)
        when = _date(raw_date, number)
        amount = _amount(value, number)
        if not isinstance(share_class, str) or not share_class.strip():
            raise TransferAgentError(f"Transactions row {number} is missing its share class.")
        if not isinstance(kind, str) or not kind.strip():
            raise TransferAgentError(f"Transactions row {number} is missing its transaction type.")
        share_class, kind = share_class.strip(), kind.strip()
        if coverage is None or coverage[0] <= when <= coverage[1]:
            file_totals[kind] += amount
        if when.replace(day=1) in (previous, current):
            if share_class not in class_codes:
                raise TransferAgentError(f"Transactions row {number} has unknown share class '{share_class}'.")
            if kind not in {"SUB", "RED", "TRF"}:
                raise TransferAgentError(f"Transactions row {number} has unknown transaction type '{kind}'.")
            result.append(TransferRow(when, share_class, kind, amount, when.isoformat()[:7]))

    for kind, (reported, number) in footer_values.items():
        if reported != file_totals[kind]:
            raise TransferAgentError(
                f"Transactions row {number}: {kind} footer is {reported:,.2f} GBP, "
                f"but detail for the vendor period totals {file_totals[kind]:,.2f} GBP."
            )
    return result


def read_transfer_agent(
    source: Path | BinaryIO, report_month: date, class_codes: Collection[str]
) -> list[TransferRow]:
    """Return the selected and prior months in source order after checking vendor totals."""
    try:
        workbook = load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            if "Transactions" not in workbook.sheetnames:
                raise TransferAgentError("Unrecognized transfer-agent layout. Expected a Transactions sheet.")
            return _read_rows(workbook["Transactions"], report_month, class_codes)
        finally:
            workbook.close()
    except TransferAgentError:
        raise
    except (InvalidFileException, BadZipFile, KeyError, OSError, ParseError, ValueError) as exc:
        raise TransferAgentError("Could not read the transfer-agent workbook. Upload a valid .xlsx file.") from exc
