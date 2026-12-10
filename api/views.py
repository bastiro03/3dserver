"""Nintendo 3DS Ninja e-commerce API views."""

from __future__ import annotations

import math
import os
import time
from typing import Any

from django.conf import settings
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from shopdeckdb.models import (
    Client3DS,
    Title,
    Vote,
    item,
    ownedTicket,
    ownedTitle,
    redeemableCard,
    wishlistedTitle,
)

SESSION_TIMEOUT_MESSAGE = (
    "The connection to the server has\n"
    "timed out due to user inactivity.\n\n"
    "Please restart Nintendo eShop\n"
    "and try again."
)


def _session_timeout_response() -> JsonResponse:
    return JsonResponse(
        {"error": {"code": "3010", "message": SESSION_TIMEOUT_MESSAGE}},
        status=400,
    )


def _get_session_client(request: HttpRequest) -> Client3DS | None:
    """Resolve the Client3DS associated with the current Ninja session."""
    device_id = request.session.get("deviceid")
    if not device_id:
        return None
    return Client3DS.objects.filter(consoleid=device_id).first()


def _generate_ticket_id() -> str:
    """Generate a random 16-char hex 3DS eTicket ID with standard 0x0004 prefix."""
    return (b"\x00\x04" + os.urandom(6)).hex()


def _serialize_client_title(title_obj: Title) -> dict[str, Any]:
    """Serialize a Title for wishlist and shared_titles API responses."""
    genres = list(title_obj.genre.all())
    primary_genre = genres[0] if genres else None
    display_genre = " / ".join(g.name for g in genres)
    return {
        "platform": {
            "name": title_obj.platform.name,
            "id": title_obj.platform.id,
            "device": "CTR",
            "category": primary_genre.id if primary_genre is not None else 0,
        },
        "publisher": {
            "name": title_obj.publisher.publisher_name,
            "id": title_obj.publisher.id,
        },
        "display_genre": display_genre,
        "star_rating_info": {
            "score": title_obj.rating_score,
            "votes": title_obj.number_of_votes,
            "star1": title_obj.number_of_star1,
            "star2": title_obj.number_of_star2,
            "star3": title_obj.number_of_star3,
            "star4": title_obj.number_of_star4,
            "star5": title_obj.number_of_star5,
        },
        "release_date_on_eshop": str(title_obj.date),
        "release_date_on_original": str(title_obj.date),
        "retail_sales": False,
        "eshop_sales": True,
        "in_app_purchase": title_obj.in_app_purchase,
        "name": title_obj.name,
        "id": title_obj.id,
        "icon_url": title_obj.icon_url,
        "banner_url": title_obj.banner_url,
    }


@csrf_exempt
def service_hosts(request: HttpRequest) -> JsonResponse:
    """Return configured eShop service hostnames."""
    res = {
        "services": {
            "service": [
                {"name": "CCIF", "origin_fqdn": settings.SOAP_URL},
                {
                    "name": "SAMURAI_CTR",
                    "origin_fqdn": settings.METADATA_API_URL,
                    "cdn_fqdn": settings.METADATA_API_URL,
                },
                {
                    "name": "EOU",
                    "origin_fqdn": settings.SOAP_URL,
                    "cdn_fqdn": settings.SOAP_URL,
                },
            ]
        }
    }
    return JsonResponse(res)


@csrf_exempt
def country(request: HttpRequest, country: str) -> JsonResponse:
    """Return country currency and payment configuration."""
    res = {
        "country_detail": {
            "region_code": "USA",
            "max_cash": {
                "amount": "99999,00 Credit",
                "currency": "CREDIT",
                "raw_value": "99999",
            },
            "loyalty_system_available": False,
            "legal_payment_message_required": False,
            "legal_business_message_required": False,
            "tax_excluded_country": True,
            "tax_free_country": True,
            "prepaid_card_available": True,
            "credit_card_available": False,
            "credit_card_store_available": False,
            "jcb_security_code_available": False,
            "nfc_available": False,
            "coupon_available": False,
            "my_coupon_available": True,
            "price_format": {
                "positive_prefix": "",
                "positive_suffix": " Credit",
                "negative_prefix": "- ",
                "negative_suffix": " Credit",
                "formats": {"format": [{"value": "# ### ### ###,##", "digit": "#"}]},
                "pattern_id": "5",
            },
            "default_timezone": "+00:00",
            "eshop_available": True,
            "name": country,
            "iso_code": country,
            "default_language_code": "en",
            "language_selectable": False,
        }
    }
    return JsonResponse(res)


