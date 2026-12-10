"""Nintendo 3DS Samurai catalog and metadata API views."""

from __future__ import annotations

import datetime
from typing import Any
from urllib.parse import unquote

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Avg, Count, F, FloatField, Q, QuerySet
from django.db.models.functions import Cast
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from shopdeckdb.models import (
    Title,
    announcement,
    category,
    genre,
    motd,
    movie,
    platform,
    publisher,
    searchCategory,
)

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100
TITLE_RECENT_DAYS = 90
MOVIE_RECENT_DAYS = 7


def _parse_pagination(
    request: HttpRequest,
    default_limit: int = DEFAULT_PAGE_SIZE,
    max_limit: int = MAX_PAGE_SIZE,
) -> tuple[int, int]:
    """Parse and clamp offset/limit query parameters safely."""
    raw_offset = request.GET.get("offset")
    try:
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        offset = 0

    raw_limit = request.GET.get("limit")
    try:
        limit = int(raw_limit) if raw_limit is not None else default_limit
    except ValueError:
        limit = default_limit
    limit = max(1, min(limit, max_limit))
    return offset, limit


def _parse_int_list(raw: str | None) -> list[int] | None:
    """Parse a comma-separated list of integer IDs, or return None if absent."""
    if raw is None or not raw.strip():
        return None
    return [int(part.strip()) for part in raw.split(",") if part.strip()]


def _parse_optional_int(raw: str | None) -> int | None:
    """Parse an optional integer query parameter."""
    if raw is None or not raw.strip():
        return None
    return int(raw.strip())


def _base_title_queryset() -> QuerySet[Title]:
    """Return a Title queryset with common relations prefetched to avoid N+1 queries."""
    return Title.objects.select_related(
        "platform",
        "publisher",
        "parentalControl",
        "region",
        "demo",
    ).prefetch_related("genre")


def _apply_title_filters(qs: QuerySet[Title], request: HttpRequest) -> QuerySet[Title]:
    """Apply optional catalog query filters to a Title queryset."""
    platform_ids = _parse_int_list(request.GET.get("platform[]"))
    if platform_ids is not None:
        qs = qs.filter(platform_id__in=platform_ids)

    genre_ids = _parse_int_list(request.GET.get("genre[]"))
    if genre_ids is not None:
        qs = qs.filter(genre__id__in=genre_ids).distinct()

    publisher_ids = _parse_int_list(request.GET.get("publisher[]"))
    if publisher_ids is not None:
        qs = qs.filter(publisher_id__in=publisher_ids)

    price_min = _parse_optional_int(request.GET.get("price_min"))
    if price_min is not None:
        qs = qs.filter(price__gte=price_min)

    price_max = _parse_optional_int(request.GET.get("price_max"))
    if price_max is not None:
        qs = qs.filter(price__lte=price_max)

    freeword = request.GET.get("freeword")
    if freeword:
        qs = qs.filter(name__icontains=unquote(freeword))

    if request.GET.get("release_date_after"):
        cutoff = datetime.date.today() - datetime.timedelta(days=TITLE_RECENT_DAYS)
        qs = qs.filter(date__gte=cutoff)

    return qs


def _serialize_platform(title_obj: Title) -> dict[str, Any]:
    if not title_obj.platform:
        return {}
    return {
        "name": title_obj.platform.name,
        "id": title_obj.platform.id,
        "device": "CTR",
    }


def _serialize_rating_info(title_obj: Title) -> dict[str, Any]:
    pc = title_obj.parentalControl
    return {
        "rating_system": {
            "name": pc.parental_system_name,
            "id": pc.parental_system_id,
        },
        "rating": {
            "icons": {
                "icon": [
                    {"url": pc.icon_url_normal, "type": "normal"},
                    {"url": pc.icon_url_small, "type": "small"},
                ]
            },
            "name": pc.age_name,
            "age": pc.age_number,
            "id": pc.id,
        },
    }


