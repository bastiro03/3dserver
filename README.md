# 3dserver

A Nintendo 3DS eShop revival server implementing the 3DS SOAP/CDN services, the Ninja e-commerce API, the Samurai catalog/metadata API, and a Django-based WebUI portal.

Originally created by [Ghost Land](https://ghostland.at/) and based on [shopdeck](https://github.com/Aftendo/shopdeck).

## Architecture

The project runs two web applications sharing the same Django ORM database (`shopdeckdb`):

1. **Django Server (`manage.py` / `shopdeck.wsgi:application`)**
   - `/ninja/ws/` (`api`): Nintendo 3DS Ninja e-commerce JSON API (sessions, balances, wishlists, purchases, transactions, votes, prepaid/title code redemption).
   - `/samurai/ws/<region>/` (`metadata`): Nintendo 3DS Samurai catalog JSON API (directories, titles, rankings, search, news, telops, Moflex videos).
   - `/` (`webui`): Browser-based WebUI portal for browsing titles, managing wishlists, viewing updates, and redeeming balance cards.
   - `/admin/`: Django admin interface (themed with `django-admin-interface`).
2. **Flask SOAP & CDN Server (`main:app`)**
   - `/ecs/services/ECommerceSOAP` (`ecs.py`): Account status, balance checks, tax queries, and binary eTicket generation.
   - `/ias/services/IdentityAuthenticationSOAP` (`ias.py`): Console challenge, registration, and unregistration.
   - `/cas/services/CatalogingSOAP` (`cas.py`): Title metadata and DLC item listing.
   - `/ccs/download/<tid>/...` (`cdn.py`): Title metadata (`tmd.bin`) and content (`.app`) downloads from `cdn/`.
   - `/assets/<path>` (`assetcdn.py`): Static asset downloads from `assetcdn/`.
3. **CIA Converter Utility (`CiaMassConvertor/cia-helper.py`)**
   - Extracts `tmd.bin` and `.app` sections from `.cia` archives into `cdn/<TITLE_ID>/` using `pyctr`.

## Requirements

- Python 3.11+
- Runtime dependencies listed in `pyproject.toml` / `requirements.txt`

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For development (linting, type checking, and tests):

```bash
pip install -e ".[dev]"
```

## Configuration

Settings in `shopdeck/settings.py` can be configured through environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev fallback | **Required in production.** Secret signing key for Django. |
| `DJANGO_DEBUG` | `false` | Enable Django debug mode (`true`/`false`). |
| `DJANGO_ALLOWED_HOSTS` | `*` | Comma-separated list of allowed hostnames. |
| `SOAP_URL` | `ecs.c.shop.nintendowifi.net` | Hostname advertised for ECS/IAS/CAS/CCS endpoints (no trailing slash). |
| `METADATA_API_URL` | `ninja.ctr.shop.nintendo.net` | Hostname advertised for Samurai/Ninja metadata endpoints (no trailing slash). |
| `IN_MAINTENANCE` | `false` | Put API and WebUI into maintenance mode (`true`/`false`). |
| `MAINTENANCE_MSG` | default notice | Custom maintenance error message returned to 3DS eShop clients. |
| `WEBUI_NAME` | `Ghost eShop` | Brand name displayed in the WebUI. |
| `DJANGO_LOG_LEVEL` | `INFO` | Log verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `DJANGO_LOG_FILE` | *(unset)* | Optional path to also write logs to a file. |

## Running the Servers

1. Apply database migrations and create an admin superuser:

```bash
python manage.py migrate
python manage.py createsuperuser
```

2. Run the Django API/WebUI server:

```bash
python manage.py runserver 0.0.0.0:8000
```

3. Run the Flask SOAP/CDN server:

```bash
flask --app main run --host 0.0.0.0 --port 5000
```

4. Convert `.cia` titles into `cdn/` files (requires `~/3ds/boot9.bin`):

```bash
python CiaMassConvertor/cia-helper.py path/to/game.cia
```

## Development & Verification

```bash
pytest --cov
ruff check .
ruff format --check .
mypy .
python manage.py check
python manage.py makemigrations --check --dry-run
```