@csrf_exempt
def open_session(request: HttpRequest) -> JsonResponse:
    """Open a new Ninja API session for a registered 3DS device."""
    device_id = request.POST.get("device_id")
    if not device_id:
        return JsonResponse({"error": True})
    try:
        ds = Client3DS.objects.get(consoleid=device_id)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})
    if ds.is_terminated:
        return JsonResponse(
            {"error": {"code": "8008", "message": "Your account has been terminated. Sorry."}},
            status=400,
        )

    session = SessionStore()
    session["deviceid"] = device_id
    session.create()
    current_time = round(time.time() * 1000)

    user_agent = request.headers.get("User-Agent") or ""
    if (
        user_agent.startswith("MINT")
        and request.get_full_path() == "/ninja/ws/my/session/!open?_type=json"
    ):
        payload: dict[str, Any] = {
            "session_config": {
                "pid": ds.id,
                "account_id": "Somebody",
                "mii": {"name": "Somebody", "icon_url": "https://example.com/"},
                "country": ds.country,
                "saved_lang": ds.language,
                "shop_account_initialized": False,
                "device_link_updated": False,
                "owned_titles_modified": current_time,
                "shared_titles_last_modified": current_time,
                "age": 25,
                "server_time": current_time,
                "devices": {
                    "device": [
                        {
                            "name": "CTR",
                            "initial_device_account_id": str(ds.id),
                            "npns_ready": True,
                            "id": 4,
                        }
                    ]
                },
                "wishlist_last_modified": current_time,
                "parental_controls": {
                    "parental_control": [
                        {"device": "CTR", "type": "game_rating_age", "value": 0},
                        {"device": "CTR", "type": "game_rating_lock", "value": 0},
                        {"device": "CTR", "type": "shopping", "value": 0},
                    ]
                },
                "auto_billing_contracted": False,
                "id": session.session_key,
            }
        }
    else:
        payload = {
            "session_config": {
                "country": ds.country,
                "saved_lang": ds.language,
                "shop_account_initialized": False,
                "device_link_updated": False,
                "owned_titles_modified": current_time,
                "shared_titles_last_modified": current_time,
                "server_time": current_time,
                "devices": {"device": [{"name": "CTR", "id": 4}]},
                "auto_billing_contracted": False,
                "id": session.session_key,
            }
        }

    response = JsonResponse(payload)
    assert session.session_key is not None
    response.set_cookie("JSESSIONID", session.session_key, httponly=True, path="/ninja")
    return response


@csrf_exempt
def close_session(request: HttpRequest) -> HttpResponse:
    """Close and flush the current Ninja API session."""
    request.session.flush()
    return HttpResponse()


@csrf_exempt
def balance(request: HttpRequest) -> JsonResponse:
    """Return the authenticated device's current credit balance."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    res = {
        "balance": {
            "amount": f"{ds.balance},00 Credit",
            "currency": "EUR",
            "raw_value": str(ds.balance),
        }
    }
    return JsonResponse(res)


@csrf_exempt
def dummy_wishlist(request: HttpRequest) -> JsonResponse:
    """Return an empty wishlist notice payload as expected by the 3DS eShop client."""
    return JsonResponse({"wishlist_notice": {"wished_title_id": [], "total": 0}})


@csrf_exempt
def wishlist(request: HttpRequest) -> JsonResponse:
    """Return all titles wishlisted by the authenticated device."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    wishlisted_entries = (
        wishlistedTitle.objects.filter(owner=ds)
        .select_related("title__platform", "title__publisher")
        .prefetch_related("title__genre")
    )
    wishlisted = [_serialize_client_title(entry.title) for entry in wishlisted_entries]
    return JsonResponse({"wishlist": {"wished_title": wishlisted, "total": len(wishlisted)}})


