"""Django settings for the shopdeck (3dserver) project."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _env_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: set DJANGO_SECRET_KEY in production!
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-shopdeck-dev-only-change-in-production",
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = _env_bool("DJANGO_DEBUG", default=False)

_raw_allowed_hosts = os.environ.get("DJANGO_ALLOWED_HOSTS")
ALLOWED_HOSTS: list[str] = (
    [h.strip() for h in _raw_allowed_hosts.split(",") if h.strip()] if _raw_allowed_hosts else ["*"]
)

# Required as SAMEORIGIN for django-admin-interface modal windows.
X_FRAME_OPTIONS = "SAMEORIGIN"

_log_handlers: dict[str, Any] = {
    "console": {
        "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
        "class": "logging.StreamHandler",
    },
}
_active_handlers = ["console"]

_log_file = os.environ.get("DJANGO_LOG_FILE")
if _log_file:
    _log_handlers["file"] = {
        "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
        "class": "logging.FileHandler",
        "filename": _log_file,
    }
    _active_handlers.append("file")

LOGGING: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": _log_handlers,
    "loggers": {
        "django": {
            "handlers": _active_handlers,
            "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
            "propagate": True,
        },
        "shopdeck": {
            "handlers": _active_handlers,
            "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO"),
            "propagate": False,
        },
    },
}

# Application definition

INSTALLED_APPS = [
    "admin_interface",
    "colorfield",
    "shopdeckdb.apps.ShopdeckdbConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_extensions",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "shopdeckdb.middleware.ShopMiddleware",
]

ROOT_URLCONF = "shopdeck.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "webtemplates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "shopdeck.wsgi.application"

# Database

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Password validation

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)

STATIC_URL = "static/"
STATIC_ROOT = "_static"
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

# Default primary key field type

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Server URLs (do not include a trailing slash)
SOAP_URL = os.environ.get("SOAP_URL", "ecs.c.shop.nintendowifi.net")
METADATA_API_URL = os.environ.get("METADATA_API_URL", "ninja.ctr.shop.nintendo.net")

# Terms of Service shown on the 3DS eShop
TOS_ESHOP = (
    "ENGLISH\n \n"
    "Welcome to Ghost eShop a 3DS Service \nResurrection ! :D \n \n"
    "Ghost eShop is only available \nfor Nintendo 3DS family systems.\n \n"
    "We're adding content regularly, so don't hesitate to take a look at what's new!\n \n"
    "A Nintendo Network ID is required if you want to download and install content \n"
    "free of charge.\n \n"
    "In order to support us and improve our \nservices, we have opened a page to \n"
    "collect donations. \nhttps://ko-fi.com/ghostland \n \n"
    "Thank you in advance for your support. \n \n"
    "Credit : \n2024 - Ghost eShop team \n(based on the Aftendo code) \n \n"
    "FRANCAIS\n \n"
    "Bienvenue sur Ghost eShop, une \nrésurrection d'un service 3DS ! :D \n \n"
    "Ghost eShop est uniquement disponible pour les consoles de la famille Nintendo 3DS. \n \n"
    "Nous ajoutons régulièrement du \ncontenu, n'hésitez pas à jeter un coup \n"
    "d'oeil aux dernières nouveautés !\n \n"
    "Un identifiant Nintendo Network \nest nécessaire pour télécharger et \n"
    "installer gratuitement du contenu. \n \n"
    "Afin de nous soutenir et d'améliorer nos services, nous avons ouvert une page \n"
    "pour collecter des dons. \nhttps://ko-fi.com/ghostland \n \n"
    "Merci d'avance pour le soutient.\n \n"
    "Credit : \n2024 - Ghost eShop team \n(basé sur le code de Aftendo)"
)

# Maintenance message returned to 3DS eShop clients when IN_MAINTENANCE is enabled
MAINTENANCE_MSG = os.environ.get(
    "MAINTENANCE_MSG",
    "Maintenance is in progress.\nPlease come back later.",
)

# Enable if maintenance is necessary
IN_MAINTENANCE = _env_bool("IN_MAINTENANCE", default=False)

# Name of the web interface
WEBUI_NAME = os.environ.get("WEBUI_NAME", "Ghost eShop")

# Required by the 3DS eShop client
SESSION_COOKIE_NAME = "JSESSIONID"

AUTH_USER_MODEL = "shopdeckdb.User"
