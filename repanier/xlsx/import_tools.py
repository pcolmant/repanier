from repanier.models.customer import Customer
from repanier.models.producer import Producer


def get_header(worksheet):
    header = []
    if worksheet is not None:
        row_num = 1
        col_num = 1
        c = worksheet.cell(row=row_num, column=col_num)
        while (c.value is not None) and (col_num < 50):
            value = c.value
            if isinstance(value, str):
                value = value.strip()
            header.append(value)
            col_num += 1
            c = worksheet.cell(row=row_num, column=col_num)
    return header


def validate_header(header, required_columns=(), optional_columns=()):
    """Return (errors, warnings) for a parsed header.

    Backward-compatible helper: existing callers can keep using get_header().
    """
    errors = []
    warnings = []
    seen = set()
    duplicates = set()
    for col in header:
        if col in seen:
            duplicates.add(col)
        seen.add(col)
    if duplicates:
        errors.append("Duplicate column(s): {}".format(", ".join(str(c) for c in sorted(duplicates))))
    missing = [col for col in required_columns if col not in header]
    if missing:
        errors.append("Missing required column(s): {}".format(", ".join(str(c) for c in missing)))
    if required_columns or optional_columns:
        allowed = set(required_columns) | set(optional_columns)
        unknown = [col for col in header if col not in allowed]
        if unknown:
            warnings.append("Unknown column(s): {}".format(", ".join(str(c) for c in unknown)))
    return errors, warnings


def get_row(worksheet, header, row_num):
    row = {}
    if worksheet is not None:
        # last_row is a row with all cells empty
        last_row = True
        i = 0
        while last_row and i < 10:
            for col_num, col_header in enumerate(header, start=1):
                c = worksheet.cell(row=row_num, column=col_num)
                # Important c.value==0 : Python (or Python lib) mix 0 and None
                if c.value is not None or c.value == 0:
                    last_row = False
                row[col_header] = None if c.data_type == "f" else c.value
            row_num += 1
            i += 1
        if last_row:
            row = {}
    return row


def get_customer_2_id_dict():
    customer_2_id_dict = {}
    represent_this_buyinggroup = None
    customer_set = Customer.objects.filter(is_active=True)
    for customer in customer_set:
        customer_2_id_dict[customer.short_basket_name] = customer.id
        if customer.represent_this_buyinggroup:
            represent_this_buyinggroup = customer.id
    return represent_this_buyinggroup, customer_2_id_dict


def get_customer_email_2_id_dict():
    customer_2_id_dict = {}
    customer_set = Customer.objects.filter(is_active=True)
    for customer in customer_set:
        customer_2_id_dict[customer.user.email] = customer.id
    return customer_2_id_dict


def get_producer_2_id_dict():
    producer_2_id_dict = {}
    represent_this_buyinggroup = None
    producer_set = Producer.objects.filter(is_active=True)
    for producer in producer_set:
        producer_2_id_dict[producer.short_profile_name] = producer.id
        if producer.represent_this_buyinggroup:
            represent_this_buyinggroup = producer.id
    return represent_this_buyinggroup, producer_2_id_dict