def _serialize_star_rating(title_obj: Title) -> dict[str, Any]:
    return {
        "score": title_obj.rating_score,
        "votes": title_obj.number_of_votes,
        "star1": title_obj.number_of_star1,
        "star2": title_obj.number_of_star2,
        "star3": title_obj.number_of_star3,
        "star4": title_obj.number_of_star4,
        "star5": title_obj.number_of_star5,
    }


def _serialize_title_summary(title_obj: Title) -> dict[str, Any]:
    """Serialize a Title instance for list/directory/search responses."""
    genres = list(title_obj.genre.all())
    display_genre = " / ".join(g.name for g in genres)
    return {
        "platform": _serialize_platform(title_obj),
        "publisher": {
            "name": title_obj.publisher.publisher_name,
            "id": title_obj.publisher.id,
        },
        "display_genre": display_genre,
        "rating_info": _serialize_rating_info(title_obj),
        "star_rating_info": _serialize_star_rating(title_obj),
        "release_date_on_eshop": str(title_obj.date),
        "retail_sales": False,
        "eshop_sales": not title_obj.is_not_downloadable,
        "demo_available": title_obj.demo is not None,
        "aoc_available": False,
        "in_app_purchase": title_obj.in_app_purchase,
        "release_date_on_original": str(title_obj.date),
        "name": f"• {title_obj.region.initial} • \n{title_obj.name}",
        "id": title_obj.id,
        "product_code": title_obj.product_code,
        "icon_url": title_obj.icon_url,
        "banner_url": title_obj.banner_url,
        "new": title_obj.new,
    }


def _serialize_movie_data(movie_obj: movie) -> dict[str, Any]:
    """Serialize a movie instance to its Samurai JSON representation."""
    dimension = "3d" if movie_obj.is_3d else "2d"
    return {
        "name": movie_obj.name,
        "banner_url": movie_obj.banner_url,
        "thumbnail_url": movie_obj.thumbnail_url,
        "files": {
            "file": [
                {
                    "format": "moflex",
                    "movie_url": movie_obj.moflex_url,
                    "width": 400,
                    "height": 200,
                    "dimension": dimension,
                    "play_time_sec": movie_obj.time_in_sec,
                }
            ]
        },
        "id": movie_obj.id,
        "new": movie_obj.new,
    }


def _append_movies(
    items: list[dict[str, Any]],
    movies_qs: QuerySet[movie],
    max_items: int,
) -> None:
    """Append movie entries to a content list up to max_items total entries."""
    remaining = max(0, max_items - len(items))
    if remaining == 0:
        return
    for movie_obj in movies_qs[:remaining]:
        items.append({"movie": _serialize_movie_data(movie_obj), "index": len(items)})


@csrf_exempt
def news(request: HttpRequest, region: str) -> JsonResponse:
    """Return eShop news announcements ordered newest first."""
    allnews = []
    for ann in announcement.objects.all().order_by("-date"):
        description = ann.content.replace("\\n", "\n")
        if ann.is_banner:
            description = f"(banner:1){description}"
        result: dict[str, Any] = {
            "headline": ann.title,
            "description": description,
            "date": int(ann.date.timestamp()),
            "id": ann.id,
        }
        if ann.is_banner:
            result["images"] = {
                "image": [
                    {
                        "index": 1,
                        "type": "banner",
                        "url": ann.banner_url,
                        "height": 126,
                        "width": 300,
                    }
                ]
            }
        allnews.append(result)
    return JsonResponse({"news": {"news_entry": allnews, "length": len(allnews)}})


@csrf_exempt
def telops(request: HttpRequest, region: str) -> JsonResponse:
    """Return top-screen scrolling ticker messages ordered by configured order."""
    allmotds = list(motd.objects.order_by("order").values_list("content", flat=True))
    return JsonResponse({"telops": {"telop": allmotds, "length": len(allmotds)}})


@csrf_exempt
def languages(request: HttpRequest, region: str) -> JsonResponse:
    """Return language metadata for the requested ISO code."""
    lang = request.GET.get("lang")
    if lang is None:
        return JsonResponse({"error": True})
    return JsonResponse({"languages": {"language": [{"iso_code": lang, "name": "Unknown"}]}})


