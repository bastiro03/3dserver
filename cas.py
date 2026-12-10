"""CAS (Cataloging Service) SOAP endpoint blueprint."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, Response, request

from soap_utils import (
    CTR_EC_USER_AGENT,
    ensure_django_setup,
    parse_soap_body,
    xml_response,
)

ensure_django_setup()

from django.core.exceptions import ObjectDoesNotExist  # noqa: E402

from shopdeckdb.models import Title, item  # noqa: E402

cas = Blueprint("cas", "cas")


def _handle_list_titles_ex(payload: dict[str, Any]) -> Response | str:
    title_id = payload.get("cas:TitleId")
    device_id = payload.get("cas:DeviceId")
    message_id = payload.get("cas:MessageId")
    if title_id is None or device_id is None or message_id is None:
        return "Error"
    try:
        title = Title.objects.get(tid=str(title_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        "cas/listTitlesEx.xml",
        id=device_id,
        message=message_id,
        t=title,
    )


def _handle_list_items(payload: dict[str, Any]) -> Response | str:
    title_id = payload.get("cas:TitleId")
    device_id = payload.get("cas:DeviceId")
    message_id = payload.get("cas:MessageId")
    if title_id is None or device_id is None or message_id is None:
        return "Error"
    try:
        title = Title.objects.get(tid=str(title_id))
    except ObjectDoesNotExist:
        return "Error"

    itemcode: str | None = None
    attr_filters = payload.get("cas:AttributeFilters")
    if isinstance(attr_filters, list) and len(attr_filters) > 3:
        fourth_filter = attr_filters[3]
        if isinstance(fourth_filter, dict) and fourth_filter.get("cas:Name") == "sys.ItemCode":
            raw_code = fourth_filter.get("cas:Value")
            if raw_code is None:
                return "Error"
            itemcode = str(raw_code)
        else:
            return "Error"

    items_qs = item.objects.select_related("title").filter(title=title)
    if itemcode is not None:
        items_qs = items_qs.filter(itemcode=itemcode)

    items_list = list(items_qs)
    return xml_response(
        "cas/listItems.xml",
        id=device_id,
        message=message_id,
        items=items_list,
        length=len(items_list),
    )


@cas.route("/cas/services/CatalogingSOAP", methods=["POST"])
def soap() -> Response | str:
    """Dispatch CAS SOAP XML operations for Nintendo 3DS clients."""
    raw_data = request.get_data()
    if raw_data == b"IwI":
        return "TwT"

    body = parse_soap_body(raw_data)
    if body is None:
        return "Error"

    if request.headers.get("User-Agent") != CTR_EC_USER_AGENT:
        return "Error"

    if isinstance(body.get("cas:ListTitlesEx"), dict):
        return _handle_list_titles_ex(body["cas:ListTitlesEx"])
    if isinstance(body.get("cas:ListItems"), dict):
        return _handle_list_items(body["cas:ListItems"])

    return "Error"
