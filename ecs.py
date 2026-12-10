"""ECS (E-Commerce Service) SOAP endpoint blueprint for Nintendo 3DS clients."""

from __future__ import annotations

import base64
import binascii
import logging
from io import BytesIO
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, request

from soap_utils import (
    CTR_EC_USER_AGENT,
    CTR_NUP_USER_AGENT,
    ensure_django_setup,
    generate_token,
    parse_soap_body,
    xml_response,
)

ensure_django_setup()

from django.conf import settings  # noqa: E402
from django.core.exceptions import ObjectDoesNotExist  # noqa: E402

from shopdeckdb.models import (  # noqa: E402
    Client3DS,
    customTitleID,
    item,
    ownedTicket,
    ownedTitle,
)

logger = logging.getLogger("shopdeck.ecs")

BASE_DIR = Path(__file__).resolve().parent
BASETIK_PATH = BASE_DIR / "basetik.bin"
BASETIK_LICENCE_PATH = BASE_DIR / "basetik_licence.bin"

ALLOWED_USER_AGENTS = frozenset({CTR_EC_USER_AGENT, CTR_NUP_USER_AGENT})

# Backwards-compatible alias for secure token generation.
id_generator = generate_token

ecs = Blueprint("ecs", "ecs")


def _build_ticket(
    template_bytes: bytes,
    title_id: str,
    ticket_id: str,
    console_id: str,
    account_id: int,
) -> bytes:
    """Patch a base 3DS eTicket binary with title, ticket, console, and account IDs."""
    with BytesIO(template_bytes) as tk:
        tk.seek(0x1DC)
        tk.write(int(title_id, 16).to_bytes(8, "big"))
        tk.seek(0x1D0)
        tk.write(int(ticket_id, 16).to_bytes(8, "big"))
        tk.seek(0x1D8)
        tk.write(int(console_id, 16).to_bytes(4, "big"))
        aid = f"{account_id:08d}"
        tk.seek(0x21C)
        tk.write(int(aid, 16).to_bytes(4, "big"))
        return tk.getvalue()