@csrf_exempt
def owned_coupons(request: HttpRequest) -> JsonResponse:
    """Return owned coupons (currently an empty catalog)."""
    res: dict[str, dict[str, Any]] = {"coupons": {}}
    return JsonResponse(res)


@csrf_exempt
def ownedtitles(request: HttpRequest) -> JsonResponse:
    """Return owned title IDs with sequential indices."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    owned_entries = ownedTitle.objects.filter(owner=ds).select_related("title")
    owned = [
        {"title_id": entry.title.tid, "id": entry.title.id, "index": idx}
        for idx, entry in enumerate(owned_entries)
    ]
    return JsonResponse({"owned_titles": {"owned_title": owned}})


@csrf_exempt
def client_language(request: HttpRequest) -> JsonResponse:
    """Return the saved language code for the authenticated device."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    return JsonResponse({"session_config": {"saved_lang": ds.language}})


@csrf_exempt
def empty(request: HttpRequest) -> JsonResponse:
    """Return an empty JSON acknowledgement."""
    return JsonResponse({})


@csrf_exempt
def online_price(request: HttpRequest, country: str) -> JsonResponse:
    """Return pricing and ownership status for a comma-separated list of title IDs."""
    raw_titles = request.GET.get("title[]")
    if not raw_titles:
        return JsonResponse({"error": True})

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    try:
        title_ids = [int(part.strip()) for part in raw_titles.split(",") if part.strip()]
    except ValueError:
        return JsonResponse({"error": True})
    if not title_ids:
        return JsonResponse({"error": True})

    titles_by_id = {t.id: t for t in Title.objects.filter(id__in=title_ids)}
    if any(tid not in titles_by_id for tid in title_ids):
        return JsonResponse({"error": True})

    owned_title_ids = set(
        ownedTitle.objects.filter(owner=ds, title_id__in=title_ids).values_list(
            "title_id",
            flat=True,
        )
    )

    titles = []
    for tid in title_ids:
        title_obj = titles_by_id[tid]
        title_price = "Free" if title_obj.price == 0 else f"{title_obj.price} Credit"
        titles.append(
            {
                "title_id": tid,
                "eshop_sales_status": "onsale",
                "price": {
                    "regular_price": {
                        "amount": title_price,
                        "currency": "CREDIT",
                        "raw_value": str(title_obj.price),
                        "id": 2172116800,
                    }
                },
                "title_owned": tid in owned_title_ids,
            }
        )
    return JsonResponse({"online_prices": {"online_price": titles}})


@csrf_exempt
def ec_info(request: HttpRequest, country: str, tid: int) -> JsonResponse:
    """Return e-commerce download metadata for a title."""
    try:
        title_obj = Title.objects.get(id=tid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})
    return JsonResponse(
        {
            "title_ec_info": {
                "title_id": title_obj.tid,
                "content_size": title_obj.size,
                "title_version": title_obj.version,
                "disable_download": title_obj.is_not_downloadable,
            }
        }
    )


@csrf_exempt
def put_wishlist(request: HttpRequest) -> JsonResponse:
    """Add a title to the authenticated device's wishlist."""
    raw_id = request.POST.get("id")
    if raw_id is None:
        return JsonResponse({"error": True})
    try:
        title_obj = Title.objects.get(id=int(raw_id))
    except (ValueError, TypeError, ObjectDoesNotExist):
        return JsonResponse({"error": True})

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    if wishlistedTitle.objects.filter(title=title_obj, owner=ds).exists():
        return JsonResponse({"error": True})

    wishlistedTitle.objects.create(title=title_obj, owner=ds)
    return JsonResponse({})


@csrf_exempt
def delete_wishlist(request: HttpRequest, tid: int) -> JsonResponse:
    """Remove a title from the authenticated device's wishlist."""
    try:
        title_obj = Title.objects.get(id=tid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    try:
        wishlisted = wishlistedTitle.objects.get(title=title_obj, owner=ds)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})
    wishlisted.delete()
    return JsonResponse({})