@csrf_exempt
def eshop_message(request: HttpRequest, region: str) -> JsonResponse:
    """Return the eShop Terms of Service / welcome message."""
    return JsonResponse({"text": {"type": "html", "body": settings.TOS_ESHOP}})


@csrf_exempt
def directories(request: HttpRequest, region: str) -> JsonResponse:
    """Return all top-level eShop directories/categories."""
    alldirectories = [
        {
            "name": directory_obj.name,
            "icon_url": directory_obj.icon_url,
            "icon_width": 128,
            "icon_height": 96,
            "banner_url": directory_obj.banner_url,
            "index": directory_obj.index,
            "id": directory_obj.id,
            "type": "search",
            "standard": directory_obj.standard,
            "new": directory_obj.new,
        }
        for directory_obj in category.objects.all().order_by("order")
    ]
    return JsonResponse(
        {
            "directories": {
                "directory": alldirectories,
                "length": len(alldirectories),
                "catalog_id": 1,
            }
        }
    )


@csrf_exempt
def directory(request: HttpRequest, region: str, cid: int) -> JsonResponse:
    """Return paginated titles (and optionally movies) inside a directory category."""
    try:
        cat = category.objects.get(id=cid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})

    offset, limit = _parse_pagination(request)
    has_filters = any(
        request.GET.get(param) is not None
        for param in ("platform[]", "genre[]", "publisher[]", "price_max", "price_min")
    )

    qs = _base_title_queryset().filter(category=cat, public=True)
    if has_filters:
        try:
            qs = _apply_title_filters(qs, request)
        except ValueError:
            return JsonResponse({"error": True}, status=400)

    qs = qs.order_by("-date")
    total = qs.count()
    page_titles = list(qs[offset : offset + limit])

    contents_list: list[dict[str, Any]] = [
        {"title": _serialize_title_summary(title_obj), "index": idx}
        for idx, title_obj in enumerate(page_titles)
    ]

    if not has_filters:
        movies_qs = movie.objects.filter(category=cat).order_by("-date")
        total += movies_qs.count()
        _append_movies(contents_list, movies_qs, max_items=limit)

    return JsonResponse(
        {
            "directory": {
                "name": cat.name,
                "icon_url": cat.icon_url,
                "icon_width": 128,
                "icon_height": 96,
                "banner_url": cat.banner_url,
                "contents": {
                    "content": contents_list,
                    "length": len(contents_list),
                    "offset": offset,
                    "total": total,
                },
                "id": cat.id,
                "type": "search",
                "component": "title",
            }
        }
    )