def _extract_device_cert_console_id(device_cert_b64: Any) -> str | None:
    """Extract and validate the 8-char hex console ID from a base64 DeviceCert."""
    if not isinstance(device_cert_b64, str):
        return None
    try:
        decoded = base64.b64decode(device_cert_b64, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(decoded) < 0xCE:
        return None
    try:
        console_id = decoded[0xC6:0xCE].decode("utf-8")
        int(console_id, 16)
    except (UnicodeDecodeError, ValueError):
        return None
    return console_id


def _handle_get_account_status(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    if device_id is None or message_id is None:
        return "Error"

    logger.debug("Fetching account status for device %s", device_id)
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
        if "ecs:AccountId" in payload and str(ds.id) != str(payload["ecs:AccountId"]):
            return xml_response(
                "ecs/getAccountStatusError.xml",
                id=ds.consoleid,
                message=message_id,
                accountid=ds.id,
                country=ds.country,
                region=ds.region,
                setting=settings,
                errcode="902",
                errmsg="IAS - Account Id is not registered",
            )
    except ObjectDoesNotExist:
        lang = payload.get("ecs:Language")
        reg = payload.get("ecs:Region")
        country = payload.get("ecs:Country")
        if lang is None or reg is None or country is None:
            return "Error"
        logger.info("Creating new Client3DS for device %s", device_id)
        ds = Client3DS.objects.create(
            consoleid=str(device_id),
            devicetoken=id_generator(),
            is_terminated=False,
            balance=0,
            language=str(lang),
            region=str(reg),
            country=str(country),
            uniquekey=id_generator(),
        )

    if "ecs:DeviceToken" not in payload:
        return xml_response(
            "ecs/getAccountStatusError.xml",
            id=ds.consoleid,
            message=message_id,
            accountid=ds.id,
            country=ds.country,
            region=ds.region,
            setting=settings,
            errcode="903",
            errmsg="IAS - Invalid device token",
        )

    ctid = customTitleID.objects.filter(related_to=ds)
    owned = ownedTitle.objects.filter(owner=ds)
    return xml_response(
        "ecs/getAccountStatus.xml",
        id=ds.consoleid,
        message=message_id,
        accountid=ds.id,
        balance=ds.balance,
        country=ds.country,
        region=ds.region,
        owned=owned,
        setting=settings,
        customtid=ctid,
        int=int,
    )


def _handle_list_eticket_ids(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    if device_id is None or message_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    ctid = customTitleID.objects.filter(related_to=ds)
    owned = ownedTitle.objects.filter(owner=ds)
    return xml_response(
        "ecs/accountListETicketIds.xml",
        id=ds.consoleid,
        message=message_id,
        customtid=ctid,
        owned=owned,
        int=int,
    )


def _handle_simple_sync(payload: dict[str, Any], response_name: str) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    if device_id is None or message_id is None:
        return "Error"
    logger.debug("Synchronizing (%s) for device %s", response_name, device_id)
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        "ecs/deleteSavedCard.xml",
        id=ds.consoleid,
        message=message_id,
        ecsname=response_name,
    )


def _handle_get_etickets(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    raw_ticket_id = payload.get("ecs:TicketId")
    if device_id is None or message_id is None or raw_ticket_id is None:
        return "Error"

    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"

    try:
        ticket_id_hex = f"{int(raw_ticket_id):016x}"
    except (ValueError, TypeError):
        return "Error"

    owned_title = (
        ownedTitle.objects.select_related("title").filter(ticketid=ticket_id_hex, owner=ds).first()
    )
    owned_ticket = (
        None
        if owned_title is not None
        else ownedTicket.objects.select_related("item__title")
        .filter(ticketid=ticket_id_hex, owner=ds)
        .first()
    )
    if owned_title is None and owned_ticket is None:
        return "Error"

    if ds.devicecert_consoleid is None:
        cid = _extract_device_cert_console_id(payload.get("ecs:DeviceCert"))
        if cid is None:
            return "Error"
        logger.info("Stored DeviceCert console ID for device %s", ds.consoleid)
        ds.devicecert_consoleid = cid
        ds.save(update_fields=["devicecert_consoleid"])

    if owned_title is not None:
        ticket_bytes = BASETIK_PATH.read_bytes()
        title_id = owned_title.title.tid
        ticket_id = owned_title.ticketid
    else:
        assert owned_ticket is not None
        ticket_bytes = BASETIK_LICENCE_PATH.read_bytes()
        title_id = owned_ticket.item.title.tid
        ticket_id = owned_ticket.ticketid

    try:
        modified_tik = _build_ticket(
            template_bytes=ticket_bytes,
            title_id=title_id,
            ticket_id=ticket_id,
            console_id=ds.devicecert_consoleid,
            account_id=ds.id,
        )
    except ValueError:
        logger.exception("Invalid hex field when generating ticket for device %s", ds.consoleid)
        return "Error"

    # One-time item/DLC licence tickets are consumed upon delivery.
    if owned_ticket is not None:
        owned_ticket.delete()

    return xml_response(
        "ecs/getAccountETickets.xml",
        id=device_id,
        message=message_id,
        tik=base64.b64encode(modified_tik).decode("utf-8"),
    )


def _handle_check_balance(payload: dict[str, Any], response_name: str) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    if device_id is None or message_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        "ecs/accountCheckBalance.xml",
        id=ds.consoleid,
        message=message_id,
        balance=ds.balance,
        country=ds.country,
        ecsname=response_name,
    )


def _handle_get_taxes(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ecs:DeviceId")
    message_id = payload.get("ecs:MessageId")
    raw_item_id = payload.get("ecs:Items")
    if device_id is None or message_id is None or raw_item_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
        aitem = item.objects.get(id=int(raw_item_id))
    except (ObjectDoesNotExist, ValueError, TypeError):
        return "Error"
    return xml_response(
        "ecs/getTaxes.xml",
        id=ds.consoleid,
        message=message_id,
        country=ds.country,
        itemid=aitem.id,
        itemprice=aitem.price,
    )


@ecs.route("/ecs/services/ECommerceSOAP", methods=["POST"])
def soap() -> Response | str:
    """Dispatch ECS SOAP XML operations for Nintendo 3DS clients."""
    raw_data = request.get_data()
    if raw_data == b"OwO":
        return "UwU"

    body = parse_soap_body(raw_data)
    if body is None:
        return "Error"

    if request.headers.get("User-Agent") not in ALLOWED_USER_AGENTS:
        return "Error"

    if isinstance(body.get("ecs:GetAccountStatus"), dict):
        return _handle_get_account_status(body["ecs:GetAccountStatus"])
    if isinstance(body.get("ecs:AccountListETicketIds"), dict):
        return _handle_list_eticket_ids(body["ecs:AccountListETicketIds"])
    if isinstance(body.get("ecs:DeleteSavedCard"), dict):
        return _handle_simple_sync(body["ecs:DeleteSavedCard"], "DeleteSavedCardResponse")
    if isinstance(body.get("ecs:GetStandbyMode"), dict):
        return _handle_simple_sync(body["ecs:GetStandbyMode"], "GetStandbyModeResponse")
    if isinstance(body.get("ecs:AccountGetETickets"), dict):
        return _handle_get_etickets(body["ecs:AccountGetETickets"])
    if isinstance(body.get("ecs:AccountCheckBalance"), dict):
        return _handle_check_balance(
            body["ecs:AccountCheckBalance"],
            "AccountCheckBalanceResponse",
        )
    if isinstance(body.get("ecs:CurrencyAccountsCheckBalance"), dict):
        return _handle_check_balance(
            body["ecs:CurrencyAccountsCheckBalance"],
            "CurrencyAccountsCheckBalanceResponse",
        )
    if isinstance(body.get("ecs:GetTaxes"), dict):
        return _handle_get_taxes(body["ecs:GetTaxes"])

    return "Error"
