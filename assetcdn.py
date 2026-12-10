"""Local static asset CDN endpoints for the Flask SOAP/CDN server."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from flask import Blueprint, Response, send_file

ASSET_CDN_ROOT = (Path(__file__).resolve().parent / "assetcdn").resolve()

cdn = Blueprint("web", __name__)


def _resolve_asset_file(filename: str) -> Path | None:
    """Resolve an asset file strictly within ASSET_CDN_ROOT, blocking path traversal."""
    if not filename or "\x00" in filename or "\\" in filename:
        return None
    rel = PurePosixPath(filename)
    if rel.is_absolute() or ".." in rel.parts:
        return None
    asset_root = ASSET_CDN_ROOT.resolve()
    candidate = (asset_root / Path(*rel.parts)).resolve()
    if not candidate.is_relative_to(asset_root) or not candidate.is_file():
        return None
    return candidate


@cdn.route("/assets/<path:filename>", methods=["GET"])
def serve_file(filename: str) -> Response | tuple[str, int]:
    """Serve an asset file from the local assetcdn directory."""
    asset_path = _resolve_asset_file(filename)
    if asset_path is None:
        return ("File not found", 404)
    return send_file(asset_path)
