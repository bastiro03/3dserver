"""IAS (Identity Authentication Service) SOAP endpoint blueprint."""

from __future__ import annotations

import logging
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

from shopdeckdb.models import Client3DS  # noqa: E402

logger = logging.getLogger("shopdeck.ias")

# Static challenge matching templates/ias/getChallenge.xml.
IAS_CHALLENGE = "526726942"

ias = Blueprint("ias", "ias")


def _handle_simple_ack(payload: dict[str, Any], response_name: str) -> Response | str:
    device_id = payload.get("ias:DeviceId")
    message_id = payload.get("ias:MessageId")
    if device_id is None or message_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        "ias/setIVSData.xml",
        id=ds.consoleid,
        message=message_id,
        iasname=response_name,
    )


def _handle_get_challenge(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ias:DeviceId")
    message_id = payload.get("ias:MessageId")
    if device_id is None or message_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        "ias/getChallenge.xml",
        id=ds.consoleid,
        message=message_id,
    )


def _handle_registration(payload: dict[str, Any], template_name: str) -> Response | str:
    device_id = payload.get("ias:DeviceId")
    message_id = payload.get("ias:MessageId")
    challenge = payload.get("ias:Challenge")
    if device_id is None or message_id is None or str(challenge) != IAS_CHALLENGE:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
    except ObjectDoesNotExist:
        return "Error"
    return xml_response(
        template_name,
        id=ds.consoleid,
        message=message_id,
        accountid=ds.id,
        devicetoken=ds.devicetoken,
        country=ds.country,
    )


def _handle_unregister(payload: dict[str, Any]) -> Response | str:
    device_id = payload.get("ias:DeviceId")
    message_id = payload.get("ias:MessageId")
    raw_account_id = payload.get("ias:AccountId")
    if device_id is None or message_id is None or raw_account_id is None:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=str(device_id))
        account_id = int(raw_account_id)
    except (ObjectDoesNotExist, ValueError, TypeError):
        return "Error"
    if account_id != int(ds.id):
        return "Error"
    logger.info("Unregistering Client3DS device %s (account %s)", ds.consoleid, ds.id)
    ds.delete()
    return xml_response(
        "ias/unregister.xml",
        id=device_id,
        message=message_id,
    )


@ias.route("/ias/services/IdentityAuthenticationSOAP", methods=["POST"])
def soap() -> Response | str:
    """Dispatch IAS SOAP XML operations for Nintendo 3DS clients."""
    raw_data = request.get_data()
    if raw_data == b"UwU":
        return "OwO"

    body = parse_soap_body(raw_data)
    if body is None:
        return "Error"

    if request.headers.get("User-Agent") != CTR_EC_USER_AGENT:
        return "Error"

    if isinstance(body.get("ias:SetIVSData"), dict):
        return _handle_simple_ack(body["ias:SetIVSData"], "SetIVSDataResponse")
    if isinstance(body.get("ias:SetCountry"), dict):
        return _handle_simple_ack(body["ias:SetCountry"], "SetCountryResponse")
    if isinstance(body.get("ias:GetChallenge"), dict):
        return _handle_get_challenge(body["ias:GetChallenge"])
    if isinstance(body.get("ias:Register"), dict):
        return _handle_registration(body["ias:Register"], "ias/register.xml")
    if isinstance(body.get("ias:Unregister"), dict):
        return _handle_unregister(body["ias:Unregister"])
    if isinstance(body.get("ias:GetRegistrationInfo"), dict):
        return _handle_registration(
            body["ias:GetRegistrationInfo"],
            "ias/getRegistrationInfo.xml",
        )

    return "Error"
