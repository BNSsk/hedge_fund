"""Acceptance tests through the download route. Requires the supplied seeded portal."""

import os
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

import app as reporting


DATA = reporting.ROOT / "data"
DECEMBER = (
    ("50437412.36", "915160.63", "1043665.15"),
    ("27003214.21", "773665.50", "262055.97"),
    ("14893424.82", "459220.60", "1077961.54"),
    ("12688977.82", "459748.59", "860587.47"),
    ("105023029.21", "2607795.32", "3244270.13"),
)


def report_values(book):
    rows = book["Report"].iter_rows(min_row=4, max_row=8, min_col=2, max_col=4, values_only=True)
    return [tuple(Decimal(str(value)) for value in row) for row in rows]


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        config = patch.dict(reporting.app.config, OUTPUT_DIR=Path(self.directory.name), TESTING=True)
        config.start()
        self.addCleanup(config.stop)
        self.client = reporting.app.test_client()

    def post_report(self, selection, content=None):
        if content is None:
            content = (DATA / f"transfer_agent_{selection}.xlsx").read_bytes()
        response = self.client.post("/generate", query_string={"month": selection},
                                    data={"upload": (BytesIO(content), "approved.xlsx")})
        self.addCleanup(response.close)
        return response

    def book(self, content, data_only=True):
        book = load_workbook(BytesIO(content), data_only=data_only)
        self.addCleanup(book.close)
        return book

    def test_november_reference_parity(self):
        response = self.post_report("2026-11")
        self.assertEqual(response.status_code, 200, response.status)
        generated = self.book(response.data)
        reference = self.book(reporting.TEMPLATE.read_bytes())
        self.assertEqual(generated.sheetnames, reference.sheetnames)
        for tab in reference.sheetnames:
            with self.subTest(tab=tab):
                self.assertEqual(list(generated[tab].values), list(reference[tab].values))
        self.assertEqual(report_values(generated)[-1],
                         tuple(map(Decimal, ("104884999.11", "1836978.74", "1399378.72"))))

    def test_december_results_and_expanded_gl(self):
        response = self.post_report("2026-12")
        self.assertEqual(response.status_code, 200)
        self.assertIn("hedging_report_2026-12.xlsx", response.headers["Content-Disposition"])
        book = self.book(response.data)
        self.assertEqual(book.sheetnames, ["Report", "Rollup", "GL to Oct 2026", "Transfer agent"])
        self.assertEqual(book.active.title, "Report")
        self.assertEqual(book["Report"]["A1"].value, "Mithya Retail Fund - hedging report - December 2026")
        self.assertEqual([c.value for c in book["Report"][3]], [
            "Share class", "NAV (Oct 2026)", "Redemptions (Nov 2026)", "Subscriptions (Dec 2026)",
        ])
        self.assertEqual(report_values(book), [tuple(map(Decimal, row)) for row in DECEMBER])
        gl = book.worksheets[2]
        self.assertEqual(gl.max_row, 1839)
        self.assertEqual(gl["B4"].value, "0101")
        self.assertEqual(gl["G4"].data_type, "n")
        self.assertEqual({c.value for c in gl["F"][3:]},
                         {"ASSET", "LIABILITY", "CAPITAL", "INCOME", "EXPENSE"})
        formulas = self.book(response.data, data_only=False)
        for row in formulas["Rollup"].values:
            if row[1] and "SUMIFS" in row[1]:
                self.assertIn("'GL to Oct 2026'!$G$4:$G$1839", row[1])
        agent = book["Transfer agent"]
        self.assertEqual(agent.max_row, 17)
        self.assertEqual(sum(cell.value == "TRF" for cell in agent["C"]), 4)

    def test_correction_replaces_input_and_extends_formulas(self):
        original = self.post_report("2026-12")
        self.assertEqual(original.status_code, 200)
        corrected = self.book((DATA / "transfer_agent_2026-12.xlsx").read_bytes())
        sheet = corrected.active
        # Keep the vendor control aligned with a further Class B subscription.
        sheet["D18"] = Decimal("4643651.99")
        sheet.insert_rows(18)
        for cell, value in zip(sheet[18], ("2026-12-30", "MRF-B-GBP", "SUB", 3.14)):
            cell.value = value
        upload = BytesIO()
        corrected.save(upload)
        new = self.post_report("2026-12", upload.getvalue())
        self.assertEqual(new.status_code, 200)
        book = self.book(new.data)
        self.assertEqual(book["Transfer agent"].max_row, 18)
        self.assertEqual(book["Report"]["D5"].value, 262059.11)
        self.assertEqual(book["Report"]["D8"].value, 3244273.27)
        self.assertIn("$D$4:$D$18", self.book(new.data, False)["Report"]["D5"].value)
        target = Path(self.directory.name) / "hedging_report_2026-12.xlsx"
        self.assertEqual(target.read_bytes(), new.data)

        sheet["D19"] = 1
        invalid = BytesIO()
        corrected.save(invalid)
        failure = self.post_report("2026-12", invalid.getvalue())
        self.assertEqual(failure.status_code, 422)
        self.assertIn("SUB footer", failure.get_data(as_text=True))
        self.assertEqual(target.read_bytes(), new.data)
        rerun = self.post_report("2026-12")
        self.assertEqual(rerun.status_code, 200)
        restored = self.book(rerun.data)
        self.assertEqual(restored["Transfer agent"].max_row, 17)
        self.assertEqual(report_values(restored), report_values(self.book(original.data)))

    def test_exact_ledger_gate_before_upload(self):
        self.assertEqual(reporting.periods("2027-01"),
                         (date(2027, 1, 1), date(2026, 12, 1), date(2026, 11, 1)))
        with patch.object(reporting, "uploaded_workbook", side_effect=AssertionError("upload read")):
            response = self.post_report("2027-01", b"invalid")
        self.assertEqual(response.status_code, 422)
        self.assertIn("General ledger transactions are not given for November 2026.",
                      response.get_data(as_text=True))
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])

    def test_connection_failure_is_distinct(self):
        with patch.dict(os.environ, PORT="1"):
            response = self.post_report("2027-01", b"invalid")
        self.assertEqual(response.status_code, 503)
        self.assertIn("MySQL connection", response.get_data(as_text=True))
        self.assertNotIn("General ledger transactions", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
