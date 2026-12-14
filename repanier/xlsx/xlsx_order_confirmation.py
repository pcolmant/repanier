"""Workbook rebuilt from the snapshot stored in the order confirmation
journal: exactly what was sealed at the confirmation time, independent
of the current state of the purchases (modified, cancelled or closed).
"""

from django.utils.translation import gettext_lazy as _

from repanier.xlsx.export_tools import format_worksheet_title, new_portrait_a4_sheet, set_cell_value
from repanier.xlsx.xlsx_styles import FONT_BOLD


def export_confirmation_from_snapshot(snapshot, wb=None, confirmed_at_display=""):
    header = [
        (_("Producer"), 20),
        (_("Product"), 60),
        (_("Quantity"), 10),
        (_("Unit price"), 10),
        (_("Deposit"), 10),
        (_("Unit"), 10),
    ]
    permanence = snapshot.get("permanence", "")
    customer = snapshot.get("customer", "")
    wb, ws = new_portrait_a4_sheet(
        wb,
        format_worksheet_title(_("Order confirmation")),
        permanence,
        header,
    )
    row_num = 1
    if permanence or customer:
        c = ws.cell(row=row_num + 1, column=1)
        c.font = FONT_BOLD
        set_cell_value(c, " - ".join(part for part in (permanence, customer) if part))
        row_num += 1
    if confirmed_at_display:
        c = ws.cell(row=row_num + 1, column=1)
        set_cell_value(c, confirmed_at_display)
        row_num += 1
    for line in snapshot.get("lines", []):
        row_num += 1
        values = [
            line.get("producer", ""),
            line.get("long_name", ""),
            line.get("quantity", ""),
            line.get("unit_price", ""),
            line.get("unit_deposit", ""),
            line.get("order_unit_label", line.get("order_unit", "")),
        ]
        for column, value in enumerate(values, start=1):
            c = ws.cell(row=row_num, column=column)
            set_cell_value(c, value)
    return wb
