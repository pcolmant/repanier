import datetime

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from repanier.const import EMPTY_STRING, SaleStatus
from repanier.models import Customer
from repanier.models.permanenceboard import PermanenceBoard
from repanier.tools import sint


REGISTRATION_WINDOW = datetime.timedelta(days=1)


def _render_task_select(customer, permanence_board):
    """Single source of truth of the task display, shared by the ajax view
    and the repanier_select_task template tag. It mirrors the server side
    rules of task_form_ajax:
    - the member holds the task: the select is editable (my name + "---")
      while the permanence is PLANNED, or while it is still not CLOSED and
      the registration is less than 24 h old;
    - the task is free and the role accepts registrations: the select is
      editable (my name option) while the permanence status <= SEND,
      exactly like the enrollment update;
    - anything else renders read-only.
    """
    editable = False
    own = False
    render_task = False
    can_unregister = False
    my_name = EMPTY_STRING
    other_name = EMPTY_STRING
    exports_url = EMPTY_STRING
    permanence = permanence_board.permanence
    if permanence_board.customer is not None:
        own = True
        render_task = True
        if permanence_board.customer_id == customer.id:
            if permanence.status < SaleStatus.OPENED or (
                permanence.status < SaleStatus.CLOSED
                and permanence_board.is_registered_on
                and permanence_board.is_registered_on
                >= timezone.now() - REGISTRATION_WINDOW
            ):
                editable = True
                can_unregister = True
                my_name = customer.long_basket_name
            else:
                # Read-only display: the 24 h window is over.
                other_name = permanence_board.customer.long_basket_name
        else:
            other_name = permanence_board.customer.long_basket_name
    elif permanence_board.permanence_role.customers_may_register:
        render_task = True
        if permanence.status <= SaleStatus.SEND:
            editable = True
            my_name = customer.long_basket_name
    if not render_task:
        return EMPTY_STRING
    if own and permanence_board.customer_id == customer.id:
        # Same link as the xlsx button of the task mails, shown only to
        # the member who holds the task on this permanence.
        exports_url = reverse(
            "repanier:permanence_exports",
            args=(permanence_board.permanence_id,),
        )
    return render_to_string(
        "repanier/select_task.html",
        {
            "task_id": permanence_board.id,
            "editable": editable,
            "own": own,
            "can_unregister": can_unregister,
            "my_name": my_name,
            "other_name": other_name,
            "exports_url": exports_url,
        },
    )


@login_required()
@never_cache
@require_GET
def task_form_ajax(request):
    user = request.user
    customer = (
        Customer.can_place_an_order.filter(user_id=user.id)
        .only("id", "vat_id", "language")
        .first()
    )
    if customer is None:
        raise Http404
    result = "ko"
    p_permanence_board_id = sint(request.GET.get("task", -1))
    p_value_id = sint(request.GET.get("value", -1))
    if p_permanence_board_id >= 0 and p_value_id >= 0:
        if p_value_id == 0:
            # The customer may leave if (1) PLANNED or (2) less then 24h after registration and < CLOSED
            row_counter = PermanenceBoard.objects.filter(
                id=p_permanence_board_id,
                customer_id=customer.id,
                permanence__status__lt=SaleStatus.OPENED,
                permanence_role__customers_may_register=True,
            ).update(customer=None)
            if row_counter == 0:
                row_counter = PermanenceBoard.objects.filter(
                    id=p_permanence_board_id,
                    customer_id=customer.id,
                    permanence__status__lt=SaleStatus.CLOSED,
                    permanence_role__customers_may_register=True,
                    is_registered_on__gte=timezone.now() - datetime.timedelta(days=1),
                ).update(customer=None)
        elif customer.may_order:
            # The customer may enroll until <= SEND
            row_counter = PermanenceBoard.objects.filter(
                id=p_permanence_board_id,
                customer__isnull=True,
                permanence__status__lte=SaleStatus.SEND,
                permanence_role__customers_may_register=True,
            ).update(customer_id=customer.id, is_registered_on=timezone.now())
        else:
            row_counter = 0
        if row_counter > 0:
            result = "ok"

    if p_permanence_board_id > 0:
        permanence_board = (
            PermanenceBoard.objects.filter(id=p_permanence_board_id)
            .select_related("customer", "permanence_role", "permanence")
            .first()
        )
        if permanence_board is not None:
            html = _render_task_select(customer, permanence_board)
            return JsonResponse(
                {
                    "status": result,
                    f"#task-select-{permanence_board.id}": html,
                }
            )
    return JsonResponse({"status": result})
