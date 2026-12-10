"""Flask SOAP and CDN server entrypoint for Nintendo 3DS eShop services."""

from __future__ import annotations

import logging

from flask import Flask

import assetcdn
import cas
import cdn
import ecs
import ias

logger = logging.getLogger("shopdeck.soap")


def create_app() -> Flask:
    """Create and configure the Flask SOAP/CDN WSGI application."""
    flask_app = Flask(__name__)
    flask_app.register_blueprint(ecs.ecs)
    flask_app.register_blueprint(ias.ias)
    flask_app.register_blueprint(cas.cas)
    flask_app.register_blueprint(cdn.ccs)
    flask_app.register_blueprint(assetcdn.cdn)
    logger.info("Shopdeck SOAP/CDN services initialized")
    return flask_app


app = create_app()