@csrf_exempt
def check_redeemable(request: HttpRequest) -> JsonResponse:
    """Validate a prepaid credit or title download card code."""
    card_number = request.POST.get("card_number")
    if not card_number:
        return JsonResponse(
            {
                "error": {
                    "code": "6561",
                    "message": "This code is incorrect.\nPlease check up your code and try again.",
                }
            },
            status=400,
        )
    try:
        card = redeemableCard.objects.get(code=card_number)
    except ObjectDoesNotExist:
        return JsonResponse(
            {
                "error": {
                    "code": "6561",
                    "message": "This code is incorrect.\nPlease check up your code and try again.",
                }
            },
            status=400,
        )
    if card.used:
        return JsonResponse(
            {"error": {"code": "3101", "message": "This code is already used.\nSorry!"}},
            status=400,
        )
    if card.is_money:
        return JsonResponse(
            {
                "redeemable_card": {
                    "number": card_number,
                    "cash": {
                        "amount": f"{card.content} Credit",
                        "currency": "CREDIT",
                        "raw_value": card.content,
                    },
                }
            }
        )

    try:
        title_obj = Title.objects.get(tid=card.content)
    except ObjectDoesNotExist:
        return JsonResponse(
            {
                "error": {
                    "code": "5615",
                    "message": "The corresponding title was not found.\nContact an administrator.",
                }
            },
            status=400,
        )
    if request.POST.get("tin") is not None:
        return JsonResponse(
            {
                "error": {
                    "code": "6969",
                    "message": "This is a title download code.\nPlease use the right tool.",
                }
            },
            status=400,
        )
    return JsonResponse(
        {
            "redeemable_card": {
                "number": card_number,
                "contents": {"content": [{"title": {"name": title_obj.name, "id": title_obj.id}}]},
                "title_ec_info": {
                    "title_id": title_obj.tid,
                    "content_size": title_obj.size,
                    "title_version": title_obj.version,
                },
            }
        }
    )