@csrf_exempt
def title(request: HttpRequest, region: str, tid: int) -> JsonResponse:
    """Return detailed metadata for a single public title."""
    try:
        title_obj = (
            Title.objects.select_related(
                "platform",
                "publisher",
                "parentalControl",
                "region",
                "webSite",
                "demo",
            )
            .prefetch_related(
                "genre",
                "language",
                "feature",
                "keyword",
                "descriptor",
            )
            .get(id=tid, public=True)
        )
    except ObjectDoesNotExist:
        return JsonResponse({"error": {"code": "5668", "message": "Title does not exist."}})

    description_body = (title_obj.desc or "").replace("\n", "\n<br>")
    is_downloadable = not title_obj.is_not_downloadable
    has_demo = title_obj.demo is not None

    thumbnails = [
        {"url": url.strip(), "height": 112, "width": 112, "type": "small"}
        for url in (title_obj.thumbnail_url or "").split(r" \ ")
        if url.strip()
    ]

    upper_urls = [
        url.strip() for url in (title_obj.screenshot_upper_url or "").split(r" \ ") if url.strip()
    ]
    lower_urls = [
        url.strip() for url in (title_obj.screenshot_lower_url or "").split(r" \ ") if url.strip()
    ]
    screenshots = [
        {
            "image_url": [
                {"value": upper, "type": "upper"},
                {"value": lower, "type": "lower"},
            ]
        }
        for upper, lower in zip(upper_urls, lower_urls, strict=False)
    ]

    genres = list(title_obj.genre.all())
    genres_data = [{"name": g.name, "id": g.id} for g in genres]
    display_genre = " / ".join(g.name for g in genres)
    languages_data = [
        {"iso_code": lang.iso_code, "name": lang.name} for lang in title_obj.language.all()
    ]
    features_data = [{"id": feat.id, "name": feat.name} for feat in title_obj.feature.all()]
    keywords_data = [kw.name for kw in title_obj.keyword.all()]
    descriptors_data = [{"name": desc.name} for desc in title_obj.descriptor.all()]

    rating_info = _serialize_rating_info(title_obj)
    rating_info["descriptor"] = {
        "descriptor": descriptors_data,
        "length": len(descriptors_data),
    }

    title_payload: dict[str, Any] = {
        "formal_name": title_obj.name,
        "description": (
            f"{description_body}\n\n\n"
            "Other Informations:\n"
            f"Region: {title_obj.region.region}\n"
            f"Title ID: {title_obj.tid}\n"
            f"Product Code: {title_obj.product_code}\n"
            f"Version: {title_obj.version}\n"
            f"ID: {title_obj.id}"
        ),
        "disclaimer": title_obj.disclaimer,
        "genres": {"genre": genres_data, "length": len(genres_data)},
        "languages": {"language": languages_data, "length": len(languages_data)},
        "number_of_players": title_obj.number_of_players,
        "web_sites": {
            "web_site": [
                {
                    "name": title_obj.webSite.webSite_name,
                    "url": title_obj.webSite.url,
                    "official": title_obj.webSite.official,
                }
            ],
            "length": 1,
        },
        "copyright": {"text": title_obj.copyright},
        "keywords": {"keyword": keywords_data},
        "features": {"feature": features_data, "length": len(features_data)},
        "ticket_available": title_obj.ticket_available,
        "title_size": title_obj.size,
        "download_code_sales": False,
        "download_card_sales": {"available": False},
        "name": f"• {title_obj.region.initial} • \n{title_obj.name}",
        "thumbnails": {"thumbnail": thumbnails},
        "id": title_obj.id,
        "platform": _serialize_platform(title_obj),
        "publisher": {
            "name": title_obj.publisher.publisher_name,
            "id": title_obj.publisher.id,
        },
        "product_code": title_obj.product_code,
        "icon_url": title_obj.icon_url,
        "banner_url": title_obj.banner_url,
        "display_genre": display_genre,
        "preference": {
            "target_player": {
                "everyone": title_obj.target_player_everyone,
                "gamers": title_obj.target_player_gamers,
            },
            "play_style": {
                "casual": title_obj.play_style_casual,
                "intense": title_obj.play_style_intense,
            },
        },
        "rating_info": rating_info,
        "star_rating_info": _serialize_star_rating(title_obj),
        "release_date_on_eshop": str(title_obj.date),
        "retail_sales": False,
        "eshop_sales": is_downloadable,
        "web_sales": is_downloadable,
        "demo_available": has_demo,
        "aoc_available": False,
        "in_app_purchase": title_obj.in_app_purchase,
        "top_image": {"type": "screenshot", "url": title_obj.top_image_url},
        "new": title_obj.new,
        "public": title_obj.public,
        "screenshots": {"screenshot": screenshots},
    }

    if title_obj.demo is not None:
        title_payload["demo_titles"] = {
            "demo_title": [
                {
                    "name": title_obj.demo.name,
                    "id": title_obj.demo.id,
                    "icon_url": title_obj.demo.icon_url,
                }
            ]
        }

    return JsonResponse({"title": title_payload})


@csrf_exempt
def agreement_send_info(request: HttpRequest, region: str) -> JsonResponse:
    """Return telemetry opt-in agreement warning text."""
    return JsonResponse(
        {
            "text": {
                "type": "html",
                "body": (
                    "This is useless shit that could break your\n"
                    "access to Ghost eShop! in the future\ndon't accept plz"
                ),
            }
        }
    )


