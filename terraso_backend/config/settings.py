# Copyright © 2021-2023 Technology Matters
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see https://www.gnu.org/licenses/.
import base64
import logging
import os
import re
import sys
from typing import TypedDict

import django
import sentry_sdk
import structlog
from dj_database_url import parse as parse_db_url
from django.utils.encoding import force_str
from django.utils.translation import gettext_lazy as _
from django.views.debug import SafeExceptionReporterFilter
from prettyconf import config
from prettyconf.casts import Boolean
from sentry_sdk.integrations.logging import LoggingIntegration

# Monkey patching force_text function to make the application work with Django
# 4.0. This is necessary until graphene-django fully supports the new Django
# version. This will probably be necessary until the following PR be merged.
# https://github.com/graphql-python/graphene-django/pull/1275
django.utils.encoding.force_text = force_str

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_DIR = os.path.dirname(os.path.abspath(BASE_DIR))

ENV = config("ENV", default="development")

DEBUG = config("DEBUG", default=False, cast=config.boolean)
if ENV != "development":
    DEBUG = False


# Extend Django's default hidden_settings to also redact DATABASE_URL (which contains
# passwords) in error pages. Uses subclass + DEFAULT_EXCEPTION_REPORTER_FILTER per
# https://docs.djangoproject.com/en/6.0/howto/error-reporting/#custom-error-reports
class TerrasoExceptionReporterFilter(SafeExceptionReporterFilter):
    hidden_settings = re.compile(
        SafeExceptionReporterFilter.hidden_settings.pattern + r"|DATABASE_URL|DATABASES",
        re.IGNORECASE,
    )


DEFAULT_EXCEPTION_REPORTER_FILTER = "config.settings.TerrasoExceptionReporterFilter"

ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="*", cast=config.list)
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS", default="https://*.terraso.org", cast=config.list
)

SECRET_KEY = config("SECRET_KEY")

SILENCED_SYSTEM_CHECKS = ["auth.W004"]


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.sitemaps",
    "oauth2_provider",
    "corsheaders",
    "graphene_django",
    "rules",
    "storages",
    "safedelete",
    "apps.core",
    "apps.graphql",
    "apps.auth",
    "apps.shared_data",
    "apps.story_map",
    "apps.notifications",
    "apps.project_management",
    "apps.e2e_tests",
    "apps.soil_id",
    "apps.collaboration",
    "apps.export",
]

# Used for sitemap generation.
# See https://docs.djangoproject.com/en/4.2/ref/contrib/sites/
SITE_ID = 1

if DEBUG:
    INSTALLED_APPS += [
        "naomi",
    ]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.auth.middleware.JWTAuthenticationMiddleware",
    "apps.auth.middleware.OAuthAuthorizeState",
    "django_structlog.middlewares.RequestMiddleware",
    "django.middleware.locale.LocaleMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "DIRS": [
            os.path.join(BASE_DIR, "custom_templates"),
            os.path.join(BASE_DIR, "apps", "notifications", "templates"),
            os.path.join(BASE_DIR, "apps", "story_map", "templates"),
        ],
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.restore_allowed",
            ],
        },
    },
]

LOCALE_PATHS = (os.path.join(BASE_DIR, "locale"),)

WSGI_APPLICATION = "config.wsgi.application"

default_dburl = "sqlite:///" + os.path.join(BASE_DIR, "db.sqlite3")
_primary_db_url = config("DATABASE_URL", default=default_dburl)
SOIL_ID_DATABASE_URL = config("SOIL_ID_DATABASE_URL", default=_primary_db_url)

DATABASES = {
    "default": {
        **parse_db_url(_primary_db_url),
        "CONN_MAX_AGE": int(config("CONN_MAX_AGE", default="600")),
        "CONN_HEALTH_CHECKS": True,
    },
}
del _primary_db_url

AUTHENTICATION_BACKENDS = (
    "rules.permissions.ObjectPermissionBackend",
    "django.contrib.auth.backends.ModelBackend",
)

SAFE_DELETE_FIELD_NAME = "deleted_at"

AUTH_USER_MODEL = "core.User"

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

