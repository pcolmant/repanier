from datetime import date
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from openpyxl import Workbook, load_workbook

from repanier.xlsx.export_tools import set_cell_value
from repanier.xlsx.xlsx_order_confirmation import export_confirmation_from_snapshot


class SetCellValueTest(TestCase):
    """set_cell_value keeps user-entered text inert: nothing starting
    with =, +, - or @ (the characters Excel/LibreOffice/Sheets treat as
    a formula when a cell is re-entered or re-exported) may be stored as
    a formula or an error code, while numbers, dates and regular text
    pass through untouched."""

    def _cell(self):
        wb = Workbook()
        return wb.active.cell(row=1, column=1)

    def test_formula_prefixed_string_stays_text(self):
        c = self._cell()
        set_cell_value(c, "=1+1")
        self.assertEqual(c.data_type, "s")
        self.assertEqual(c.value, "=1+1")

    def test_error_code_string_stays_text(self):
        c = self._cell()
        set_cell_value(c, "#N/A")
        self.assertEqual(c.data_type, "s")
        self.assertEqual(c.value, "#N/A")

    def test_plus_minus_at_prefixed_strings_stay_text(self):
        for dangerous in ("+SUM(A1:A2)", "-2+3", "@SUM(B1:B2)"):
            with self.subTest(dangerous=dangerous):
                c = self._cell()
                set_cell_value(c, dangerous)
                self.assertEqual(c.data_type, "s")
                self.assertEqual(c.value, dangerous)

    def test_control_prefixed_formula_stays_text(self):
        # A leading tab/newline/CR is the classic bypass of a naive
        # "starts with =" check: the text itself still begins with =.
        for dangerous in ("\t=1+1", "\n=1+1", "\r=1+1", " =1+1"):
            with self.subTest(dangerous=dangerous):
                c = self._cell()
                set_cell_value(c, dangerous)
                self.assertEqual(c.data_type, "s")
                self.assertEqual(c.value, dangerous)

    def test_numbers_and_dates_are_untouched(self):
        c = self._cell()
        set_cell_value(c, 42)
        self.assertEqual(c.data_type, "n")
        self.assertEqual(c.value, 42)

        c = self._cell()
        set_cell_value(c, Decimal("3.10"))
        self.assertEqual(c.data_type, "n")
        self.assertEqual(c.value, Decimal("3.10"))

        c = self._cell()
        set_cell_value(c, date(2026, 12, 14))
        self.assertEqual(c.data_type, "d")

        c = self._cell()
        set_cell_value(c, None)
        self.assertEqual(c.data_type, "n")
        self.assertIsNone(c.value)

    def test_regular_text_is_unchanged(self):
        c = self._cell()
        set_cell_value(c, "Pommes de terre")
        self.assertEqual(c.data_type, "s")
        self.assertEqual(c.value, "Pommes de terre")


class OrderConfirmationExportFormulaSafetyTest(TestCase):
    """End-to-end: a confirmation snapshot built from user-entered values
    (permanence name, customer name, product names, unit labels) must
    round-trip through a real workbook with every cell stored as text or
    number, never as a formula."""

    def _workbook_cells(self, wb):
        out = BytesIO()
        wb.save(out)
        out.seek(0)
        ws = load_workbook(out).active
        return [
            (cell.value, cell.data_type)
            for row in ws.iter_rows()
            for cell in row
            if cell.value is not None
        ]

    def test_hostile_snapshot_lines_round_trip_as_text(self):
        snapshot = {
            "permanence": '=HYPERLINK("http://evil.example", "x")',
            "customer": "+SUM(A1:A2)",
            "lines": [
                {
                    "producer": "=1+1",
                    "long_name": "-2+cmd|' /C calc'!A0",
                    "quantity": 2,
                    "unit_price": "3,10",
                    "unit_deposit": 0,
                    "order_unit_label": "@SUM(B1:B2)",
                },
            ],
        }
        wb = export_confirmation_from_snapshot(
            snapshot, wb=None, confirmed_at_display="-cmd|' /C calc'!A0"
        )
        cells = self._workbook_cells(wb)
        self.assertTrue(cells)
        for value, data_type in cells:
            self.assertNotEqual(data_type, "f", value)
            self.assertNotEqual(data_type, "e", value)

        values = [value for value, _ in cells]
        # The hostile strings are preserved verbatim, as plain text.
        self.assertIn('=HYPERLINK("http://evil.example", "x") - +SUM(A1:A2)', values)
        self.assertIn("=1+1", values)
        self.assertIn("-2+cmd|' /C calc'!A0", values)
        self.assertIn("@SUM(B1:B2)", values)
        self.assertIn("-cmd|' /C calc'!A0", values)
        # The legitimate numeric quantity is preserved as a number.
        self.assertIn(2, values)

    def test_regular_snapshot_lines_round_trip_normally(self):
        snapshot = {
            "permanence": "Commande du 14/12/2026",
            "customer": "Colmant Patrick",
            "lines": [
                {
                    "producer": "Ferme du Bois",
                    "long_name": "Pommes de terre - 1 kg",
                    "quantity": 2,
                    "unit_price": "3,10",
                    "unit_deposit": 0,
                    "order_unit_label": "kg",
                },
            ],
        }
        wb = export_confirmation_from_snapshot(
            snapshot, wb=None, confirmed_at_display="Confirmé le 14/12/2026 10:00"
        )
        cells = self._workbook_cells(wb)
        values = [value for value, _ in cells]
        self.assertIn("Commande du 14/12/2026 - Colmant Patrick", values)
        self.assertIn("Ferme du Bois", values)
        self.assertIn("Pommes de terre - 1 kg", values)
        self.assertIn("kg", values)
        self.assertIn(2, values)