@csrf_exempt
def pretransac_redeem(request: HttpRequest) -> JsonResponse:
    """Preview balance changes prior to replenishing credit."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    raw_amount = request.GET.get("replenish_amount")
    if raw_amount is None:
        return JsonResponse({"error": True}, status=400)
    try:
        parsed_amount = float(raw_amount)
    except ValueError:
        return JsonResponse({"error": True}, status=400)
    if not math.isfinite(parsed_amount) or parsed_amount < 0:
        return JsonResponse({"error": True}, status=400)

    post_balance = int(parsed_amount) + ds.balance
    return JsonResponse(
        {
            "prereplenish_info": {
                "current_balance": {
                    "amount": f"{ds.balance} Credit",
                    "currency": "CREDIT",
                    "raw_value": str(ds.balance),
                },
                "replenish_amount": {
                    "amount": f"{raw_amount} Credit",
                    "currency": "CREDIT",
                    "raw_value": raw_amount,
                },
                "post_balance": {
                    "amount": f"{post_balance} Credit",
                    "currency": "CREDIT",
                    "raw_value": str(post_balance),
                },
            }
        }
    )


@csrf_exempt
def add_money_prepaid(request: HttpRequest) -> JsonResponse:
    """Redeem a prepaid money card and atomically add funds to the device balance."""
    device_id = request.session.get("deviceid")
    if not device_id:
        return _session_timeout_response()

    card_number = request.POST.get("card_number")
    if not card_number:
        return JsonResponse(
            {
                "error": {
                    "code": "6561",
                    "message": "This code is incorrect.\nPlease check up your code and try again.",
                }
            },
            status=400,
        )

    with transaction.atomic():
        try:
            ds = Client3DS.objects.select_for_update().get(consoleid=device_id)
        except ObjectDoesNotExist:
            return _session_timeout_response()
        try:
            card = redeemableCard.objects.select_for_update().get(code=card_number)
        except ObjectDoesNotExist:
            return JsonResponse(
                {
                    "error": {
                        "code": "6561",
                        "message": (
                            "This code is incorrect.\nPlease check up your code and try again."
                        ),
                    }
                },
                status=400,
            )
        if card.used:
            return JsonResponse(
                {"error": {"code": "4626", "message": "This code is already used.\nSorry!"}},
                status=400,
            )
        if not card.is_money:
            return JsonResponse(
                {
                    "error": {
                        "code": "6969",
                        "message": "This is a title download code.\nPlease use the right tool.",
                    }
                },
                status=400,
            )
        try:
            amount = int(card.content)
        except ValueError:
            return JsonResponse(
                {
                    "error": {
                        "code": "6561",
                        "message": "This code has an invalid value.\nContact an administrator.",
                    }
                },
                status=400,
            )

        card.used = True
        card.save(update_fields=["used"])
        ds.balance += amount
        ds.save(update_fields=["balance"])

    return JsonResponse(
        {
            "transaction_result": {
                "transaction_id": 1,
                "post_balance": {
                    "amount": f"{ds.balance} Credit",
                    "currency": "CREDIT",
                    "raw_value": str(ds.balance),
                },
                "integrated_account": True,
            }
        }
    )


@csrf_exempt
def prepurchase_info(request: HttpRequest, country: str, tid: int) -> JsonResponse:
    """Return pre-purchase price breakdown and projected post-balance for a title."""
    try:
        title_obj = Title.objects.get(id=tid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    post_balance = ds.balance - title_obj.price
    price_str = f"{title_obj.price},00 Credit"
    raw_price = str(title_obj.price)
    return JsonResponse(
        {
            "prepurchase_info": {
                "tax_excluded": False,
                "purchasing_content": [
                    {
                        "eshop_sales_status": "onsale",
                        "content_size": title_obj.size,
                        "payment_amount": {
                            "price": {
                                "regular_price": {
                                    "amount": price_str,
                                    "currency": "CREDIT",
                                    "raw_value": raw_price,
                                    "id": 2172116800,
                                }
                            },
                            "total_amount": {
                                "amount": price_str,
                                "currency": "CREDIT",
                                "raw_value": raw_price,
                            },
                        },
                    }
                ],
                "current_balance": {
                    "amount": f"{ds.balance},00 Credit",
                    "currency": "CREDIT",
                    "raw_value": str(ds.balance),
                },
                "post_balance": {
                    "amount": f"{post_balance},00 Credit",
                    "currency": "EUR",
                    "raw_value": str(post_balance),
                },
                "total_amount": {
                    "price": {
                        "regular_price": {
                            "amount": price_str,
                            "currency": "CREDIT",
                            "raw_value": raw_price,
                        }
                    },
                    "total_amount": {
                        "amount": price_str,
                        "currency": "CREDIT",
                        "raw_value": raw_price,
                    },
                },
            }
        }
    )


@csrf_exempt
def purchase_title(request: HttpRequest, country: str, tid: int) -> JsonResponse:
    """Purchase a public title (or return existing ticket if already owned)."""
    try:
        title_obj = Title.objects.get(id=tid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})

    device_id = request.session.get("deviceid")
    if not device_id:
        return _session_timeout_response()

    with transaction.atomic():
        try:
            ds = Client3DS.objects.select_for_update().get(consoleid=device_id)
        except ObjectDoesNotExist:
            return _session_timeout_response()

        if not title_obj.public:
            return JsonResponse(
                {
                    "error": {
                        "code": "6265",
                        "message": "This title is not public.\nYou cannot download it.",
                    }
                },
                status=400,
            )

        owned = ownedTitle.objects.filter(title=title_obj, owner=ds).first()
        if owned is None:
            if ds.balance < title_obj.price:
                return JsonResponse(
                    {
                        "error": {
                            "code": "8167",
                            "message": "You don't have enough money for that.",
                        }
                    },
                    status=400,
                )
            ds.balance -= title_obj.price
            ds.save(update_fields=["balance"])
            owned = ownedTitle.objects.create(
                title=title_obj,
                ticketid=_generate_ticket_id(),
                version=title_obj.version,
                owner=ds,
            )

    return JsonResponse(
        {
            "transaction_result": {
                "transaction_id": 1,
                "title_id": title_obj.tid,
                "ticket_id": int(owned.ticketid, 16),
                "post_balance": {
                    "amount": f"{ds.balance},00 Credit",
                    "currency": "CREDIT",
                    "raw_value": str(ds.balance),
                },
                "business_type": "NCL_DIST",
                "integrated_account": True,
            }
        }
    )


@csrf_exempt
def purchase_ticket(request: HttpRequest, country: str, tid: int) -> JsonResponse:
    """Purchase an in-app / DLC item ticket for a title."""
    raw_item_id = request.POST.get("item_id[]")
    if raw_item_id is None:
        return JsonResponse({"error": True})
    try:
        aitem = item.objects.select_related("title").get(id=int(raw_item_id), title_id=tid)
    except (ValueError, TypeError, ObjectDoesNotExist):
        return JsonResponse({"error": True})

    device_id = request.session.get("deviceid")
    if not device_id:
        return _session_timeout_response()

    with transaction.atomic():
        try:
            ds = Client3DS.objects.select_for_update().get(consoleid=device_id)
        except ObjectDoesNotExist:
            return _session_timeout_response()

        owned = ownedTicket.objects.filter(item=aitem, owner=ds).first()
        if owned is None:
            if ds.balance < aitem.price:
                return JsonResponse(
                    {
                        "error": {
                            "code": "8167",
                            "message": "You don't have enough money for that.",
                        }
                    },
                    status=400,
                )
            ds.balance -= aitem.price
            ds.save(update_fields=["balance"])
            owned = ownedTicket.objects.create(
                item=aitem,
                ticketid=_generate_ticket_id(),
                owner=ds,
            )

    return JsonResponse(
        {
            "transaction_results": {
                "transaction_result": [
                    {
                        "transaction_id": 1,
                        "title_id": aitem.title.tid,
                        "ticket_id": int(owned.ticketid, 16),
                        "post_balance": {
                            "amount": f"{ds.balance},00 Credit",
                            "currency": "CREDIT",
                            "raw_value": str(ds.balance),
                        },
                        "integrated_account": True,
                    }
                ]
            }
        }
    )


@csrf_exempt
def tax_location(request: HttpRequest) -> JsonResponse:
    """Return tax location metadata for the authenticated device."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    return JsonResponse(
        {
            "tax_location": {
                "state": "United States",
                "state_code": ds.country,
                "id": 71647,
            }
        }
    )