@csrf_exempt
def searchcategory(request: HttpRequest, region: str) -> JsonResponse:
    """Return configured search category presets."""
    categories = [
        {
            "name": cat.name,
            "params": {"param": [{"key": "platform[]", "value": cat.platform_list}]},
            "id": cat.id,
        }
        for cat in searchCategory.objects.all().order_by("-id")
    ]
    return JsonResponse(
        {
            "search_categories": {
                "search_category_group": [
                    {"name": "Search categories", "search_category": categories}
                ]
            }
        }
    )


@csrf_exempt
def genres(request: HttpRequest, region: str) -> JsonResponse:
    """Return all software genres."""
    genre_list = [{"name": g.name, "id": g.id} for g in genre.objects.all().order_by("-id")]
    return JsonResponse({"genres": {"genre": genre_list}})


@csrf_exempt
def publishers(request: HttpRequest, region: str) -> JsonResponse:
    """Return all software publishers."""
    publisher_list = [
        {"name": p.publisher_name, "id": p.id} for p in publisher.objects.all().order_by("-id")
    ]
    return JsonResponse({"publishers": {"publisher": publisher_list}})


@csrf_exempt
def contents(request: HttpRequest, region: str) -> JsonResponse:
    """Search public titles and movies by freeword query."""
    search_term = unquote(request.GET.get("freeword", ""))
    offset, limit = _parse_pagination(request)

    titles_qs = (
        _base_title_queryset().filter(name__icontains=search_term, public=True).order_by("-date")
    )
    total = titles_qs.count()
    page_titles = list(titles_qs[offset : offset + limit])

    results: list[dict[str, Any]] = [
        {"title": _serialize_title_summary(title_obj), "index": idx}
        for idx, title_obj in enumerate(page_titles)
    ]

    movies_qs = movie.objects.filter(name__icontains=search_term).order_by("-date")
    total += movies_qs.count()
    _append_movies(results, movies_qs, max_items=limit)

    return JsonResponse(
        {
            "contents": {
                "content": results,
                "length": len(results),
                "offset": offset,
                "total": total,
            }
        }
    )


@csrf_exempt
def titles(request: HttpRequest, region: str) -> JsonResponse:
    """List or filter eShop titles (and matching movies when unfiltered)."""
    offset, limit = _parse_pagination(request)

    raw_title_ids = request.GET.get("title[]")
    if raw_title_ids is not None:
        try:
            title_ids = _parse_int_list(raw_title_ids) or []
        except ValueError:
            return JsonResponse({"error": True}, status=400)
        qs = _base_title_queryset().filter(id__in=title_ids)
        if request.GET.get("release_date_after"):
            cutoff = datetime.date.today() - datetime.timedelta(days=TITLE_RECENT_DAYS)
            qs = qs.filter(date__gte=cutoff)
        total = qs.count()
        page_titles = list(qs)
        include_movies = False
    else:
        has_title_filters = any(
            request.GET.get(param) is not None
            for param in ("platform[]", "genre[]", "publisher[]", "price_max", "price_min")
        )
        qs = _base_title_queryset().filter(public=True)
        try:
            qs = _apply_title_filters(qs, request)
        except ValueError:
            return JsonResponse({"error": True}, status=400)
        qs = qs.order_by("-date")
        total = qs.count()
        page_titles = list(qs[offset : offset + limit])
        include_movies = not has_title_filters and request.GET.get("release_date_after") is None

    results: list[dict[str, Any]] = [
        {"title": _serialize_title_summary(title_obj), "index": idx}
        for idx, title_obj in enumerate(page_titles)
    ]

    if include_movies:
        freeword = request.GET.get("freeword")
        if freeword:
            movies_qs = movie.objects.filter(name__icontains=unquote(freeword)).order_by("-date")
        else:
            movies_qs = movie.objects.all().order_by("-date")
        total += movies_qs.count()
        _append_movies(results, movies_qs, max_items=limit)

    return JsonResponse(
        {
            "contents": {
                "content": results,
                "length": len(results),
                "offset": offset,
                "total": total,
            }
        }
    )


