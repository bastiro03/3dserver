"""App configuration for shopdeckdb."""

from django.apps import AppConfig


class ShopdeckdbConfig(AppConfig):
    """Django AppConfig for the shared eShop database models."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "shopdeckdb"
