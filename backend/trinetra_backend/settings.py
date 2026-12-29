import os
import socket
import sys
import warnings
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Load environment variables
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DEBUG", "True").lower() == "true"
_DEFAULT_SECRET_KEY = "trinetra-dev-insecure-key-change-in-production"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or _DEFAULT_SECRET_KEY
if not DEBUG and SECRET_KEY == _DEFAULT_SECRET_KEY:
    warnings.warn(
        "DJANGO_SECRET_KEY is not set while DEBUG=False. Set DJANGO_SECRET_KEY in your environment for production.",
        RuntimeWarning,
    )

_raw_hosts = os.getenv("ALLOWED_HOSTS", "").strip()
if _raw_hosts:
    ALLOWED_HOSTS = [h.strip() for h in _raw_hosts.split(",") if h.strip()]
elif DEBUG:
    ALLOWED_HOSTS = ["*"]
else:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Application definition
INSTALLED_APPS = [
    "daphne",  # ASGI server for Django Channels WebSockets
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "corsheaders",
    "channels",
    # TRINETRA Domain Apps
    "accounts.apps.AccountsConfig",
    "cameras.apps.CamerasConfig",
    "alerts.apps.AlertsConfig",
    "analytics.apps.AnalyticsConfig",
    "surveillance.apps.SurveillanceConfig",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",  # CORS first
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "trinetra_backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

WSGI_APPLICATION = "trinetra_backend.wsgi.application"
ASGI_APPLICATION = "trinetra_backend.asgi.application"

# Database Configuration (DATABASE_URL / PostgreSQL primary, SQLite fallback if Postgres offline)
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
POSTGRES_DB = os.getenv("POSTGRES_DB", "trinetra_db")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")

if DATABASE_URL and DATABASE_URL.startswith(("postgres://", "postgresql://", "postgresql+")):
    _parsed = urlparse(DATABASE_URL.replace("postgresql+psycopg2://", "postgresql://"))
    if _parsed.path and _parsed.path != "/":
        POSTGRES_DB = _parsed.path.lstrip("/")
    if _parsed.username:
        POSTGRES_USER = _parsed.username
    if _parsed.password:
        POSTGRES_PASSWORD = _parsed.password
    if _parsed.hostname:
        POSTGRES_HOST = _parsed.hostname
    if _parsed.port:
        POSTGRES_PORT = str(_parsed.port)


def _is_postgres_reachable(host, port, timeout=1.0):
    try:
        s = socket.create_connection((host, int(port)), timeout=timeout)
        s.close()
        return True
    except Exception:
        return False


FORCE_SQLITE = os.getenv("FORCE_SQLITE", "False").lower() == "true"

if not FORCE_SQLITE and _is_postgres_reachable(POSTGRES_HOST, POSTGRES_PORT):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": POSTGRES_DB,
            "USER": POSTGRES_USER,
            "PASSWORD": POSTGRES_PASSWORD,
            "HOST": POSTGRES_HOST,
            "PORT": POSTGRES_PORT,
            "CONN_MAX_AGE": 600,
        }
    }
    ACTIVE_DB_DIALECT = "postgresql"
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "trinetra_django.db",
            "OPTIONS": {
                "timeout": 30,
            },
        }
    }
    ACTIVE_DB_DIALECT = "sqlite"

# Django Channels Layer (Redis when REDIS_URL is configured and channels_redis installed, else in-memory)
REDIS_URL = os.getenv("REDIS_URL", "").strip()
if REDIS_URL:
    try:
        import channels_redis  # noqa: F401
        CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels_redis.core.RedisChannelLayer",
                "CONFIG": {"hosts": [REDIS_URL]},
            }
        }
    except ImportError:
        CHANNEL_LAYERS = {
            "default": {
                "BACKEND": "channels.layers.InMemoryChannelLayer"
            }
        }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer"
        }
    }

# Django REST Framework Settings (TokenAuth + SessionAuth; set REQUIRE_AUTH=True to enforce on all APIs)
REQUIRE_AUTH = os.getenv("REQUIRE_AUTH", "False").lower() == "true"
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated" if REQUIRE_AUTH else "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

# CORS Settings for React Vite Frontend
_raw_cors = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
if _raw_cors:
    CORS_ALLOW_ALL_ORIGINS = False
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _raw_cors.split(",") if o.strip()]
elif DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOW_ALL_ORIGINS = False
    CORS_ALLOWED_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
CORS_ALLOW_CREDENTIALS = True

# Trusted HTTPS origins for CSRF (Railway / Vercel / custom domains)
_raw_csrf = os.getenv("CSRF_TRUSTED_ORIGINS", "").strip()
CSRF_TRUSTED_ORIGINS = [o.strip() for o in _raw_csrf.split(",") if o.strip()] if _raw_csrf else []

# Respect TLS termination header from reverse proxies (Railway / Nginx / Cloudflare)
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Static & Media files (forensic alert snapshots saved under MEDIA_ROOT/snapshots/)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# AI Pipeline Configuration
AI_PERFORMANCE_PRESET = os.getenv("AI_PERFORMANCE_PRESET", "balanced").strip().lower()
YOLO_MODEL_PATH = os.getenv("YOLO_MODEL_PATH", str(ROOT_DIR / "ai_engine" / "models" / "yolov8s.pt"))
CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", 0.45))
WEAPON_MODEL_PATH = os.getenv("WEAPON_MODEL_PATH", "")
WEAPON_CONFIDENCE_THRESHOLD = float(os.getenv("WEAPON_CONFIDENCE_THRESHOLD", 0.55))
LOITERING_DISTANCE_THRESHOLD = float(os.getenv("LOITERING_DISTANCE", 60.0))
LOITERING_TIME_THRESHOLD = float(os.getenv("LOITERING_TIME", 30.0))
CAMERA_SOURCE = os.getenv("CAMERA_SOURCE", "0")
STREAM_FPS = int(os.getenv("STREAM_FPS", 25))
FRAME_WIDTH = int(os.getenv("FRAME_WIDTH", 640))
FRAME_HEIGHT = int(os.getenv("FRAME_HEIGHT", 360))