@csrf_exempt
def viewmovie(request: HttpRequest, region: str, mid: int) -> JsonResponse:
    """Return metadata for a single Moflex video."""
    try:
        movie_obj = movie.objects.get(id=mid)
    except ObjectDoesNotExist:
        return JsonResponse({"error": True})
    return JsonResponse({"movie": _serialize_movie_data(movie_obj)})


@csrf_exempt
def movies_content(request: HttpRequest, region: str) -> JsonResponse:
    """Return paginated Moflex videos, optionally filtered to the last 7 days."""
    offset, limit = _parse_pagination(request)
    movies_qs = movie.objects.all()
    if request.GET.get("release_date_after"):
        cutoff = datetime.date.today() - datetime.timedelta(days=MOVIE_RECENT_DAYS)
        movies_qs = movies_qs.filter(date__gte=cutoff)
    movies_qs = movies_qs.order_by("-date")
    total = movies_qs.count()
    page_movies = list(movies_qs[offset : offset + limit])

    all_movies = [
        {"movie": _serialize_movie_data(movie_obj), "index": idx}
        for idx, movie_obj in enumerate(page_movies)
    ]
    return JsonResponse(
        {
            "contents": {
                "content": all_movies,
                "length": len(all_movies),
                "offset": offset,
                "total": total,
            }
        }
    )


@csrf_exempt
def rankings(request: HttpRequest, region: str) -> JsonResponse:
    """Return available ranking categories filtered by platform."""
    pf = [{"name": p.name, "id": p.id} for p in platform.objects.all().order_by("-id")]
    if not pf:
        res: dict[str, Any] = {"rankings": {"ranking": []}, "length": 0}
    else:
        res = {
            "rankings": {
                "ranking": [
                    {
                        "name": "All software",
                        "filters": {"filter": pf},
                        "type": "title",
                        "id": 1,
                    }
                ]
            },
            "length": 1,
        }
    return JsonResponse(res)


@csrf_exempt
def ranking(request: HttpRequest, region: str, rid: int) -> JsonResponse:
    """Return public titles ranked by average user vote score and total votes."""
    offset, limit = _parse_pagination(request)
    titles_qs = (
        _base_title_queryset()
        .filter(public=True)
        .annotate(
            total_votes=Count("vote"),
            avg_score=Avg(Cast("vote__q3", output_field=FloatField())),
            star1_count=Count("vote", filter=Q(vote__q3="1")),
            star2_count=Count("vote", filter=Q(vote__q3="2")),
            star3_count=Count("vote", filter=Q(vote__q3="3")),
            star4_count=Count("vote", filter=Q(vote__q3="4")),
            star5_count=Count("vote", filter=Q(vote__q3="5")),
        )
        .order_by(F("avg_score").desc(nulls_last=True), "-total_votes", "-id")
    )
    total = titles_qs.count()
    page_titles = list(titles_qs[offset : offset + limit])

    ranking_list: list[dict[str, Any]] = []
    for idx, title_obj in enumerate(page_titles, start=offset + 1):
        avg_val = getattr(title_obj, "avg_score", None)
        total_votes = int(getattr(title_obj, "total_votes", 0) or 0)
        title_payload = _serialize_title_summary(title_obj)
        title_payload["star_rating_info"] = {
            "score": f"{float(avg_val):.2f}" if avg_val is not None else "0.00",
            "votes": total_votes,
            "star1": int(getattr(title_obj, "star1_count", 0) or 0),
            "star2": int(getattr(title_obj, "star2_count", 0) or 0),
            "star3": int(getattr(title_obj, "star3_count", 0) or 0),
            "star4": int(getattr(title_obj, "star4_count", 0) or 0),
            "star5": int(getattr(title_obj, "star5_count", 0) or 0),
        }
        ranking_list.append({"title": title_payload, "index": idx})

    return JsonResponse(
        {
            "ranking": {
                "name": "All Software",
                "contents": {
                    "content": ranking_list,
                    "length": len(ranking_list),
                    "offset": offset,
                    "total": total,
                },
                "id": rid,
                "type": "title",
            }
        }
    )
