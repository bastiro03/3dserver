"""Tests for CAS (Cataloging Service) SOAP endpoints."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from shopdeckdb.models import Title, item
from soap_utils import CTR_EC_USER_AGENT

CAS_URL = "/cas/services/CatalogingSOAP"


def _soap_envelope(body_xml: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:cas="urn:cas.wsapi.broadon.com">'
        f"<SOAP-ENV:Body>{body_xml}</SOAP-ENV:Body>"
        "</SOAP-ENV:Envelope>"
    ).encode()


def test_cas_ping_and_error_guards(flask_client: FlaskClient) -> None:
    assert flask_client.post(CAS_URL, data=b"IwI").data == b"TwT"
    assert flask_client.post(CAS_URL, data=b"<bad").data == b"Error"

    unknown = _soap_envelope("<cas:Unknown/>")
    assert flask_client.post(CAS_URL, data=unknown, headers={"User-Agent": "Bad"}).data == b"Error"
    assert (
        flask_client.post(CAS_URL, data=unknown, headers={"User-Agent": CTR_EC_USER_AGENT}).data
        == b"Error"
    )


@pytest.mark.django_db
def test_cas_list_titles_ex(flask_client: FlaskClient, sample_title: Title) -> None:
    headers = {"User-Agent": CTR_EC_USER_AGENT}
    body = (
        "<cas:ListTitlesEx>"
        "<cas:DeviceId>123456789012</cas:DeviceId>"
        "<cas:MessageId>msg-cas</cas:MessageId>"
        f"<cas:TitleId>{sample_title.tid}</cas:TitleId>"
        "</cas:ListTitlesEx>"
    )
    resp = flask_client.post(CAS_URL, data=_soap_envelope(body), headers=headers)
    assert resp.status_code == 200
    assert sample_title.tid.encode() in resp.data
    assert f"<Value>{sample_title.version}</Value>".encode() in resp.data


@pytest.mark.django_db
def test_cas_list_items_handles_missing_single_and_itemcode_filters(
    flask_client: FlaskClient,
    sample_title: Title,
    sample_item: item,
) -> None:
    other_item = item.objects.create(title=sample_title, itemcode="DLC002", price=75, limit=1)
    headers = {"User-Agent": CTR_EC_USER_AGENT}

    # Regression: no AttributeFilters should return all items without crashing.
    no_filter_body = (
        "<cas:ListItems>"
        "<cas:DeviceId>123456789012</cas:DeviceId>"
        "<cas:MessageId>msg-1</cas:MessageId>"
        f"<cas:TitleId>{sample_title.tid}</cas:TitleId>"
        "</cas:ListItems>"
    )
    resp = flask_client.post(CAS_URL, data=_soap_envelope(no_filter_body), headers=headers)
    assert resp.status_code == 200
    assert b"<ListResultTotalSize>2</ListResultTotalSize>" in resp.data

    # Regression: single AttributeFilters element (dict in xmltodict) should not raise KeyError.
    single_filter_body = (
        "<cas:ListItems>"
        "<cas:DeviceId>123456789012</cas:DeviceId>"
        "<cas:MessageId>msg-2</cas:MessageId>"
        f"<cas:TitleId>{sample_title.tid}</cas:TitleId>"
        "<cas:AttributeFilters><cas:Name>other</cas:Name><cas:Value>x</cas:Value></cas:AttributeFilters>"
        "</cas:ListItems>"
    )
    resp = flask_client.post(CAS_URL, data=_soap_envelope(single_filter_body), headers=headers)
    assert resp.status_code == 200
    assert b"<ListResultTotalSize>2</ListResultTotalSize>" in resp.data

    # 4 filters with sys.ItemCode at index 3 filters to the requested item.
    itemcode_filter_body = (
        "<cas:ListItems>"
        "<cas:DeviceId>123456789012</cas:DeviceId>"
        "<cas:MessageId>msg-3</cas:MessageId>"
        f"<cas:TitleId>{sample_title.tid}</cas:TitleId>"
        "<cas:AttributeFilters><cas:Name>a</cas:Name><cas:Value>1</cas:Value></cas:AttributeFilters>"
        "<cas:AttributeFilters><cas:Name>b</cas:Name><cas:Value>2</cas:Value></cas:AttributeFilters>"
        "<cas:AttributeFilters><cas:Name>c</cas:Name><cas:Value>3</cas:Value></cas:AttributeFilters>"
        f"<cas:AttributeFilters><cas:Name>sys.ItemCode</cas:Name><cas:Value>{other_item.itemcode}</cas:Value></cas:AttributeFilters>"
        "</cas:ListItems>"
    )
    resp = flask_client.post(CAS_URL, data=_soap_envelope(itemcode_filter_body), headers=headers)
    assert resp.status_code == 200
    assert b"<ListResultTotalSize>1</ListResultTotalSize>" in resp.data
    assert other_item.itemcode.encode() in resp.data
    assert sample_item.itemcode.encode() not in resp.data

    # 4 filters with unexpected name at index 3 returns Error.
    wrong_fourth_body = (
        "<cas:ListItems>"
        "<cas:DeviceId>123456789012</cas:DeviceId>"
        "<cas:MessageId>msg-4</cas:MessageId>"
        f"<cas:TitleId>{sample_title.tid}</cas:TitleId>"
        "<cas:AttributeFilters><cas:Name>a</cas:Name><cas:Value>1</cas:Value></cas:AttributeFilters>"
        "<cas:AttributeFilters><cas:Name>b</cas:Name><cas:Value>2</cas:Value></cas:AttributeFilters>"
        "<cas:AttributeFilters><cas:Name>c</cas:Name><cas:Value>3</cas:Value></cas:AttributeFilters>"
        "<cas:AttributeFilters><cas:Name>wrong.Attr</cas:Name><cas:Value>x</cas:Value></cas:AttributeFilters>"
        "</cas:ListItems>"
    )
    assert (
        flask_client.post(CAS_URL, data=_soap_envelope(wrong_fourth_body), headers=headers).data
        == b"Error"
    )
