"""Settings do radar-licitacoes-ba.

SQLite por padrão em desenvolvimento/VM persistente; quando DATABASE_URL está
definida (ex.: PostgreSQL gratuito em PaaS), usa dj-database-url. Segredos
e chaves de API vêm de variáveis de ambiente (arquivo .env via python-dotenv).
"""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY_FALLBACK = "django-insecure-troque-esta-chave-em-producao"
SECRET_KEY = os.environ.get("SECRET_KEY", SECRET_KEY_FALLBACK)
DEBUG = os.environ.get("DEBUG", "False").lower() in ("1", "true", "yes")
# Em produção (DEBUG=False) a SECRET_KEY precisa vir do ambiente: subir com
# o fallback conhecido deixaria sessões e CSRF comprometidos. Os testes usam
# banco descartável e chave própria do runner, por isso ficam de fora.
if (
    not DEBUG
    and SECRET_KEY == SECRET_KEY_FALLBACK
    and "test" not in sys.argv
    and "pytest" not in sys.argv[0]
):
    raise ImproperlyConfigured(
        "Defina SECRET_KEY no ambiente para rodar com DEBUG=False "
        "(gere uma com get_random_secret_key e coloque no .env)."
    )
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if h.strip()
]
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "radar",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL:
    db_ssl = os.environ.get("DB_SSL_REQUIRE", str(not DEBUG)).lower() in ("1", "true", "yes")
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            ssl_require=db_ssl,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": {"timeout": 20},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Bahia"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Autenticação (uso interno compartilhando usuários do /admin/) -----------
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "contratacao_list"
LOGOUT_REDIRECT_URL = "login"

# --- Proxy reverso / HTTPS em produção --------------------------------------
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
_secure_cookies = os.environ.get("SECURE_COOKIES", str(not DEBUG)).lower() in ("1", "true", "yes")
SESSION_COOKIE_SECURE = _secure_cookies
CSRF_COOKIE_SECURE = _secure_cookies

# --- Radar: PNCP / Telegram -------------------------------------------------
PNCP_UF = os.environ.get("PNCP_UF", "BA")
PNCP_PAUSA_SEG = float(os.environ.get("PNCP_PAUSA_SEG", "0.5"))
PNCP_TIMEOUT_SEG = int(os.environ.get("PNCP_TIMEOUT_SEG", "60"))
PNCP_RETRIES = int(os.environ.get("PNCP_RETRIES", "5"))
RADAR_WEB_MAX_DIAS = max(1, int(os.environ.get("RADAR_WEB_MAX_DIAS", "3")))
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