OAUTH2_PROVIDER = {
    "OIDC_ENABLED": True,
    "SCOPES": {
        "email": "User's email scope",
        "openid": "OpenID Connect scope",
        "profile": "User's information scope",
    },
    "OAUTH2_VALIDATOR_CLASS": "apps.auth.provider.oauth_validator.TerrasoOAuth2Validator",
    "OIDC_RSA_PRIVATE_KEY": config("OAUTH_OIDC_KEY", default="").replace("\\n", "\n"),
    # for some reason I cannot figure out, the .well-known/openid-configuration
    # endpoints always use http:// schema
    # easiest way to force https:// is to provide this explicitly
    "OIDC_ISS_ENDPOINT": config("OIDC_ISS_ENDPOINT", default="https://api.terraso.org/oauth/"),
    "PKCE_REQUIRED": False,
    "REQUEST_APPROVAL_PROMPT": "auto",
}

LANGUAGE_CODE = "en-us"
DEFAULT_LANGUAGE_CODE = LANGUAGE_CODE
LANGUAGES = [
    ("es", _("settings.language.es")),
    ("en", _("settings.language.en")),
]

TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

MEDIA_URL = "/media/"
STATIC_URL = "/static/"

EMAIL_FROM_NAME = config("EMAIL_FROM_NAME", default="Terraso")
EMAIL_FROM_ADDRESS = config("EMAIL_FROM_ADDRESS", default="info@terraso.org")

# don't allow "new" as a name, as the view route conflicts with the create route
DISALLOWED_NAMES_LIST = ["new"]

if DEBUG:
    STATIC_ROOT = "staticfiles"
else:
    CDN_STATIC_DOMAIN = config("CDN_STATIC_DOMAIN")
    AWS_S3_CUSTOM_DOMAIN = CDN_STATIC_DOMAIN
    AWS_STORAGE_BUCKET_NAME = config("CDN_STATIC_S3_BUCKET", default=CDN_STATIC_DOMAIN)
    STATIC_URL = f"https://{CDN_STATIC_DOMAIN}/"
    STORAGES = {"staticfiles": {"BACKEND": "storages.backends.s3boto3.S3StaticStorage"}}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json_formatter": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
        },
        "plain_console": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.dev.ConsoleRenderer(sort_keys=False),
        },
    },
    "filters": {
        "healthcheck_filter": {
            "()": "config.logging_filters.HealthCheckFilter",
        },
        "sensitive_qs_filter": {
            "()": "config.logging_filters.SensitiveQueryParamFilter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": config("LOGS_FORMATTER", default="json_formatter"),
            "filters": ["healthcheck_filter", "sensitive_qs_filter"],
        },
    },
    "loggers": {
        "": {
            "handlers": ["console"],
            "level": "INFO",
        },
        "django": {
            "handlers": ["console"],
            "level": "ERROR",
        },
    },
}

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

# See env.sample for description of the log levels
GRAPHQL_LOG_LEVEL = config("GRAPHQL_LOG_LEVEL", default="names")

GRAPHENE = {
    "SCHEMA": "apps.graphql.schema.schema.schema",
    "TESTING_ENDPOINT": "/graphql/",
    "RELAY_CONNECTION_MAX_LIMIT": config("RELAY_CONNECTION_MAX_LIMIT", default=1000),
}

WEB_CLIENT_DOMAIN = config("WEB_CLIENT_DOMAIN", default="")
WEB_CLIENT_PORT = config("WEB_CLIENT_PORT", default=443)
WEB_CLIENT_PROTOCOL = config("WEB_CLIENT_PROTOCOL", default="https")

WEB_CLIENT_URL = f"{WEB_CLIENT_PROTOCOL}://{WEB_CLIENT_DOMAIN}"
if WEB_CLIENT_PORT != 443:
    WEB_CLIENT_URL = f"{WEB_CLIENT_URL}:{WEB_CLIENT_PORT}"

