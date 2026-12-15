import datetime
import json
import threading

from django.contrib.auth.decorators import login_required
from django.forms import widgets, forms, fields
from django.shortcuts import render
from django.utils import timezone
from django.utils.html import escape, mark_safe, strip_tags
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from repanier.const import EmailNature
from repanier.email.email import RepanierEmail
from repanier.models.customer import Customer
from repanier.models.permanenceboard import PermanenceBoard
from repanier.models.staff import Staff
from repanier.tools import get_repanier_template_name


class CoordinatorsContactForm(forms.Form):
    staff = fields.MultipleChoiceField(
        label=_("Send an email to"),
        choices=(),
        widget=widgets.CheckboxSelectMultiple(attrs={"class": "btn-check", "autocomplete": "off"}),
        help_text=_("Select one or more people to contact."),
    )
    your_email = fields.EmailField(
        label=_("My email address"),
        widget=widgets.EmailInput(attrs={"class": "form-control"}),
    )
    subject = fields.CharField(
        label=_("Subject"),
        max_length=100,
        widget=widgets.TextInput(attrs={"class": "form-control", "placeholder": _("Your subject")}),
    )
    message = fields.CharField(
        label=_("Message"),
        widget=widgets.Textarea(
            attrs={"class": "form-control", "rows": 6, "placeholder": _("Write your message here...")}
        ),
    )

    def __init__(self, *args, **kwargs):
        staff_roles = kwargs.pop("staff_roles", None) or {}
        extra_customer_choices = kwargs.pop("extra_customer_choices", None) or []
        super().__init__(*args, **kwargs)
        choices = []
        for staff in Staff.objects.filter(
            is_active=True,
            can_be_contacted=True,
        ):
            phone = (
                staff.customer_responsible.get_phone1(prefix=" (", postfix=")")
                if staff.customer_responsible is not None
                else ""
            )
            label = staff.get_str_member
            if phone:
                base = mark_safe(
                    "{}<strong>{}</strong>".format(
                        escape(label[: -len(phone)]), escape(phone)
                    )
                )
            else:
                base = escape(label)
            choices.append((str(staff.id), base))
        choices.extend([(str(cid), label) for cid, label in extra_customer_choices])
        self.fields["staff"].choices = choices


def get_near_permanences_data():
    today = timezone.now().date()
    date_min = today - datetime.timedelta(days=8)
    date_max = today + datetime.timedelta(days=8)
    boards = (
        PermanenceBoard.objects.filter(permanence_date__range=(date_min, date_max))
        .select_related("permanence", "permanence_role", "customer", "customer__user")
        .order_by("permanence_date", "permanence_id", "permanence_role__id")
    )
    staff_by_customer = {
        s.customer_responsible_id: s
        for s in Staff.objects.filter(is_active=True, can_be_contacted=True).select_related(
            "customer_responsible"
        )
    }

    permanences = {}
    staff_roles = {}
    extra_customer_choices = []
    seen_extra_customers = set()
    for board in boards:
        perm = board.permanence
        perm_id = str(perm.id)
        if perm_id not in permanences:
            permanences[perm_id] = {
                "id": perm_id,
                "label": perm.get_permanence_display(),
                "staff_ids": [],
                "extra_ids": [],
            }
        staff = staff_by_customer.get(board.customer_id)
        if staff is not None:
            recipient_id = str(staff.id)
            permanences[perm_id]["staff_ids"].append(recipient_id) if recipient_id not in permanences[perm_id]["staff_ids"] else None
        else:
            customer = board.customer
            if customer is None or not customer.user_id:
                continue
            recipient_id = "c_{}".format(customer.id)
            if recipient_id not in permanences[perm_id]["extra_ids"]:
                permanences[perm_id]["extra_ids"].append(recipient_id)
            if recipient_id not in seen_extra_customers:
                seen_extra_customers.add(recipient_id)
                phone = customer.get_phone1(prefix=" (", postfix=")")
                label = "{}{}".format(customer, phone)
                if phone:
                    label = mark_safe(
                        "{}<strong>{}</strong>".format(
                            escape(label[: -len(phone)]), escape(phone)
                        )
                    )
                else:
                    label = escape(label)
                extra_customer_choices.append((recipient_id, label))

        role_label = str(board.permanence_role)
        staff_roles.setdefault(recipient_id, [])
        role_display = "{} ({})".format(role_label, perm.get_permanence_display())
        if role_display not in staff_roles[recipient_id]:
            staff_roles[recipient_id].append(role_display)

    near_permanences = list(permanences.values())
    suggested_staff_ids = sorted({sid for p in near_permanences for sid in p["staff_ids"]})
    return near_permanences, suggested_staff_ids, staff_roles, extra_customer_choices


