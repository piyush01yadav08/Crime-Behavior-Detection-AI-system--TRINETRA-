"""
Isolated Django settings for automated unit and integration tests.
Guarantees tests never mutate the development or production database.
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("FORCE_SQLITE", "True")
os.environ.setdefault("DEBUG", "True")

from .settings import *  # noqa: F401,F403

TEST_DB_PATH = Path(tempfile.gettempdir()) / "trinetra_test_isolated.db"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": TEST_DB_PATH,
        "OPTIONS": {
            "timeout": 30,
        },
    }
}
ACTIVE_DB_DIALECT = "sqlite"

DEBUG = True
REQUIRE_AUTH = False
ALLOWED_HOSTS = ["*"]
CORS_ALLOW_ALL_ORIGINS = True

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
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

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer"
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]
