"""WebUI views for browsing titles, managing wishlists, and redeeming cards."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import EmailValidator
from django.db import transaction
from django.db.models import F
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme

from shopdeckdb.models import (
    Client3DS,
    Title,
    User,
    ownedTitle,
    redeemableCard,
    wishlistedTitle,
)

SORT_ORDERINGS: dict[str, str] = {
    "name_asc": "name",
    "name_desc": "-name",
    "date_asc": "date",
    "date_desc": "-date",
}


def _get_linked_ds(request: HttpRequest) -> Client3DS | None:
    """Return the Client3DS linked to the authenticated user, if any."""
    user = request.user
    if isinstance(user, User) and user.is_authenticated:
        return user.linked_ds
    return None


def _count_available_updates(linked_ds: Client3DS | None) -> int:
    """Count owned titles that have a newer catalog version available."""
    if linked_ds is None:
        return 0
    return ownedTitle.objects.filter(
        owner=linked_ds,
        title__version__gt=F("version"),
    ).count()


def index(request: HttpRequest) -> HttpResponse:
    """Render the welcome page for guests or the personalized home dashboard."""
    if not request.user.is_authenticated:
        return render(request, "welcome.html", {"WEBUI_NAME": settings.WEBUI_NAME})
    linked_ds = _get_linked_ds(request)
    updates = _count_available_updates(linked_ds)
    recent = (
        Title.objects.filter(public=True)
        .select_related("region", "publisher")
        .order_by("-date")[:6]
    )
    random_titles = (
        Title.objects.filter(public=True).select_related("region", "publisher").order_by("?")[:3]
    )
    return render(
        request,
        "index.html",
        {
            "title": "Home",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
            "random": random_titles,
            "recent": recent,
        },
    )


def all_titles(request: HttpRequest) -> HttpResponse:
    """Render the full catalog of public titles with optional sorting."""
    sort_option = request.GET.get("sort") or ""
    ordering = SORT_ORDERINGS.get(sort_option, "-date")
    titles = (
        Title.objects.filter(public=True).select_related("region", "publisher").order_by(ordering)
    )
    total_titles = titles.count()
    updates = _count_available_updates(_get_linked_ds(request))
    return render(
        request,
        "all_titles.html",
        {
            "titles": titles,
            "total_titles": total_titles,
            "title": "All Titles",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
        },
    )


def title(request: HttpRequest, tid: int) -> HttpResponse:
    """Render detailed information for a single public title."""
    if not request.user.is_authenticated:
        return HttpResponseRedirect("/login")

    linked_ds = _get_linked_ds(request)
    updates = _count_available_updates(linked_ds)

    try:
        title_obj = (
            Title.objects.select_related("publisher", "platform", "region")
            .prefetch_related("genre")
            .get(id=tid, public=True)
        )
    except ObjectDoesNotExist as exc:
        raise Http404() from exc

    wishlisted = (
        wishlistedTitle.objects.filter(title=title_obj, owner=linked_ds).exists()
        if linked_ds is not None
        else False
    )

    screenshots = [
        url.strip() for url in (title_obj.screenshot_merged_url or "").split("\\") if url.strip()
    ]
    genres_display = ", ".join(g.name for g in title_obj.genre.all())

    return render(
        request,
        "title.html",
        {
            "title": title_obj.name,
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "app": title_obj,
            "genres": genres_display,
            "updates": updates,
            "wishlisted": wishlisted,
            "screenshots": screenshots,
        },
    )


def add_wishlist(request: HttpRequest) -> HttpResponse:
    """Add a public title to the authenticated user's wishlist."""
    raw_id = request.GET.get("id")
    if raw_id is None:
        return HttpResponse("could not parse request", status=400)
    try:
        title_id = int(raw_id)
    except ValueError:
        return HttpResponse("could not parse request", status=400)

    try:
        title_obj = Title.objects.get(id=title_id, public=True)
    except ObjectDoesNotExist as exc:
        raise Http404() from exc

    linked_ds = _get_linked_ds(request)
    if linked_ds is None:
        return HttpResponseRedirect("/login")

    if wishlistedTitle.objects.filter(title=title_obj, owner=linked_ds).exists():
        return HttpResponse("This is already wishlisted; cannot continue! (sorry)", status=400)

    wishlistedTitle.objects.create(title=title_obj, owner=linked_ds)
    return HttpResponseRedirect(f"/title/{title_obj.id}")


