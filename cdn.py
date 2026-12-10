"""CCS (Content Delivery Network) download endpoints for Nintendo 3DS titles."""

from __future__ import annotations

import re
from pathlib import Path

from flask import Blueprint, Response, request, send_file

from soap_utils import ensure_django_setup

ensure_django_setup()

from django.core.exceptions import ObjectDoesNotExist  # noqa: E402

from shopdeckdb.models import Client3DS, Title, ownedTitle  # noqa: E402

CDN_ROOT = (Path(__file__).resolve().parent / "cdn").resolve()
_SAFE_SEGMENT_RE = re.compile(r"^[0-9A-Za-z_-]+$")

ccs = Blueprint("ccs", "ccs")


def _resolve_cdn_file(tid: str, filename: str) -> Path | None:
    """Resolve a CDN file strictly within CDN_ROOT, blocking path traversal."""
    if not _SAFE_SEGMENT_RE.fullmatch(tid):
        return None
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    cdn_root = CDN_ROOT.resolve()
    candidate = (cdn_root / tid / filename).resolve()
    if not candidate.is_relative_to(cdn_root) or not candidate.is_file():
        return None
    return candidate


@ccs.route("/ccs/download/<tid>/tmd.<version>", methods=["GET"])
def download_tmd(tid: str, version: str) -> Response | str:
    """Serve the Title Metadata (tmd.bin) for an owned title and sync installed version."""
    if not _SAFE_SEGMENT_RE.fullmatch(tid):
        return "Error"
    try:
        title = Title.objects.get(tid=tid)
    except ObjectDoesNotExist:
        return "Error"
    device_id = request.args.get("deviceId")
    if not device_id:
        return "Error"
    try:
        ds = Client3DS.objects.get(consoleid=device_id)
    except ObjectDoesNotExist:
        return "Error"
    try:
        owned = ownedTitle.objects.get(title=title, owner=ds)
    except ObjectDoesNotExist:
        return "error"

    if owned.version < title.version:
        owned.version = title.version
        owned.save(update_fields=["version"])

    tmd_path = _resolve_cdn_file(tid, "tmd.bin")
    if tmd_path is None:
        return "error"
    return send_file(tmd_path, mimetype="application/octet-stream")


@ccs.route("/ccs/download/<tid>/<app>", methods=["GET"])
def download_app(tid: str, app: str) -> Response | str:
    """Serve a content .app file from the local CDN directory."""
    if not _SAFE_SEGMENT_RE.fullmatch(tid) or not _SAFE_SEGMENT_RE.fullmatch(app):
        return "error"
    app_path = _resolve_cdn_file(tid, f"{app}.app")
    if app_path is None:
        return "error"
    return send_file(app_path, mimetype="application/octet-stream")