@login_required()
@csrf_protect
@never_cache
def send_mail_to_coordinators_view(request):
    template_name = get_repanier_template_name("send_mail_to_coordinators.html")
    near_permanences, suggested_staff_ids, staff_roles, extra_customer_choices = get_near_permanences_data()
    if request.method == "POST":
        form = CoordinatorsContactForm(request.POST, staff_roles=staff_roles, extra_customer_choices=extra_customer_choices)
        if form.is_valid():
            to_email = [request.user.email]
            selected_members = form.cleaned_data.get("staff")
            staff_ids = [v for v in selected_members if not str(v).startswith("c_")]
            customer_ids = [str(v)[2:] for v in selected_members if str(v).startswith("c_")]
            for staff in Staff.objects.filter(
                is_active=True, can_be_contacted=True, id__in=staff_ids
            ):
                to_email = list(set(to_email + staff.get_to_email))
            for customer in Customer.objects.filter(id__in=customer_ids).select_related("user"):
                if customer.user_id and customer.user.email:
                    to_email = list(set(to_email + [customer.user.email]))

            # Abuse guard: max 5 recipients total per authenticated sender per day.
            from django.core.cache import cache
            from django.utils import timezone as dj_timezone
            today = dj_timezone.localdate().isoformat()
            cache_key = f"coord_mail_recipients:{request.user.id}:{today}"
            sent_today = int(cache.get(cache_key) or 0)
            recipients_count = len(to_email)
            if sent_today + recipients_count > 5:
                remaining = max(0, 5 - sent_today)
                form.add_error(
                    None,
                    _("Daily limit reached: you can send to at most 5 recipients per day (remaining today: %(remaining)s).")
                    % {"remaining": remaining},
                )
            else:
                email = RepanierEmail(
                    strip_tags(form.cleaned_data.get("subject")),
                    email_nature=EmailNature.ADMIN,
                    html_body=strip_tags(form.cleaned_data.get("message")),
                    to=to_email,
                )
                t = threading.Thread(target=email.send_email)
                t.start()
                cache.set(cache_key, sent_today + recipients_count, 60 * 60 * 24)
                email = form.fields["your_email"]
                email.initial = request.user.email
                email.widget.attrs["readonly"] = True
                return render(
                    request,
                    template_name,
                    {
                        "form": form,
                        "send": True,
                        "near_permanences": near_permanences,
                        "near_permanences_json": json.dumps(near_permanences),
                        "suggested_staff_ids": suggested_staff_ids,
                        "staff_roles": staff_roles,
                        "extra_customer_ids": [str(cid) for cid, _ in extra_customer_choices],
                        "extra_customer_ids_json": json.dumps([str(cid) for cid, _ in extra_customer_choices]),
                    },
                )
    else:
        form = CoordinatorsContactForm(staff_roles=staff_roles, extra_customer_choices=extra_customer_choices)

    email = form.fields["your_email"]
    email.initial = request.user.email
    email.widget.attrs["readonly"] = True

    return render(
        request,
        template_name,
        {
            "form": form,
            "send": None,
            "near_permanences": near_permanences,
            "near_permanences_json": json.dumps(near_permanences),
            "suggested_staff_ids": suggested_staff_ids,
            "staff_roles": staff_roles,
            "extra_customer_ids": [str(cid) for cid, _ in extra_customer_choices],
            "extra_customer_ids_json": json.dumps([str(cid) for cid, _ in extra_customer_choices]),
        },
    )
