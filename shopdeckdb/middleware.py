"""General-purpose middleware for the eShop API and WebUI."""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBase,
    HttpResponseRedirect,
    JsonResponse,
)

from shopdeckdb.models import User

_PUBLIC_PATH_PREFIXES = (
    "/ninja",
    "/samurai",
    "/login",
    "/signup",
    "/admin",
    "/static",
)


class ShopMiddleware:
    """Enforce maintenance mode, authentication, and linked 3DS account status."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if settings.IN_MAINTENANCE:
            if request.path.startswith(("/ninja/ws", "/samurai/ws")):
                return JsonResponse(
                    {
                        "error": {
                            "code": "6516",
                            "message": settings.MAINTENANCE_MSG,
                        }
                    },
                    status=400,
                )
            return HttpResponse("Maintenance is in progress. Please come back later.", status=503)

        user = request.user
        is_admin_or_logout = request.path.startswith(("/admin", "/logout"))

        if isinstance(user, User) and user.is_authenticated:
            if not is_admin_or_logout and user.linked_ds is None:
                return HttpResponse(
                    "Your account is misconfigured. Contact an admin. It is not currently usable.",
                    status=403,
                )
            if (
                not is_admin_or_logout
                and user.linked_ds is not None
                and user.linked_ds.is_terminated
            ):
                return HttpResponse("Your account has been terminated.", status=403)
        elif request.path != "/" and not request.path.startswith(_PUBLIC_PATH_PREFIXES):
            return HttpResponseRedirect("/")

        return self.get_response(request)
