from django.http import Http404, JsonResponse
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from repanier.models.offeritem import OfferItemReadOnly
from repanier.tools import sint


@require_POST
def like_ajax(request):
    user_id = request.user.id
    offer_item_id = sint(request.POST.get("offer_item", 0))
    offer_item = OfferItemReadOnly.objects.filter(id=offer_item_id).first()
    if offer_item is not None and offer_item.product_id is not None:
        product = offer_item.product
        json_dict = {}
        if product.likes.filter(id=user_id).exists():
            # user has already liked this company
            # remove like/user
            product.likes.remove(user_id)
        else:
            # add a new like for a company
            product.likes.add(user_id)
        like_html = render_to_string(
            "repanier/like_heart.html",
            {
                "offer_item_id": offer_item.id,
                "is_liked": product.likes.filter(id=user_id).exists(),
            },
        )
        json_dict[".btn_like{}".format(offer_item.id)] = like_html
        return JsonResponse(json_dict)
    raise Http404
