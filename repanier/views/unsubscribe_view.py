from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from repanier.models.customer import Customer
from repanier.tools import get_repanier_template_name


@csrf_protect
@never_cache
def unsubscribe_view(request, customer_id, token):
    """The self service switch of the general mails.

    The mail footer link is a plain GET: mail scanners and link
    previewers follow it, so the GET only renders a confirmation
    page - no state change. The POST of that page applies the action
    chosen by the customer (the hidden "action" field carries it),
    because a customer who hit the wrong link, or changed his mind,
    must be able to come back alone - the announcement mails are the
    only ones carrying the link. The order confirmations are
    transactional: they keep arriving in both states.
    """

    customer = Customer.objects.filter(id=customer_id).first()

    if customer is None or not customer.check_token(token):
        return HttpResponseRedirect("/")

    template_name = get_repanier_template_name("registration/unsubscribe.html")
    if request.method == "POST":
        action = request.POST.get("action")
        # customer.save(update_fields=['subscribe_to_email'])
        # is not used because it would call "pre_save" which resets
        # valid_email to None: update the field directly.
        if action == "unsubscribe":
            Customer.objects.filter(id=customer.id).update(subscribe_to_email=False)
            return render(request, template_name, context={"unsubscribed": True})
        if action == "resubscribe":
            Customer.objects.filter(id=customer.id).update(subscribe_to_email=True)
            return render(request, template_name, context={"resubscribed": True})
    return render(
        request, template_name, context={"subscribed": customer.subscribe_to_email}
    )
