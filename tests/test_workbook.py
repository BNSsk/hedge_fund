"""Exercise the download gate independently of the MySQL fixture."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import unittest

from openpyxl import load_workbook

from transfer_agent import TransferRow
from workbook import WorkbookError, build_workbook


TEMPLATE = Path(__file__).resolve().parents[1] / "data" / "hedging_report_2026-11.xlsx"


class ReconciliationTests(unittest.TestCase):
    def build(self, nav_total, transactions=()):
        # A non-template cash sub-account checks that cash sums across sub-accounts.
        rows = [(date(2026, 10, 31), "0103", "1010", "80", "Cash", "ASSET", Decimal("4.01"))]
        return build_workbook(TEMPLATE, date(2026, 12, 1), date(2026, 10, 1), date(2026, 11, 1),
                              rows, transactions, Decimal(nav_total))

    def test_nav_control_mismatch_blocks_report(self):
        with self.assertRaisesRegex(WorkbookError, "NAV did not reconcile"):
            self.build("4.02")

    def test_upload_date_control_catches_a_wrong_workbook_month(self):
        row = TransferRow(date(2026, 12, 31), "MRF-A-GBP", "SUB", Decimal("8.93"), "2026-11")
        with self.assertRaisesRegex(WorkbookError, "Subscriptions did not reconcile"):
            self.build("4.01", [row])

    def test_zero_activity_clears_previous_detail(self):
        saved = load_workbook(BytesIO(self.build("4.01")), data_only=True)
        try:
            self.assertEqual(saved["Transfer agent"].max_row, 3)
            self.assertEqual(saved["GL to Oct 2026"].max_row, 4)
            self.assertEqual(saved["Report"]["B5"].value, 4.01)  # 0103 is Class B.
            self.assertEqual([cell.value for cell in saved["Report"][8]], ["Totals", 4.01, 0, 0])
        finally:
            saved.close()