@csrf_exempt
def redeem_title(request: HttpRequest, country: str, tid: int) -> JsonResponse:
    """Redeem a one-time title download card atomically."""
    device_id = request.session.get("deviceid")
    if not device_id:
        return _session_timeout_response()

    try:
        title_obj = Title.objects.get(id=tid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})

    card_number = request.POST.get("card_number")
    if not card_number:
        return JsonResponse(
            {
                "error": {
                    "code": "6561",
                    "message": "This code is incorrect.\nPlease check up your code and try again.",
                }
            },
            status=400,
        )

    with transaction.atomic():
        try:
            ds = Client3DS.objects.select_for_update().get(consoleid=device_id)
        except ObjectDoesNotExist:
            return _session_timeout_response()
        try:
            card = redeemableCard.objects.select_for_update().get(code=card_number)
        except ObjectDoesNotExist:
            return JsonResponse(
                {
                    "error": {
                        "code": "6561",
                        "message": (
                            "This code is incorrect.\nPlease check up your code and try again."
                        ),
                    }
                },
                status=400,
            )
        if card.used:
            return JsonResponse(
                {"error": {"code": "3101", "message": "This code is already used.\nSorry!"}},
                status=400,
            )
        if card.is_money:
            return JsonResponse(
                {
                    "error": {
                        "code": "6969",
                        "message": "This is a prepaid balance card.\nPlease use Add Funds instead.",
                    }
                },
                status=400,
            )
        if card.content != title_obj.tid:
            return JsonResponse(
                {
                    "error": {
                        "code": "9468",
                        "message": "Invalid title ID.\nPlease check up your code and try again.",
                    }
                },
                status=400,
            )

        card.used = True
        card.save(update_fields=["used"])
        tikid = _generate_ticket_id()
        ownedTitle.objects.create(
            title=title_obj,
            version=title_obj.version,
            ticketid=tikid,
            owner=ds,
        )

    return JsonResponse(
        {
            "transaction_result": {
                "transaction_id": 1,
                "title_id": title_obj.tid,
                "ticket_id": int(tikid, 16),
                "post_balance": {
                    "amount": f"{ds.balance},00 Credit",
                    "currency": "CREDIT",
                    "raw_value": str(ds.balance),
                },
                "business_type": "NCL_DIST",
                "integrated_account": True,
            }
        }
    )


