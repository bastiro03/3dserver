"""Tests for ECS (E-Commerce Service) SOAP endpoints."""

from __future__ import annotations

import base64

import pytest
import xmltodict
from flask.testing import FlaskClient

from shopdeckdb.models import (
    Client3DS,
    Title,
    customTitleID,
    item,
    ownedTicket,
    ownedTitle,
)
from soap_utils import CTR_EC_USER_AGENT, CTR_NUP_USER_AGENT

ECS_URL = "/ecs/services/ECommerceSOAP"


def _soap_envelope(body_xml: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:ecs="urn:ecs.wsapi.broadon.com">'
        f"<SOAP-ENV:Body>{body_xml}</SOAP-ENV:Body>"
        "</SOAP-ENV:Envelope>"
    ).encode()


def test_ecs_ping(flask_client: FlaskClient) -> None:
    resp = flask_client.post(ECS_URL, data=b"OwO")
    assert resp.status_code == 200
    assert resp.data == b"UwU"


def test_ecs_invalid_xml_and_user_agent(flask_client: FlaskClient) -> None:
    assert flask_client.post(ECS_URL, data=b"<broken").data == b"Error"

    payload = _soap_envelope("<ecs:UnknownAction/>")
    resp = flask_client.post(ECS_URL, data=payload, headers={"User-Agent": "BadAgent"})
    assert resp.data == b"Error"

    # Regression: unknown action should return "Error", not crash with 500 TypeError.
    resp = flask_client.post(ECS_URL, data=payload, headers={"User-Agent": CTR_EC_USER_AGENT})
    assert resp.status_code == 200
    assert resp.data == b"Error"


@pytest.mark.django_db
def test_get_account_status_creates_new_client_and_requests_registration(
    flask_client: FlaskClient,
) -> None:
    body = (
        "<ecs:GetAccountStatus>"
        "<ecs:DeviceId>999888777666</ecs:DeviceId>"
        "<ecs:MessageId>msg-1</ecs:MessageId>"
        "<ecs:Language>en</ecs:Language>"
        "<ecs:Region>USA</ecs:Region>"
        "<ecs:Country>US</ecs:Country>"
        "</ecs:GetAccountStatus>"
    )
    resp = flask_client.post(
        ECS_URL,
        data=_soap_envelope(body),
        headers={"User-Agent": CTR_EC_USER_AGENT},
    )
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "text/xml; charset=utf-8"
    assert b"<ErrorCode>903</ErrorCode>" in resp.data

    created = Client3DS.objects.get(consoleid="999888777666")
    assert len(created.devicetoken) == 21
    assert len(created.uniquekey) == 21
    assert created.balance == 0


@pytest.mark.django_db
def test_get_account_status_account_id_mismatch_returns_902(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
) -> None:
    body = (
        "<ecs:GetAccountStatus>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-2</ecs:MessageId>"
        f"<ecs:AccountId>{client_3ds.id + 999}</ecs:AccountId>"
        f"<ecs:DeviceToken>{client_3ds.devicetoken}</ecs:DeviceToken>"
        "</ecs:GetAccountStatus>"
    )
    resp = flask_client.post(
        ECS_URL,
        data=_soap_envelope(body),
        headers={"User-Agent": CTR_NUP_USER_AGENT},
    )
    assert resp.status_code == 200
    assert b"<ErrorCode>902</ErrorCode>" in resp.data


