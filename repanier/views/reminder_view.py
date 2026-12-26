from datetime import timedelta

from django.core import signing
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.conf import settings
from repanier.const import SaleStatus
from repanier.models.customer import Customer
from repanier.models.permanence import Permanence
from repanier.models.permanence_reminder import PermanenceReminder
from repanier.tools import get_repanier_template_name


# The reminder link travels in a mail: a plain GET is followed by mail
# scanners and link previewers, so the GET only renders a confirmation
# page and the POST registers the reminder. The token still signs the
# request: no login is needed.
@never_cache
@csrf_protect
@transaction.atomic
def reminder_view(request, token):
    template_name = get_repanier_template_name("reminder_confirmed.html")
    try:
        permanence_id, customer_id = PermanenceReminder.parse_token(token)
    except (signing.BadSignature, signing.SignatureExpired, ValueError):
        return render(request, template_name, context={"status": "invalid"})

    permanence = Permanence.objects.select_for_update().filter(id=permanence_id).first()
    customer = Customer.objects.filter(
        id=customer_id,
        represent_this_buyinggroup=False,
        may_order=True,
    ).first()

    if permanence is None or customer is None:
        return render(request, template_name, context={"status": "invalid"})

    if permanence.status != SaleStatus.OPENED:
        return render(
            request,
            template_name,
            context={"status": "closed", "permanence": permanence, "customer": customer},
        )

    closing_dt = permanence.get_automatic_closing_datetime()
    reminder_hours = settings.REPANIER_SETTINGS_REMINDER_HOURS_BEFORE_CLOSING
    if closing_dt is None or reminder_hours <= 0:
        return render(request, template_name, context={"status": "invalid"})

    reminder_dt = closing_dt - timedelta(hours=reminder_hours)
    if permanence.reminder_sent_at is not None or timezone.now() >= reminder_dt:
        return render(
            request,
            template_name,
            context={"status": "reminder_unavailable", "permanence": permanence},
        )

    customer_label = (
        getattr(customer, "long_basket_name", None)
        or getattr(customer, "short_basket_name", None)
        or str(customer)
    )

    context = {
        "permanence": permanence,
        "customer": customer,
        "customer_label": customer_label,
        "closing_dt": closing_dt,
        "reminder_dt": reminder_dt,
        "reminder_hours": reminder_hours,
    }
    if request.method == "POST":
        PermanenceReminder.objects.get_or_create(
            permanence=permanence,
            customer=customer,
        )
        context["status"] = "ok"
    else:
        # Confirmation page: nothing is registered yet.
        context["status"] = "confirm"
    return render(request, template_name, context=context)