"""
Configuración del aplicativo Lácteos UPEC (base Django común).

Los valores sensibles se leen de variables de entorno o del archivo .env
(ver .env.example). Por defecto usa SQLite para arrancar rápido; con
DB_ENGINE=mysql usa MySQL, que es la base oficial del proyecto.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _cargar_env(ruta: Path) -> None:
    """Lector mínimo de .env (sin dependencias)."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


_cargar_env(BASE_DIR / ".env")


def env(clave, defecto=None):
    return os.environ.get(clave, defecto)


def env_bool(clave, defecto=False):
    return str(env(clave, str(defecto))).lower() in ("1", "true", "si", "sí", "yes")


SECRET_KEY = env("DJANGO_SECRET_KEY", "cambie-esta-clave-en-produccion-lacteos-upec")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,*").split(",")]
CSRF_TRUSTED_ORIGINS = [o for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core",
    "lacteos",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

try:  # sirve los estáticos en producción (PythonAnywhere, Render, Railway)
    import whitenoise  # noqa: F401
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
except ImportError:
    pass

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "lacteos.contexto.globales",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

if env("DB_ENGINE", "sqlite").lower() == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": env("DB_NAME", "lacteos_upec"),
            "USER": env("DB_USER", "root"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", "127.0.0.1"),
            "PORT": env("DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
        }
    }
elif env("DATABASE_URL"):
    import dj_database_url
    DATABASES = {
        "default": dj_database_url.config(
            default=env("DATABASE_URL"),
            conn_max_age=600,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
]

LANGUAGE_CODE = "es-ec"
TIME_ZONE = "America/Guayaquil"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Envía el origen a servicios externos (mapas): evita bloqueos por política de uso
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "lacteos:tablero"
LOGOUT_REDIRECT_URL = "login"

# --- Parámetros del proyecto -------------------------------------------------
PLANTA = {
    "codigo": env("PLANTA_CODIGO", "LACTEOS-UPEC"),
    "nombre": "Planta de Lácteos de la UPEC",
    # Coordenadas aproximadas: reemplazar por las levantadas en QGIS.
    "latitud": float(env("PLANTA_LAT", "0.8118")),
    "longitud": float(env("PLANTA_LON", "-77.7176")),
}
# Dominio público que se codifica en los QR (GS1 Digital Link).
DOMINIO_PUBLICO = env("DOMINIO_PUBLICO", "http://127.0.0.1:8000")
# Prefijo de empresa GS1 (reemplazar por el asignado por GS1 Ecuador).
GS1_PREFIJO_EMPRESA = env("GS1_PREFIJO_EMPRESA", "7860000")

# Modelo de vida útil entrenado en F8 (JSON). Si no existe se usa el cinético.
MODELO_VIDA_UTIL = BASE_DIR / "modelos" / "vida_util.json"
USAR_MODELO_ML = env_bool("USAR_MODELO_ML", True)

# Integraciones (todas opcionales: si están vacías el aplicativo sigue funcionando)
ODOO = {
    "url": env("ODOO_URL", ""),
    "db": env("ODOO_DB", ""),
    "usuario": env("ODOO_USUARIO", ""),
    "clave": env("ODOO_CLAVE", ""),
}
CEDI_API_URL = env("CEDI_API_URL", "")       # endpoint del Proyecto 7
CEDI_API_TOKEN = env("CEDI_API_TOKEN", "")
MQTT = {
    "host": env("MQTT_HOST", "127.0.0.1"),
    "puerto": int(env("MQTT_PUERTO", "1883")),
    "usuario": env("MQTT_USUARIO", ""),
    "clave": env("MQTT_CLAVE", ""),
    "topico": env("MQTT_TOPICO", "upec/lacteos/+/temperatura"),
}
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")   # agente con LLM (opcional)
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-sonnet-5-5")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "loggers": {"lacteos": {"handlers": ["consola"], "level": "INFO"}},
}