@pytest.mark.django_db
def test_get_account_status_success_with_owned_and_custom_tivs(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    ownedTitle.objects.create(
        title=sample_title,
        ticketid="000400000000000f",
        version=sample_title.version,
        owner=client_3ds,
    )
    customTitleID.objects.create(tid="12345.0", related_to=client_3ds)

    body = (
        "<ecs:GetAccountStatus>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-3</ecs:MessageId>"
        f"<ecs:AccountId>{client_3ds.id}</ecs:AccountId>"
        f"<ecs:DeviceToken>{client_3ds.devicetoken}</ecs:DeviceToken>"
        "</ecs:GetAccountStatus>"
    )
    resp = flask_client.post(
        ECS_URL,
        data=_soap_envelope(body),
        headers={"User-Agent": CTR_EC_USER_AGENT},
    )
    assert resp.status_code == 200
    assert b"<ErrorCode>0</ErrorCode>" in resp.data
    assert b"<TIV>12345.0</TIV>" in resp.data
    assert f"<TIV>{int('000400000000000f', 16)}.0</TIV>".encode() in resp.data


@pytest.mark.django_db
def test_list_eticket_ids_and_sync_and_balance(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000010",
        version=sample_title.version,
        owner=client_3ds,
    )
    headers = {"User-Agent": CTR_EC_USER_AGENT}

    for action, expected_tag in (
        ("ecs:AccountListETicketIds", b"AccountListETicketIdsResponse"),
        ("ecs:DeleteSavedCard", b"DeleteSavedCardResponse"),
        ("ecs:GetStandbyMode", b"GetStandbyModeResponse"),
        ("ecs:AccountCheckBalance", b"AccountCheckBalanceResponse"),
        ("ecs:CurrencyAccountsCheckBalance", b"CurrencyAccountsCheckBalanceResponse"),
    ):
        body = (
            f"<{action}>"
            f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
            "<ecs:MessageId>msg-sync</ecs:MessageId>"
            f"</{action}>"
        )
        resp = flask_client.post(ECS_URL, data=_soap_envelope(body), headers=headers)
        assert resp.status_code == 200
        assert expected_tag in resp.data


@pytest.mark.django_db
def test_account_get_etickets_patches_title_ticket_and_captures_devicecert(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    client_3ds.devicecert_consoleid = None
    client_3ds.save()

    ticket_hex = "0004001122334455"
    ownedTitle.objects.create(
        title=sample_title,
        ticketid=ticket_hex,
        version=sample_title.version,
        owner=client_3ds,
    )

    cert_raw = bytearray(0xE0)
    cert_raw[0xC6:0xCE] = b"AABBCCDD"
    cert_b64 = base64.b64encode(bytes(cert_raw)).decode("ascii")

    body = (
        "<ecs:AccountGetETickets>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-tik</ecs:MessageId>"
        f"<ecs:TicketId>{int(ticket_hex, 16)}</ecs:TicketId>"
        f"<ecs:DeviceCert>{cert_b64}</ecs:DeviceCert>"
        "</ecs:AccountGetETickets>"
    )
    resp = flask_client.post(
        ECS_URL,
        data=_soap_envelope(body),
        headers={"User-Agent": CTR_EC_USER_AGENT},
    )
    assert resp.status_code == 200

    refreshed = Client3DS.objects.get(pk=client_3ds.pk)
    assert refreshed.devicecert_consoleid == "AABBCCDD"

    parsed = xmltodict.parse(resp.data)
    etickets_b64 = parsed["soapenv:Envelope"]["soapenv:Body"]["AccountGetETicketsResponse"][
        "ETickets"
    ]
    raw_tik = base64.b64decode(etickets_b64)
    assert raw_tik[0x1D0:0x1D8] == bytes.fromhex(ticket_hex)
    assert raw_tik[0x1D8:0x1DC] == bytes.fromhex("AABBCCDD")
    assert raw_tik[0x1DC:0x1E4] == bytes.fromhex(sample_title.tid)
    assert raw_tik[0x21C:0x220] == int(f"{client_3ds.id:08d}", 16).to_bytes(4, "big")
    # Owned title record must persist after delivery.
    assert ownedTitle.objects.filter(ticketid=ticket_hex, owner=client_3ds).exists()


@pytest.mark.django_db
def test_account_get_etickets_consumes_one_time_item_ticket(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_item: item,
) -> None:
    ticket_hex = "0004998877665544"
    ownedTicket.objects.create(item=sample_item, ticketid=ticket_hex, owner=client_3ds)

    body = (
        "<ecs:AccountGetETickets>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-dlc</ecs:MessageId>"
        f"<ecs:TicketId>{int(ticket_hex, 16)}</ecs:TicketId>"
        "</ecs:AccountGetETickets>"
    )
    resp = flask_client.post(
        ECS_URL,
        data=_soap_envelope(body),
        headers={"User-Agent": CTR_EC_USER_AGENT},
    )
    assert resp.status_code == 200
    assert b"<ETickets>" in resp.data
    assert not ownedTicket.objects.filter(ticketid=ticket_hex).exists()


@pytest.mark.django_db
def test_account_get_etickets_invalid_ticket_id_or_cert(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}
    bad_body = (
        "<ecs:AccountGetETickets>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-bad</ecs:MessageId>"
        "<ecs:TicketId>not-an-int</ecs:TicketId>"
        "</ecs:AccountGetETickets>"
    )
    assert flask_client.post(ECS_URL, data=_soap_envelope(bad_body), headers=headers).data == (
        b"Error"
    )

    client_3ds.devicecert_consoleid = None
    client_3ds.save()
    ticket_hex = "0004000000000099"
    ownedTitle.objects.create(
        title=sample_title,
        ticketid=ticket_hex,
        version=1024,
        owner=client_3ds,
    )
    short_cert_body = (
        "<ecs:AccountGetETickets>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-cert</ecs:MessageId>"
        f"<ecs:TicketId>{int(ticket_hex, 16)}</ecs:TicketId>"
        "<ecs:DeviceCert>AAAA</ecs:DeviceCert>"
        "</ecs:AccountGetETickets>"
    )
    assert (
        flask_client.post(ECS_URL, data=_soap_envelope(short_cert_body), headers=headers).data
        == b"Error"
    )


@pytest.mark.django_db
def test_get_taxes(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_item: item,
) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}
    body = (
        "<ecs:GetTaxes>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-tax</ecs:MessageId>"
        f"<ecs:Items>{sample_item.id}</ecs:Items>"
        "</ecs:GetTaxes>"
    )
    resp = flask_client.post(ECS_URL, data=_soap_envelope(body), headers=headers)
    assert resp.status_code == 200
    assert f"<ItemId>{sample_item.id}</ItemId>".encode() in resp.data
    assert f"<PreTaxAmount>{sample_item.price}.00</PreTaxAmount>".encode() in resp.data

    bad_item_body = (
        "<ecs:GetTaxes>"
        f"<ecs:DeviceId>{client_3ds.consoleid}</ecs:DeviceId>"
        "<ecs:MessageId>msg-tax</ecs:MessageId>"
        "<ecs:Items>invalid</ecs:Items>"
        "</ecs:GetTaxes>"
    )
    assert (
        flask_client.post(ECS_URL, data=_soap_envelope(bad_item_body), headers=headers).data
        == b"Error"
    )