LOGIN_URL = f"{WEB_CLIENT_URL}/account"
AUTH_COOKIE_DOMAIN = config("AUTH_COOKIE_DOMAIN", default="")
CORS_ORIGIN_WHITELIST = config("CORS_ORIGIN_WHITELIST", default=[], cast=config.list)
CORS_ALLOWED_ORIGIN_REGEXES = config("CORS_ALLOWED_ORIGIN_REGEXES", default=[], cast=config.list)

API_ENDPOINT = config("API_ENDPOINT", default="")

AIRTABLE_API_KEY = config("AIRTABLE_API_KEY", default="")

GOOGLE_CLIENT_ID = config("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = config("GOOGLE_CLIENT_SECRET", default="")

APPLE_KEY_ID = config("APPLE_KEY_ID", default="")
APPLE_TEAM_ID = config("APPLE_TEAM_ID", default="")
APPLE_PRIVATE_KEY = config("APPLE_PRIVATE_KEY", default="").replace("\\n", "\n")
APPLE_CLIENT_ID = config("APPLE_CLIENT_ID", default="")

MICROSOFT_CLIENT_ID = config("MICROSOFT_CLIENT_ID", default="")
MICROSOFT_CLIENT_SECRET = config("MICROSOFT_CLIENT_SECRET", default="")
MICROSOFT_PRIVATE_KEY = config("MICROSOFT_PRIVATE_KEY", default="").strip()
MICROSOFT_CERTIFICATE_THUMBPRINT = base64.b64encode(
    bytes.fromhex(config("MICROSOFT_CERTIFICATE_THUMBPRINT", default="").strip())
).decode("utf-8")

JWT_SECRET = config("JWT_SECRET")
JWT_ALGORITHM = config("JWT_ALGORITHM", default="HS512")
JWT_ACCESS_EXP_DELTA_SECONDS = config(
    "JWT_ACCESS_EXP_DELTA_SECONDS", default="360", cast=config.eval
)
JWT_REFRESH_EXP_DELTA_SECONDS = config(
    "JWT_REFRESH_EXP_DELTA_SECONDS", default="3600", cast=config.eval
)
JWT_ISS = config("JWT_ISS", default="https://terraso.org")

# Shared with mobile-client's E2E runner to create throwaway test users; see docs/e2e_test_users.md.
E2E_FACTORY_SECRET = config("E2E_FACTORY_SECRET", default="")

# PostHog product analytics (server-side event capture). Disabled by default;
# fully a no-op unless POSTHOG_ENABLED is true AND POSTHOG_API_KEY is set, so
# dev/test/CI never emit. Uses the same project key as the mobile client so
# events merge onto one person/project. See apps/core/analytics.py and docs/posthog.md.
POSTHOG_API_KEY = config("POSTHOG_API_KEY", default="")
POSTHOG_HOST = config("POSTHOG_HOST", default="https://us.i.posthog.com")
POSTHOG_ENABLED = config("POSTHOG_ENABLED", default=False, cast=config.boolean)

# Mapbox token for the server-side Terrain-RGB point-elevation lookup used by the
# soil-ID ranking fallback (apps/soil_id/elevation.py). This is unrelated to the
# Mapbox visualization tilesets removed in #2069 — it's the Terrain-RGB DEM, kept
# as a distinct dependency. Empty by default -> the fallback is skipped, so
# dev/test/CI without a token degrade gracefully.
MAPBOX_ACCESS_TOKEN = config("MAPBOX_ACCESS_TOKEN", default="")

PROFILE_IMAGES_S3_BUCKET = config("PROFILE_IMAGES_S3_BUCKET", default="")
# Profile images are the one media type served to clients as a permanent,
# UNSIGNED public URL (GraphQL returns the stored string verbatim), so the
# host must be publicly reachable:
#   • prod/staging -> PROFILE_IMAGES_BASE_URL is the CDN host (images.terraso.org)
#   • local silo   -> no CDN; serve straight from the path-style S3 endpoint
#                     (<endpoint>/<bucket>). The silo bucket must allow anonymous
#                     download for this to load (see docker-compose.s3.yml).
_profile_images_base_url = config("PROFILE_IMAGES_BASE_URL", default="")
if _profile_images_base_url:
    PROFILE_IMAGES_BASE_URL = f"https://{_profile_images_base_url}"
elif config("AWS_S3_ENDPOINT_URL", default=None):
    PROFILE_IMAGES_BASE_URL = f"{config('AWS_S3_ENDPOINT_URL')}/{PROFILE_IMAGES_S3_BUCKET}"
else:
    PROFILE_IMAGES_BASE_URL = f"https://{PROFILE_IMAGES_S3_BUCKET}"

DATA_ENTRY_FILE_S3_BUCKET = config("DATA_ENTRY_FILE_S3_BUCKET", default="")
DATA_ENTRY_FILE_BASE_URL = (
    f"https://{config('DATA_ENTRY_FILE_BASE_URL', default=DATA_ENTRY_FILE_S3_BUCKET)}"
)

# If types defined as None, then types are guessed from the file extension

DATA_ENTRY_DOCUMENT_TYPES = {
    ".doc": None,
    ".docx": None,
    ".pdf": None,
    ".ppt": None,
    ".pptx": None,
}

DATA_ENTRY_SPREADSHEET_TYPES = {
    ".csv": ["text/plain", "text/csv", "application/csv"],
    ".xls": None,
    ".xlsx": None,
}

DATA_ENTRY_GIS_TYPES = {
    ".geojson": ["text/plain", "application/json", "application/geo+json"],
    ".json": ["text/plain", "application/json", "application/geo+json"],
    ".gpx": ["text/plain", "text/xml", "application/xml", "application/gpx+xml"],
    ".kml": ["text/plain", "text/xml", "application/xml", "application/vnd.google-earth.kml+xml"],
    ".kmz": ["application/zip", "application/vnd.google-earth.kmz"],
    ".zip": ["application/zip"],
}

DATA_ENTRY_MEDIA_TYPES = {
    ".jpg": ["image/jpeg"],
    ".jpeg": ["image/jpeg"],
    ".png": ["image/png"],
}

DATA_ENTRY_ACCEPTED_TYPES = (
    DATA_ENTRY_DOCUMENT_TYPES
    | DATA_ENTRY_SPREADSHEET_TYPES
    | DATA_ENTRY_GIS_TYPES
    | DATA_ENTRY_MEDIA_TYPES
)
DATA_ENTRY_ACCEPTED_EXTENSIONS = list(DATA_ENTRY_ACCEPTED_TYPES.keys())

DB_BACKUP_S3_BUCKET = config("DB_BACKUP_S3_BUCKET", default="")

# DB Restore config
ALLOW_RESTORE_FROM_BACKUP = config("ALLOW_RESTORE_FROM_BACKUP", default="false").lower() == "true"
DB_RESTORE_CONFIG_FILE = config("DB_RESTORE_CONFIG_FILE", default="")
# Render service ID
DB_RESTORE_SOURCE_ID = config("DB_RESTORE_SOURCE_ID", default="")
DB_RESTORE_SOURCE_HOST = config("DB_RESTORE_SOURCE_HOST", default="")
DB_RESTORE_DEST_HOST = config("DB_RESTORE_DEST_HOST", default="")

# Export system configuration
EXPORT_PAGE_SIZE = config("EXPORT_PAGE_SIZE", default=50, cast=int)

AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY", default="")
AWS_S3_REGION_NAME = config("AWS_S3_REGION_NAME", default="us-east-2")

# Local S3 (MinIO/silo) support. Empty/None in production so boto3 targets real
# AWS S3; a developer sets this in their local .env (e.g. http://<LAN-IP>:9000)
# to point all S3 storage at a local, S3-compatible server. django-storages
# passes this straight to boto3 as endpoint_url. See docs/local_s3_plan.md.
AWS_S3_ENDPOINT_URL = config("AWS_S3_ENDPOINT_URL", default=None)

# Set to "virtual" to force boto3 to use a consistent host for
# both signature computation and URL generation. Without this, the endpoint
# auto-resolution in generate_presigned_url can derive different hosts for
# signing vs. the actual request, causing SignatureDoesNotMatch errors.
#
# New account-private bucket names (no dots) should set this to "virtual".
# Legacy bucket names with dots (e.g. files.staging.terraso.net) MUST NOT
# use "virtual" because S3 SSL certificates don't cover bucket names with
# dots in virtual-hosted style; leave this empty so boto3 auto-detects.
#
# See https://github.com/jschneier/django-storages/issues/782 for further
# possible configuration scenarios.
if config("AWS_S3_ADDRESSING_STYLE", default="") != "":
    AWS_S3_ADDRESSING_STYLE = config("AWS_S3_ADDRESSING_STYLE")

if DEBUG:
    EMAIL_BACKEND = "naomi.mail.backends.naomi.NaomiBackend"
    EMAIL_FILE_PATH = "/app/email_preview"
else:
    EMAIL_BACKEND = "django_ses.SESBackend"

AWS_SES_REGION_NAME = config("AWS_SES_REGION_NAME", default="us-east-1")
AWS_SES_ACCESS_KEY_ID = config("AWS_SES_ACCESS_KEY_ID", default="")
AWS_SES_SECRET_ACCESS_KEY = config("AWS_SES_SECRET_ACCESS_KEY", default="")

PLAUSIBLE_URL = config("PLAUSIBLE_URL", default="https://plausible.io/api/event")
RENDER_API_URL = config("RENDER_API_URL", default="https://api.render.com/v1/")
RENDER_API_TOKEN = config("RENDER_API_TOKEN", default="")

DATA_UPLOAD_MAX_MEMORY_SIZE = 70000000  # 70MB
MEDIA_UPLOAD_MAX_FILE_SIZE = 50000000  # 50MB

STORY_MAP_MEDIA_S3_BUCKET = config("STORY_MAP_MEDIA_S3_BUCKET", default="")
STORY_MAP_MEDIA_BASE_URL = (
    f"https://{config('STORY_MAP_MEDIA_BASE_URL', default=STORY_MAP_MEDIA_S3_BUCKET)}"
)

# Soil images (site + depth photos, e.g. JPG/DNG) uploaded by clients via a
# presigned S3 PUT. Unlike the other media types, the client uploads directly
# to S3 (bytes never transit the backend) and images are served back via
# time-limited signed URLs, so there is no public BASE_URL here.
SOIL_IMAGES_S3_BUCKET = config("SOIL_IMAGES_S3_BUCKET", default="")

# Presigned PUT URL lifetime (seconds). Short-lived: the client requests one
# immediately before uploading.
SOIL_IMAGE_UPLOAD_URL_EXPIRATION = config(
    "SOIL_IMAGE_UPLOAD_URL_EXPIRATION", default=3600, cast=int
)

# Presigned GET (download) URL lifetime (seconds).
SOIL_IMAGE_DOWNLOAD_URL_EXPIRATION = config(
    "SOIL_IMAGE_DOWNLOAD_URL_EXPIRATION", default=3600, cast=int
)

# content-type -> canonical extension allow-list for soil image uploads. The
# presigned URL binds this content-type, so the client MUST send a matching
# Content-Type header on its PUT (otherwise S3 returns SignatureDoesNotMatch).
# DNG is a raw TIFF variant; extend this map if clients label it differently.
SOIL_IMAGE_ACCEPTED_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/x-adobe-dng": ".dng",
}

