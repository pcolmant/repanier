from django.test import SimpleTestCase
from openpyxl import Workbook

from repanier.xlsx.import_tools import get_header, validate_header


class XlsxImportToolsTest(SimpleTestCase):
    def test_get_header_strips_values_and_stops_on_empty(self):
        wb = Workbook()
        ws = wb.active
        ws.cell(row=1, column=1, value=" name ")
        ws.cell(row=1, column=2, value="price")
        ws.cell(row=1, column=3, value=None)
        ws.cell(row=1, column=4, value="ignored")
        self.assertEqual(get_header(ws), ["name", "price"])

    def test_validate_header_reports_missing_and_duplicates(self):
        errors, warnings = validate_header(
            ["name", "name", "price"],
            required_columns=["name", "reference"],
            optional_columns=["price"],
        )
        self.assertTrue(any("Duplicate" in e for e in errors))
        self.assertTrue(any("reference" in e for e in errors))

    def test_validate_header_reports_unknown_columns_as_warning(self):
        errors, warnings = validate_header(
            ["name", "extra"],
            required_columns=["name"],
            optional_columns=[],
        )
        self.assertEqual(errors, [])
        self.assertTrue(any("Unknown" in w for w in warnings))