@csrf_exempt
def transactions(request: HttpRequest) -> JsonResponse:
    """Return the authenticated device's title download transaction history."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    owned_titles = ownedTitle.objects.filter(owner=ds).select_related("title").order_by("id")
    tx_list = [
        {
            "date": owned.title.date.strftime("%d.%m.%Y") if owned.title.date else "",
            "type": "Title Download",
            "description": owned.title.name,
            "transaction_amount": {
                "amount": "0,00",
                "currency": "EUR",
                "raw_value": "0",
            },
            "balance": {
                "amount": "0,00",
                "currency": "EUR",
                "raw_value": "0",
            },
            "title": {},
            "receipt": False,
            "index": idx,
            "id": owned.title.id,
        }
        for idx, owned in enumerate(owned_titles, start=1)
    ]
    return JsonResponse(
        {
            "transactions": {
                "transaction": tx_list,
                "length": len(tx_list),
                "offset": 0,
                "total": len(tx_list),
            }
        }
    )


@csrf_exempt
def shared_titles(request: HttpRequest) -> JsonResponse:
    """Return full title metadata for all titles owned by the authenticated device."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()
    owned_entries = (
        ownedTitle.objects.filter(owner=ds)
        .select_related("title__platform", "title__publisher")
        .prefetch_related("title__genre")
    )
    titles = [_serialize_client_title(entry.title) for entry in owned_entries]
    return JsonResponse({"owned_titles": {"owned_title": titles, "total": len(titles)}})


@csrf_exempt
def id_pair(request: HttpRequest) -> JsonResponse:
    """Return unsupported error for title ID pair lookup."""
    return JsonResponse(
        {
            "error": {
                "code": "6569",
                "message": ("Due to technical limitations,\nthis functionnality is not available."),
            }
        },
        status=401,
    )


@csrf_exempt
def public_status(request: HttpRequest, country: str) -> JsonResponse:
    """Return whether a title is PUBLIC or PRIVATE."""
    raw_uid = request.GET.get("ns_uid")
    if raw_uid is None:
        return JsonResponse({"error": True})
    try:
        title_obj = Title.objects.get(id=int(raw_uid))
    except (ValueError, TypeError, ObjectDoesNotExist):
        return JsonResponse(
            {"error": {"code": "5546", "message": "Title not found."}},
            status=400,
        )
    status_label = "PUBLIC" if title_obj.public else "PRIVATE"
    return JsonResponse(
        {
            "title_public_status": {
                "public_status": status_label,
                "type": "T",
                "ns_uid": title_obj.id,
                "title_id": title_obj.tid,
            }
        }
    )


