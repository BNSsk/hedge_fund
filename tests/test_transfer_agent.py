import unittest
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from transfer_agent import TransferAgentError, read_transfer_agent


DATA = Path(__file__).resolve().parents[1] / "data"
CLASSES = {f"MRF-{letter}-GBP" for letter in "ABCD"}
DECEMBER = date(2026, 12, 1)
HEADER = ("Date", "Share class", "Transaction type", "Amount (GBP)")


def upload(rows, sheet_name="Transactions"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    stream.seek(0)
    return stream


class TransferAgentTests(unittest.TestCase):
    def test_supplied_files_and_period_totals(self):
        for month, count, redemptions, subscriptions in (
            (11, 13, "-1836978.74", "1399378.72"),
            (12, 14, "-2607795.32", "3244270.13"),
        ):
            with self.subTest(month=month):
                path = DATA / f"transfer_agent_2026-{month:02d}.xlsx"
                rows = read_transfer_agent(path, date(2026, month, 1), CLASSES)
                self.assertEqual(len(rows), count)
                self.assertTrue(any(row.transaction_type == "TRF" for row in rows))
                for kind, period, expected in (
                    ("RED", month - 1, redemptions),
                    ("SUB", month, subscriptions),
                ):
                    amount = sum(
                        row.amount for row in rows
                        if row.transaction_type == kind and row.month == f"2026-{period:02d}"
                    )
                    self.assertEqual(amount, Decimal(expected))

    def test_reordered_headers_excel_dates_and_cross_year_coverage(self):
        stream = upload([
            ("Transfer agent transaction report - Mithya Retail Fund (1 December to 31 January 2027)",),
            (),
            ("Ignored", HEADER[3], HEADER[1], HEADER[0], HEADER[2]),
            (None, -15.25, "MRF-D-GBP", datetime(2026, 12, 31), "RED"),
            (None, -3.71, "MRF-A-GBP", "2027-01-04", "SUB"),
            (None, 18, "MSF-X", "2027-02-05", "SUB"),
            (None, 20, "MRF-A-GBP", "2026-11-25", "OTHER"),
            (None, -15.25, None, None, "Total redemptions (GBP)"),
            (None, -3.71, None, None, "Total subscriptions (GBP)"),
            (None, None, None, None, "Transfers between classes are not included in the totals."),
        ])
        rows = read_transfer_agent(stream, date(2027, 1, 1), CLASSES)
        self.assertEqual([(row.month, row.amount) for row in rows], [
            ("2026-12", Decimal("-15.25")), ("2027-01", Decimal("-3.71")),
        ])
        self.assertEqual(rows[0].date, date(2026, 12, 31))

    def test_decimal_footer_and_appended_correction(self):
        rows = [
            HEADER,
            ("2026-11-04", "MRF-A-GBP", "SUB", 0.10),
            ("2026-12-01", "MRF-B-GBP", "SUB", 0.20),
            (None, None, "Total subscriptions (GBP)", 0.30),
        ]
        first = read_transfer_agent(upload(rows), DECEMBER, CLASSES)
        self.assertEqual(len(first), 2)
        rows.append(("2026-12-28", "MRF-C-GBP", "SUB", -0.30))
        with self.assertRaisesRegex(TransferAgentError, "row 4: SUB footer"):
            read_transfer_agent(upload(rows), DECEMBER, CLASSES)
        rows[3] = (None, None, "Total subscriptions (GBP)", 0)
        corrected = read_transfer_agent(upload(rows), DECEMBER, CLASSES)
        self.assertEqual(len(corrected), 3)
        self.assertEqual(sum(row.amount for row in corrected), Decimal("0.00"))

    def test_invalid_detail_and_unknown_codes_identify_the_row(self):
        for row, problem in (
            (("bad date", "MRF-A-GBP", "SUB", 12), "Excel date"),
            ((None, "MRF-A-GBP", "TRF", 12), "Excel date"),
            (("2026-12-01", None, "TRF", 12), "missing its share class"),
            (("2026-12-01", "MRF-A-GBP", None, 12), "missing its transaction type"),
            (("2026-12-01", "MRF-A-GBP", "SUB", "NaN"), "numeric GBP"),
            (("2026-12-01", "MRF-X-GBP", "RED", -1), "unknown share class"),
            (("2026-11-01", "MRF-D-GBP", "FEE", 1), "unknown transaction type"),
        ):
            with self.subTest(row=row), self.assertRaisesRegex(TransferAgentError, f"row 2 .*{problem}"):
                read_transfer_agent(upload([HEADER, row]), DECEMBER, CLASSES)

    def test_layout_and_duplicate_footer_errors(self):
        footer = (None, None, "Total redemptions (GBP)", 0)
        for stream, message in (
            (BytesIO(b"invalid"), "valid .xlsx"),
            (upload([HEADER], "Summary"), "Expected a Transactions sheet"),
            (upload([("Date", "Amount only")]), "Expected Date, Share class"),
            (upload([(*HEADER, "Date")]), "duplicate required header"),
            (upload([HEADER, footer, footer]), "duplicate RED footer"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(TransferAgentError, message):
                read_transfer_agent(stream, DECEMBER, CLASSES)


if __name__ == "__main__":
    unittest.main()