PUBLIC_BASE_PATHS = [
    "/admin/",  # Authentication handled by Django
    "/oauth/",
    "/auth/",
    "/healthz/",
    "/web-client/sitemap.xml",
]

HARD_DELETE_DELETION_GAP = config("HARD_DELETE_DELETION_GAP_DAYS", default="30", cast=config.eval)


class JWTProvider(TypedDict):
    """Type hint to indicate correct config for JWT_EXCHANGE_PROVIDERS"""

    url: str
    client_id: str
    name: str


JWT_EXCHANGE_PROVIDERS: dict[str, JWTProvider] = {
    "google-android": dict(
        url="https://www.googleapis.com/oauth2/v3/certs",
        client_id=config("GOOGLE_ANDROID_CLIENT_ID", default=""),
    ),
    "google-ios": dict(
        url="https://www.googleapis.com/oauth2/v3/certs",
        client_id=config("GOOGLE_IOS_CLIENT_ID", default=""),
    ),
    "microsoft": dict(
        url="https://login.microsoftonline.com/common/discovery/v2.0/keys",
        client_id=config("MICROSOFT_CLIENT_ID", default=""),
    ),
    "apple": dict(
        url="https://appleid.apple.com/auth/keys",
        client_id=config("APPLE_CLIENT_ID", default=""),
    ),
}


