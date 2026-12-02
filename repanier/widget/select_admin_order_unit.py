from django import forms
from django.utils.translation import gettext as _

from repanier.tools import get_repanier_template_name


ORDER_UNIT_MANAGED_FIELDS = [
    "producer_unit_price",
    "unit_deposit",
    "order_average_weight",
    "customer_minimum_order_quantity",
    "customer_increment_order_quantity",
    "customer_unit_price",
    "wrapped",
    "stock",
]


def get_order_unit_profiles():
    return {
        "100": {
            "show": ["unit_deposit", "customer_minimum_order_quantity", "customer_unit_price"],
            "hide": ["order_average_weight", "customer_increment_order_quantity", "wrapped"],
            "labels": {
                "producer_unit_price": _("Producer price for one piece"),
                "customer_unit_price": _("Customer price for one piece"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed as number of pieces"),
            },
            "help_texts": {
                "unit_deposit": _("In addition"),
            },
        },
        "105": {
            "show": ["unit_deposit", "order_average_weight", "customer_minimum_order_quantity", "customer_unit_price"],
            "hide": ["customer_increment_order_quantity", "wrapped"],
            "labels": {
                "order_average_weight": _("Piece weight in kg (0.125 = 125 g, 0.5 = 500 g)"),
                "producer_unit_price": _("Producer price for one piece"),
                "customer_unit_price": _("Customer price for one piece"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed as number of pieces"),
            },
            "help_texts": {
                "unit_deposit": _("In addition"),
            },
        },
        "110": {
            "show": ["unit_deposit", "order_average_weight", "customer_minimum_order_quantity", "customer_unit_price"],
            "hide": ["customer_increment_order_quantity", "wrapped"],
            "labels": {
                "order_average_weight": _("Piece content in l (0.25 = 25 cl, 0.75 = 75 cl)"),
                "producer_unit_price": _("Producer price for one piece"),
                "customer_unit_price": _("Customer price for one piece"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed as number of pieces"),
            },
            "help_texts": {
                "unit_deposit": _("In addition"),
            },
        },
        "115": {
            "show": ["unit_deposit", "order_average_weight", "customer_minimum_order_quantity", "customer_unit_price"],
            "hide": ["customer_increment_order_quantity", "wrapped"],
            "labels": {
                "order_average_weight": _("Number of pieces in a pack"),
                "producer_unit_price": _("Producer price for one pack"),
                "customer_unit_price": _("Customer price for one pack"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed in number of pack(s)"),
            },
            "help_texts": {
                "unit_deposit": _("In addition"),
            },
        },
        "120": {
            "show": ["customer_minimum_order_quantity", "customer_increment_order_quantity", "customer_unit_price", "wrapped"],
            "hide": ["unit_deposit", "order_average_weight"],
            "labels": {
                "producer_unit_price": _("Producer price for one kg"),
                "customer_unit_price": _("Customer price for one kg"),
                "customer_minimum_order_quantity": _("Minimum order quantity in kg (0.05 = 50 grams)"),
            },
        },
        "140": {
            "show": ["order_average_weight", "customer_minimum_order_quantity", "customer_increment_order_quantity", "customer_unit_price", "wrapped"],
            "hide": ["unit_deposit"],
            "labels": {
                "order_average_weight": _("Average weight in kg of a piece (0.125 = 125 g, 0.5 = 500 g)"),
                "producer_unit_price": _("Producer price for one kg"),
                "customer_unit_price": _("Customer price for one kg"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed as number of pieces"),
            },
        },
        "150": {
            "show": ["customer_minimum_order_quantity", "customer_increment_order_quantity", "customer_unit_price", "wrapped"],
            "hide": ["unit_deposit", "order_average_weight"],
            "labels": {
                "producer_unit_price": _("Producer price for one l"),
                "customer_unit_price": _("Customer price for one l"),
                "customer_minimum_order_quantity": _("Minimum order quantity expressed in ℓ (0.75 = 75 cℓ)"),
            },
        },
        "300": {
            "show": [],
            "hide": ["unit_deposit", "order_average_weight", "customer_minimum_order_quantity", "customer_increment_order_quantity", "customer_unit_price", "wrapped", "stock"],
            "labels": {
                "producer_unit_price": _("Producer price for one deposit"),
            },
        },
        "400": {
            "show": [],
            "hide": ["unit_deposit", "order_average_weight", "customer_minimum_order_quantity", "customer_increment_order_quantity", "customer_unit_price", "wrapped"],
            "labels": {
                "producer_unit_price": _("Producer price for one subscription"),
            },
        },
    }


class SelectAdminOrderUnitWidget(forms.Select):
    template_name = get_repanier_template_name("widgets/select_admin_order_unit.html")

    class Media:
        js = ("admin/js/jquery.init.js", "repanier/js/admin/product_order_unit.js")

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget_id = context["widget"]["attrs"].get("id", name)
        context["widget"]["attrs"]["data-repanier-order-unit"] = "1"
        context["widget"]["attrs"]["data-order-unit-config"] = f"{widget_id}_ou_config"
        context["order_unit_config_id"] = f"{widget_id}_ou_config"
        context["order_unit_config"] = {
            "managed": ORDER_UNIT_MANAGED_FIELDS,
            "profiles": get_order_unit_profiles(),
            "quantity_decimals": {
                "100": {"customer_minimum_order_quantity": 0, "stock": 0},
                "105": {"customer_minimum_order_quantity": 0, "stock": 0},
                "110": {"customer_minimum_order_quantity": 0, "stock": 0},
                "115": {"order_average_weight": 0, "customer_minimum_order_quantity": 0, "stock": 0},
                "140": {"customer_minimum_order_quantity": 0, "customer_increment_order_quantity": 0, "stock": 0},
                "120": {"customer_minimum_order_quantity": 3, "customer_increment_order_quantity": 3, "stock": 3},
                "150": {"customer_minimum_order_quantity": 3, "customer_increment_order_quantity": 3, "stock": 3},
            },
        }
        return context
