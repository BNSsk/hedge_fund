"""Generate the four-sheet MRF workbook from the November template."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.formula import Tokenizer
from openpyxl.utils.cell import range_boundaries, range_to_tuple

from config import CLASSES


GL_HEADERS = ("Date", "Investor", "Account", "Sub-account", "Account name",
              "Account type", "Amount (GBP)")
TA_HEADERS = ("Date", "Share class", "Transaction type", "Amount (GBP)", "Month")
# One entry per item in each Rollup block, in the template's order.
BALANCES = (("1200", "10"), ("1200", "20"), ("1200", "30"), ("1200", "40"),
            ("1010", None), ("1100", None), ("2010", None), ("2100", None))
ZERO = Decimal("0")
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class WorkbookError(ValueError):
    """The generated report could not be reconciled."""


def _replace_detail(sheet, headers, rows):
    styles = [cell._style for cell in sheet[4]]
    sheet.delete_rows(4, sheet.max_row - 3)
    for cell, label in zip(sheet[3], headers, strict=True):
        cell.value = label
    for row_number, row in enumerate(rows, start=4):
        for column, (value, style) in enumerate(zip(row, styles, strict=True), start=1):
            # The template uses ISO date strings with General formatting.
            cell = sheet.cell(row_number, column, value.isoformat() if isinstance(value, date) else value)
            cell._style = style


def _sumifs(sheet, amount_column, last_row, criteria):
    def source(column):
        return f"'{sheet.title}'!${column}$4:${column}${max(4, last_row)}"

    arguments = [source(amount_column)]
    for column, value in criteria:
        arguments.extend((source(column), f'"{value}"'))
    return "SUMIFS(" + ",".join(arguments) + ")"


def _fill_rollup(rollup, gl):
    last_row = gl.max_row
    for index, (label, investor, _) in enumerate(CLASSES):
        first = 4 + index * 11
        rollup[f"A{first - 1}"] = label
        for offset, (account, sub_account) in enumerate(BALANCES):
            criteria = [("B", investor), ("C", account)]
            if sub_account is not None:
                criteria.append(("D", sub_account))
            rollup[f"B{first + offset}"] = "=" + _sumifs(gl, "G", last_row, criteria)
        rollup[f"B{first + 8}"] = f"=SUM(B{first}:B{first + 7})"


def _fill_report(report, agent, report_month, nav_month, redemption_month):
    report["A1"] = f"Mithya Retail Fund - hedging report - {report_month:%B %Y}"
    labels = ("Share class", f"NAV ({nav_month:%b %Y})",
              f"Redemptions ({redemption_month:%b %Y})", f"Subscriptions ({report_month:%b %Y})")
    for cell, label in zip(report[3], labels, strict=True):
        cell.value = label
    for index, (label, _, code) in enumerate(CLASSES):
        row = 4 + index
        report[f"A{row}"] = label
        report[f"B{row}"] = f"='Rollup'!$B${12 + index * 11}"
        for column, kind, month, sign in (("C", "RED", redemption_month, "-"),
                                          ("D", "SUB", report_month, "")):
            criteria = [("B", code), ("C", kind), ("E", month.strftime("%Y-%m"))]
            report[f"{column}{row}"] = "=" + sign + _sumifs(agent, "D", agent.max_row, criteria)
    for column in "BCD":
        report[f"{column}8"] = f"=SUM({column}4:{column}7)"


def _calculate(wb):
    """Evaluate just the template's three formula forms on the serialized cells.

    Resolve the actual sheet names, ranges and criteria from formula text. This
    keeps cached results independent of the portal and upload control totals.
    """
    cache = {"Rollup": {}, "Report": {}}

    def values(reference, sheet):
        if "!" in reference:
            name, bounds = range_to_tuple(reference)
            sheet = wb[name]
        else:
            bounds = range_boundaries(reference)
        left, top, right, bottom = bounds
        rows = sheet.iter_rows(min_col=left, max_col=right, min_row=top, max_row=bottom)
        return [
            cache[sheet.title][cell.coordinate] if cell.data_type == "f" else cell.value
            for row in rows for cell in row
        ]

    def evaluate(formula, sheet):
        tokens = Tokenizer(formula).items
        if len(tokens) == 1 and tokens[0].subtype == "RANGE":
            return values(tokens[0].value, sheet)[0]
        sign = -1 if tokens[0].value == "-" else 1
        if sign < 0:
            tokens = tokens[1:]
        operands = [token.value for token in tokens if token.type == "OPERAND"]
        amounts = values(operands[0], sheet)
        if tokens[0].value == "SUM(":
            return sum(amounts, ZERO)
        if tokens[0].value != "SUMIFS(":
            raise WorkbookError(f"Unrecognized template formula {formula}.")
        columns = [values(ref, sheet) for ref in operands[1::2]]
        criteria = tuple(quoted[1:-1] for quoted in operands[2::2])
        matched = (Decimal(str(amount)) for amount, *fields in zip(amounts, *columns, strict=True)
                   if tuple(fields) == criteria)
        return sign * sum(matched, ZERO)

    for name, results in cache.items():
        sheet = wb[name]
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    results[cell.coordinate] = evaluate(cell.value, sheet)
    return cache


def _cache_formulas(serialized):
    """Store Excel formula results in the standard <v> element next to <f>."""
    wb = load_workbook(BytesIO(serialized))
    cache = _calculate(wb)
    wb.close()
    parts = {"xl/worksheets/sheet1.xml": cache["Report"],
             "xl/worksheets/sheet2.xml": cache["Rollup"]}
    output = BytesIO()
    with ZipFile(BytesIO(serialized)) as source, ZipFile(output, "w") as target:
        for part in source.infolist():
            content = source.read(part)
            if part.filename in parts:
                sheet = ET.fromstring(content)
                for cell in sheet.iter(SHEET_NS + "c"):
                    if cell.find(SHEET_NS + "f") is not None:
                        cell.find(SHEET_NS + "v").text = str(parts[part.filename][cell.get("r")])
                content = ET.tostring(sheet, encoding="utf-8", xml_declaration=True)
            target.writestr(part, content)
    return output.getvalue()


def build_workbook(template_path, report_month, nav_month, redemption_month,
                   ledger_rows, transactions, nav_total):
    transactions = list(transactions)
    redemptions = -sum((amount for day, _, kind, amount, _ in transactions
                        if kind == "RED" and day.replace(day=1) == redemption_month), ZERO)
    subscriptions = sum((amount for day, _, kind, amount, _ in transactions
                         if kind == "SUB" and day.replace(day=1) == report_month), ZERO)

    wb = load_workbook(template_path)
    report, rollup, gl, agent = wb.worksheets
    _replace_detail(agent, TA_HEADERS, transactions)
    gl.title = f"GL to {nav_month:%b %Y}"
    _replace_detail(gl, GL_HEADERS, ledger_rows)
    _fill_rollup(rollup, gl)
    _fill_report(report, agent, report_month, nav_month, redemption_month)
    wb.active = report
    wb.calculation.fullCalcOnLoad = True
    serialized = BytesIO()
    wb.save(serialized)
    wb.close()
    result = _cache_formulas(serialized.getvalue())

    saved = load_workbook(BytesIO(result), data_only=True, read_only=True)
    try:
        totals = next(saved["Report"].iter_rows(min_row=8, max_row=8, min_col=2,
                                                max_col=4, values_only=True))
        for label, cached, expected in zip(("NAV", "Redemptions", "Subscriptions"), totals,
                                           (nav_total, redemptions, subscriptions), strict=True):
            if cached is None or Decimal(str(cached)) != expected:
                raise WorkbookError(f"{label} did not reconcile. Report GBP {cached}, "
                                    f"source GBP {expected:,.2f}.")
    finally:
        saved.close()
    return result