# Never initialize Sentry under pytest: test runs (local or CI) would otherwise
# report expected validation/permission errors and any test crashes to Sentry,
# drowning real production signal. Test failures are surfaced by the test runner.
_RUNNING_TESTS = "pytest" in sys.modules

if config("SENTRY_DSN", default="") and not _RUNNING_TESTS:
    sentry_sdk.init(
        dsn=config("SENTRY_DSN", default=""),
        environment=config("ENV", default="development"),
        # Set traces_sample_rate to 1.0 to capture 100%
        # of transactions for performance monitoring.
        traces_sample_rate=1.0,
        # Sentry >= 2.61 no longer truncates long string values by default.
        # Keep the old 100k cap so large GeoJSON values in exception locals
        # cannot push events past Sentry's 1 MiB limit and get dropped.
        max_value_length=100_000,
        # Sentry 3 no longer enables the stdlib logging integration by default.
        # Preserve the previous behavior (ERROR logs become events, INFO logs
        # become breadcrumbs) without enabling the new Sentry Logs ingestion.
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
        # Sentry 3 collects user info, request bodies, GraphQL documents and
        # stack-frame variables by default. Keep the narrower 2.x behavior for
        # this app, which handles JWTs, emails and other user data.
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "graphql": {"document": False, "variables": False},
            "gen_ai": {"inputs": False, "outputs": False},
            "mcp": {"inputs": False, "outputs": False},
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": {"mode": "denylist"},
            "http_headers": {
                "request": {
                    "mode": "denylist",
                    "terms": ["forwarded", "-ip", "remote-", "via", "-user"],
                },
            },
            "cookies": {
                "mode": "denylist",
                "terms": ["forwarded", "-ip", "remote-", "via", "-user"],
            },
            "url_query_params": {
                "mode": "denylist",
                "terms": ["forwarded", "-ip", "remote-", "via", "-user"],
            },
        },
    )