@csrf_exempt
def votable_titles(request: HttpRequest) -> JsonResponse:
    """Return titles owned by the authenticated device that are eligible for voting."""
    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    owned_titles = (
        ownedTitle.objects.filter(owner=ds)
        .select_related(
            "title__platform",
            "title__publisher",
            "title__parentalControl",
            "title__region",
        )
        .order_by("id")
    )
    contents = [
        {
            "title": {
                "platform": {
                    "name": owned.title.platform.name,
                    "id": owned.title.platform.id,
                    "device": "CTR",
                    "category": 8,
                },
                "publisher": {
                    "name": owned.title.publisher.publisher_name,
                    "id": owned.title.publisher.id,
                },
                "rating_info": {
                    "rating_system": {
                        "name": owned.title.parentalControl.parental_system_name,
                        "id": owned.title.parentalControl.parental_system_id,
                    },
                    "rating": {
                        "icons": {
                            "icon": [
                                {
                                    "url": owned.title.parentalControl.icon_url_normal,
                                    "type": "normal",
                                },
                                {
                                    "url": owned.title.parentalControl.icon_url_small,
                                    "type": "small",
                                },
                            ]
                        },
                        "name": owned.title.parentalControl.age_name,
                        "age": owned.title.parentalControl.age_number,
                        "id": owned.title.parentalControl.id,
                    },
                },
                "release_date_on_eshop": str(owned.title.date),
                "release_date_on_retail": str(owned.title.date),
                "retail_sales": False,
                "eshop_sales": not owned.title.is_not_downloadable,
                "in_app_purchase": owned.title.in_app_purchase,
                "name": f"• {owned.title.region.initial} • \n{owned.title.name}",
                "id": owned.title.id,
                "icon_url": owned.title.icon_url,
                "banner_url": owned.title.banner_url,
            },
            "index": idx,
        }
        for idx, owned in enumerate(owned_titles, start=1)
    ]
    return JsonResponse(
        {
            "contents": {
                "content": contents,
                "length": len(contents),
                "offset": 0,
                "total": len(contents),
            }
        }
    )


@csrf_exempt
def vote(request: HttpRequest) -> JsonResponse:
    """Submit a user rating/survey vote for a catalog title."""
    if request.method != "POST":
        return JsonResponse(
            {"error": {"code": "405", "message": "Method Not Allowed"}},
            status=405,
        )

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    required_params = ("id", "age", "gender", "q3", "q4", "q5")
    for param in required_params:
        if param not in request.POST:
            return JsonResponse(
                {"error": {"code": "400", "message": f"Missing required parameter: {param}"}},
                status=400,
            )

    try:
        title_id = int(request.POST["id"])
        age = int(request.POST["age"])
        q3_score = int(request.POST["q3"])
    except ValueError:
        return JsonResponse(
            {"error": {"code": "400", "message": "Invalid numeric vote parameter."}},
            status=400,
        )

    if age < 0 or not (1 <= q3_score <= 5):
        return JsonResponse(
            {"error": {"code": "400", "message": "Vote parameter out of range."}},
            status=400,
        )

    gender = request.POST["gender"].strip()[:10]
    q4 = request.POST["q4"].strip().lower() == "true"
    q5 = request.POST["q5"].strip().lower() == "true"

    try:
        voted_title = Title.objects.get(id=title_id)
    except ObjectDoesNotExist:
        return JsonResponse(
            {"error": {"code": "5546", "message": "Title not found."}},
            status=404,
        )

    Vote.objects.create(
        client=ds,
        voted_title=voted_title,
        age=age,
        gender=gender,
        q3=str(q3_score),
        q4=q4,
        q5=q5,
    )
    return JsonResponse({}, status=200)


@csrf_exempt
def votes(request: HttpRequest) -> JsonResponse:
    """List submitted votes for the authenticated device or submit a new vote via POST."""
    if request.method == "POST":
        return vote(request)

    ds = _get_session_client(request)
    if ds is None:
        return _session_timeout_response()

    user_votes = [
        {
            "id": entry.voted_title_id,
            "age": entry.age,
            "gender": entry.gender,
            "q3": entry.q3,
            "q4": entry.q4,
            "q5": entry.q5,
        }
        for entry in Vote.objects.filter(client=ds).order_by("id")
    ]
    return JsonResponse(
        {
            "votes": {
                "vote": user_votes,
                "length": len(user_votes),
                "total": len(user_votes),
            }
        }
    )


@csrf_exempt
def current_raw(request: HttpRequest) -> HttpResponse:
    """Return raw balance string for a device ID (defaults to '0' if unknown)."""
    device_id = request.POST.get("device_id")
    if not device_id:
        return HttpResponse("0")
    try:
        ds = Client3DS.objects.get(consoleid=device_id)
    except ObjectDoesNotExist:
        return HttpResponse("0")
    return HttpResponse(str(ds.balance))