def remove_wishlist(request: HttpRequest) -> HttpResponse:
    """Remove a title from the authenticated user's wishlist and redirect safely."""
    raw_id = request.GET.get("id")
    redirect_target = request.GET.get("redirect")
    if raw_id is None or redirect_target is None:
        return HttpResponse("could not parse request", status=400)
    try:
        title_id = int(raw_id)
    except ValueError:
        return HttpResponse("could not parse request", status=400)

    try:
        title_obj = Title.objects.get(id=title_id, public=True)
    except ObjectDoesNotExist as exc:
        raise Http404() from exc

    linked_ds = _get_linked_ds(request)
    if linked_ds is None:
        return HttpResponseRedirect("/login")

    try:
        wishlisted = wishlistedTitle.objects.get(title=title_obj, owner=linked_ds)
    except ObjectDoesNotExist:
        return HttpResponse(
            "This title is not in your wishlist; cannot continue! (sorry)",
            status=400,
        )

    wishlisted.delete()

    if not url_has_allowed_host_and_scheme(
        url=redirect_target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        redirect_target = "/wishlist"
    return HttpResponseRedirect(redirect_target)


def current_balance(request: HttpRequest) -> HttpResponse:
    """Display the authenticated user's current credit balance."""
    updates = _count_available_updates(_get_linked_ds(request))
    return render(
        request,
        "current.html",
        {
            "title": "Current balance",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
        },
    )


def add_balance(request: HttpRequest) -> HttpResponse:
    """Preview or atomically redeem a prepaid credit card in the WebUI."""
    linked_ds = _get_linked_ds(request)
    updates = _count_available_updates(linked_ds)
    base_context = {
        "title": "Error",
        "WEBUI_NAME": settings.WEBUI_NAME,
        "user": request.user,
        "updates": updates,
    }

    card_code = request.GET.get("card")
    if not card_code:
        return render(
            request,
            "_error.html",
            {**base_context, "message": "No code was found."},
        )

    if request.GET.get("go") is None:
        try:
            card = redeemableCard.objects.get(code=card_code)
        except ObjectDoesNotExist:
            return render(
                request,
                "_error.html",
                {
                    **base_context,
                    "message": "This code is invalid. Please recheck it and try again.",
                },
            )
        if card.used:
            return render(
                request,
                "_error.html",
                {**base_context, "message": "This card has already been used."},
            )
        if not card.is_money:
            return render(
                request,
                "_error.html",
                {
                    **base_context,
                    "message": (
                        "This card does not contains money, but an application. Redeem it on a 3DS."
                    ),
                },
            )
        return render(
            request,
            "add.html",
            {
                "title": "Add balance",
                "WEBUI_NAME": settings.WEBUI_NAME,
                "user": request.user,
                "updates": updates,
                "code": card_code,
                "card": card,
            },
        )

    if linked_ds is None:
        return HttpResponseRedirect("/login")

    with transaction.atomic():
        ds = Client3DS.objects.select_for_update().get(pk=linked_ds.pk)
        try:
            card = redeemableCard.objects.select_for_update().get(code=card_code)
        except ObjectDoesNotExist:
            return render(
                request,
                "_error.html",
                {
                    **base_context,
                    "message": "This code is invalid. Please recheck it and try again.",
                },
            )
        if card.used:
            return render(
                request,
                "_error.html",
                {**base_context, "message": "This card has already been used."},
            )
        if not card.is_money:
            return render(
                request,
                "_error.html",
                {
                    **base_context,
                    "message": (
                        "This card does not contains money, but an application. Redeem it on a 3DS."
                    ),
                },
            )
        try:
            amount = int(card.content)
        except ValueError:
            return render(
                request,
                "_error.html",
                {**base_context, "message": "This card has an invalid credit amount."},
            )

        ds.balance += amount
        ds.save(update_fields=["balance"])
        card.used = True
        card.save(update_fields=["used"])
        new_amount = ds.balance

    return render(
        request,
        "success.html",
        {
            "title": "Add balance",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
            "newamount": new_amount,
            "card": card,
        },
    )


def wishlist(request: HttpRequest) -> HttpResponse:
    """Render the authenticated user's wishlisted titles."""
    linked_ds = _get_linked_ds(request)
    wishlisted = (
        wishlistedTitle.objects.filter(owner=linked_ds)
        .select_related("title", "title__publisher", "title__region")
        .order_by("-id")
    )
    updates = _count_available_updates(linked_ds)
    return render(
        request,
        "wishlist.html",
        {
            "title": "Wishlist",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
            "wishlist": wishlisted,
            "wishlistedpage": "yes",
        },
    )


def connect(request: HttpRequest) -> HttpResponse:
    """Authenticate an existing WebUI user."""
    if request.user.is_authenticated:
        return HttpResponseRedirect("/")
    if request.method == "POST":
        username = request.POST.get("username") or ""
        password = request.POST.get("password") or ""
        if not username or not password:
            return render(
                request,
                "login.html",
                {
                    "vh": 100,
                    "title": "Login",
                    "message": "All fields weren't filled.",
                    "WEBUI_NAME": settings.WEBUI_NAME,
                },
            )
        user = authenticate(request, username=username, password=password)
        if user is None:
            return render(
                request,
                "login.html",
                {
                    "vh": 100,
                    "title": "Login",
                    "message": "The username/password is incorrect.",
                    "WEBUI_NAME": settings.WEBUI_NAME,
                },
            )
        login(request, user)
        return HttpResponseRedirect("/")
    return render(
        request,
        "login.html",
        {"vh": 100, "title": "Login", "WEBUI_NAME": settings.WEBUI_NAME},
    )


def disconnect(request: HttpRequest) -> HttpResponse:
    """Log out the current WebUI user and redirect home."""
    if request.user.is_authenticated:
        logout(request)
    return HttpResponseRedirect("/")


def register(request: HttpRequest) -> HttpResponse:
    """Create a new WebUI account linked to a registered Client3DS unique key."""
    if request.user.is_authenticated:
        return HttpResponseRedirect("/")

    base_context = {"vh": 105, "title": "Sign Up", "WEBUI_NAME": settings.WEBUI_NAME}
    if request.method == "POST":
        username = (request.POST.get("username") or "").strip()
        password = request.POST.get("password") or ""
        password_confirm = request.POST.get("passwordconfirm") or ""
        email = (request.POST.get("email") or "").strip()
        ds_key = (request.POST.get("3dskey") or "").strip()

        if not all((username, password, password_confirm, email, ds_key)):
            return render(
                request,
                "signup.html",
                {**base_context, "message": "All fields weren't filled."},
            )
        if password != password_confirm:
            return render(
                request,
                "signup.html",
                {**base_context, "message": "Passwords don't match."},
            )
        try:
            EmailValidator()(value=email)
        except ValidationError:
            return render(
                request,
                "signup.html",
                {**base_context, "message": "Email is not valid."},
            )
        if User.objects.filter(username=username).exists():
            return render(
                request,
                "signup.html",
                {**base_context, "message": "A user with the same username already exists."},
            )

        with transaction.atomic():
            try:
                ds = Client3DS.objects.select_for_update().get(uniquekey=ds_key)
            except ObjectDoesNotExist:
                return render(
                    request,
                    "signup.html",
                    {
                        **base_context,
                        "message": "A 3DS corresponding to your 3DS Key was not found.",
                    },
                )
            if User.objects.filter(linked_ds=ds).exists():
                return render(
                    request,
                    "signup.html",
                    {**base_context, "message": "An account is already linked with this 3DS."},
                )
            user = User.objects.create_user(username, email, password)
            user.linked_ds = ds
            user.save(update_fields=["linked_ds"])
        return HttpResponseRedirect("/login")

    return render(request, "signup.html", base_context)


def downloaded(request: HttpRequest) -> HttpResponse:
    """List downloaded titles and titles with pending updates."""
    linked_ds = _get_linked_ds(request)
    owned = list(
        ownedTitle.objects.filter(owner=linked_ds)
        .select_related("title", "title__publisher", "title__region")
        .order_by("-id")
    )
    updatable = [entry for entry in owned if entry.title.version > entry.version]
    return render(
        request,
        "downloaded.html",
        {
            "title": "Downloaded titles & updates",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": len(updatable),
            "downloaded": owned,
            "titles": updatable,
        },
    )


def search(request: HttpRequest) -> HttpResponse:
    """Search public titles by name, Title ID, or product code."""
    linked_ds = _get_linked_ds(request)
    updates = _count_available_updates(linked_ds)

    if request.method != "GET":
        return HttpResponse(status=405)

    title_name = (request.GET.get("title_name") or "").strip()
    tid = (request.GET.get("tid") or "").strip()
    product_code = (request.GET.get("product_code") or "").strip()

    active_queries = [q for q in (title_name, tid, product_code) if q]
    if not active_queries:
        return render(
            request,
            "search.html",
            {
                "title": "Search",
                "WEBUI_NAME": settings.WEBUI_NAME,
                "user": request.user,
                "updates": updates,
            },
        )
    if len(active_queries) > 1:
        return render(
            request,
            "_error.html",
            {
                "title": "Error",
                "WEBUI_NAME": settings.WEBUI_NAME,
                "user": request.user,
                "updates": updates,
                "message": "Please fill in only one search field.",
            },
        )

    base_qs = Title.objects.filter(public=True).select_related("region", "publisher")
    if title_name:
        searched = base_qs.filter(name__icontains=title_name).order_by("-date")
        query = title_name
    elif tid:
        searched = base_qs.filter(tid__icontains=tid).order_by("-date")
        query = tid
    else:
        searched = base_qs.filter(product_code__icontains=product_code).order_by("-date")
        query = product_code

    return render(
        request,
        "searchresult.html",
        {
            "title": "Search Results",
            "WEBUI_NAME": settings.WEBUI_NAME,
            "user": request.user,
            "updates": updates,
            "query": query,
            "results": searched,
        },
    )


def random_title(request: HttpRequest) -> HttpResponse:
    """Redirect to a random public title."""
    selected = Title.objects.filter(public=True).order_by("?").first()
    if selected is None:
        return HttpResponse("No titles available.")
    return HttpResponseRedirect(f"/title/{selected.id}")


def err404(request: HttpRequest, exception: Exception) -> HttpResponse:
    """Render the custom 404 Not Found page."""
    return render(request, "404.html", status=404)


def err500(request: HttpRequest) -> HttpResponse:
    """Render the custom 500 Internal Server Error page."""
    return render(request, "500.html", status=500)