else:
    # structlog is already set up at this point, so we can log nicely.
    reason = "running under pytest" if _RUNNING_TESTS else "SENTRY_DSN is not defined"
    structlog.get_logger().warning(f"Continuing without Sentry ({reason}).")

HUBSPOT_AUTH_TOKEN = config("HUBSPOT_AUTH_TOKEN", default="")
HUBSPOT_PORTAL_ID = config("HUBSPOT_PORTAL_ID", default="")
HUBSPOT_ACCOUNT_DELETION_FORM_ID = config("HUBSPOT_ACCOUNT_DELETION_FORM_ID", default="")
HUBSPOT_ACCOUNT_DELETION_FORM_API_URL = (
    f"https://api.hsforms.com/submissions/v3/integration/submit/"
    f"{HUBSPOT_PORTAL_ID}/{HUBSPOT_ACCOUNT_DELETION_FORM_ID}"
)
# When False: when deleting a user but unable to do so immediately, a hubspot ticket is filed so devs can manually delete the user
# When True: in the scenario above, skip the HubSpot HTTP call and log the would-be ticket instead.
# Generally use True in local .env to not create real tickets.
# Default False in production.
HUBSPOT_DRY_RUN = config("HUBSPOT_DRY_RUN", default=False, cast=Boolean())

# 30,000 seemed to be the goldilocks between high enough to pull in a decent number of soils, but not so high that it killed perf / pulled in too many soils. We also tried 10,000 and 100,000.
GLOBAL_SOIL_ID_BUFFER_DISTANCE = config(
    "GLOBAL_SOIL_ID_BUFFER_DISTANCE", default="30000", cast=config.eval
)

import config.graphql_log  # noqa: E402, F401 — registers django_structlog signal receivers
