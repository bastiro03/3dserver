"""Shared helpers for the Flask-based 3DS SOAP and CDN services."""

from __future__ import annotations

import os
import secrets
import string
import time
from typing import Any
from xml.parsers.expat import ExpatError

import django
import xmltodict
from django.apps import apps
from flask import Response, make_response, render_template

CTR_EC_USER_AGENT = "CTR EC 040600 Mar 14 2012 13:32:39"
CTR_NUP_USER_AGENT = "CTR NUP 040600 Mar 14 2012 13:32:39"
TOKEN_ALPHABET = string.ascii_uppercase + string.ascii_lowercase + string.digits


def ensure_django_setup() -> None:
    """Initialize Django ORM once when running inside the standalone Flask SOAP server."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "shopdeck.settings")
    if not apps.ready:
        django.setup()


def generate_token(size: int = 21, chars: str = TOKEN_ALPHABET) -> str:
    """Generate a cryptographically secure random alphanumeric token."""
    return "".join(secrets.choice(chars) for _ in range(size))


def current_timestamp_ms() -> int:
    """Return the current Unix timestamp in milliseconds."""
    return round(time.time() * 1000)


def parse_soap_body(raw_body: bytes) -> dict[str, Any] | None:
    """Parse a SOAP XML request payload and return the SOAP-ENV:Body dict if valid."""
    if not raw_body:
        return None
    try:
        parsed: Any = xmltodict.parse(raw_body)
    except (ExpatError, ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    envelope = parsed.get("SOAP-ENV:Envelope")
    if not isinstance(envelope, dict):
        return None
    body = envelope.get("SOAP-ENV:Body")
    if not isinstance(body, dict):
        return None
    return body


def xml_response(template_name: str, **context: Any) -> Response:
    """Render an XML Jinja template and return a UTF-8 XML Flask response."""
    context.setdefault("time", current_timestamp_ms())
    response = make_response(render_template(template_name, **context))
    response.headers.set("Content-Type", "text/xml; charset=utf-8")
    return response
