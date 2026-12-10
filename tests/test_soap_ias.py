"""Tests for IAS (Identity Authentication Service) SOAP endpoints."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from ias import IAS_CHALLENGE
from shopdeckdb.models import Client3DS
from soap_utils import CTR_EC_USER_AGENT

IAS_URL = "/ias/services/IdentityAuthenticationSOAP"


def _soap_envelope(body_xml: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:ias="urn:ias.wsapi.broadon.com">'
        f"<SOAP-ENV:Body>{body_xml}</SOAP-ENV:Body>"
        "</SOAP-ENV:Envelope>"
    ).encode()


def test_ias_ping_and_error_guards(flask_client: FlaskClient) -> None:
    assert flask_client.post(IAS_URL, data=b"UwU").data == b"OwO"
    assert flask_client.post(IAS_URL, data=b"not-xml").data == b"Error"

    unknown = _soap_envelope("<ias:DoesNotExist/>")
    assert flask_client.post(IAS_URL, data=unknown, headers={"User-Agent": "Bad"}).data == b"Error"
    assert (
        flask_client.post(IAS_URL, data=unknown, headers={"User-Agent": CTR_EC_USER_AGENT}).data
        == b"Error"
    )


@pytest.mark.django_db
def test_ias_ack_and_challenge(flask_client: FlaskClient, client_3ds: Client3DS) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}
    for action, expected in (
        ("ias:SetIVSData", b"SetIVSDataResponse"),
        ("ias:SetCountry", b"SetCountryResponse"),
        ("ias:GetChallenge", IAS_CHALLENGE.encode()),
    ):
        body = (
            f"<{action}>"
            f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
            "<ias:MessageId>msg-ias</ias:MessageId>"
            f"</{action}>"
        )
        resp = flask_client.post(IAS_URL, data=_soap_envelope(body), headers=headers)
        assert resp.status_code == 200
        assert expected in resp.data


@pytest.mark.django_db
def test_ias_register_and_get_registration_info(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}
    for action, expected_tag in (
        ("ias:Register", b"RegisterResponse"),
        ("ias:GetRegistrationInfo", b"GetRegistrationInfoResponse"),
    ):
        bad_body = (
            f"<{action}>"
            f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
            "<ias:MessageId>msg-reg</ias:MessageId>"
            "<ias:Challenge>wrong</ias:Challenge>"
            f"</{action}>"
        )
        assert (
            flask_client.post(IAS_URL, data=_soap_envelope(bad_body), headers=headers).data
            == b"Error"
        )

        ok_body = (
            f"<{action}>"
            f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
            "<ias:MessageId>msg-reg</ias:MessageId>"
            f"<ias:Challenge>{IAS_CHALLENGE}</ias:Challenge>"
            f"</{action}>"
        )
        resp = flask_client.post(IAS_URL, data=_soap_envelope(ok_body), headers=headers)
        assert resp.status_code == 200
        assert expected_tag in resp.data
        assert client_3ds.devicetoken.encode() in resp.data


@pytest.mark.django_db
def test_ias_unregister_validates_account_id(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}

    wrong_id_body = (
        "<ias:Unregister>"
        f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
        "<ias:MessageId>msg-unreg</ias:MessageId>"
        f"<ias:AccountId>{client_3ds.id + 1}</ias:AccountId>"
        "</ias:Unregister>"
    )
    assert (
        flask_client.post(IAS_URL, data=_soap_envelope(wrong_id_body), headers=headers).data
        == b"Error"
    )
    assert Client3DS.objects.filter(pk=client_3ds.pk).exists()

    non_int_body = (
        "<ias:Unregister>"
        f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
        "<ias:MessageId>msg-unreg</ias:MessageId>"
        "<ias:AccountId>abc</ias:AccountId>"
        "</ias:Unregister>"
    )
    assert (
        flask_client.post(IAS_URL, data=_soap_envelope(non_int_body), headers=headers).data
        == b"Error"
    )

    ok_body = (
        "<ias:Unregister>"
        f"<ias:DeviceId>{client_3ds.consoleid}</ias:DeviceId>"
        "<ias:MessageId>msg-unreg</ias:MessageId>"
        f"<ias:AccountId>{client_3ds.id}</ias:AccountId>"
        "</ias:Unregister>"
    )
    resp = flask_client.post(IAS_URL, data=_soap_envelope(ok_body), headers=headers)
    assert resp.status_code == 200
    assert b"UnregisterResponse" in resp.data
    assert not Client3DS.objects.filter(pk=client_3ds.pk).exists()
