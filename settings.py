import sys
from pathlib import Path

BASE = Path(__file__).parent
env = dict(
    line.split("=", 1)
    for line in (BASE / ".env").read_text().splitlines()
    if "=" in line
)
SECRET_KEY = env["SECRET_KEY"]
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "studio",
]
DATABASES = {
    "default": dict(
        ENGINE="django.db.backends.postgresql",
        HOST="127.0.0.1",
        PORT=int(env.get("STUDIO_DB_PORT", "55438")),
        USER="postgres",
        PASSWORD=env["DB_PASSWORD"],
        NAME=env.get("STUDIO_DB_NAME", "postgres"),
        CONN_MAX_AGE=60,
    )
}
# Web and worker processes default to a login with no tenant content grants.
# Schema maintenance and isolated test factories run under the bootstrap account.
if not (
    Path(sys.argv[0]).name in {"setup.py", "private_check.py", "provision.py"}
    or any(
        cmd in sys.argv
        for cmd in ("migrate", "test", "createsuperuser", "changepassword")
    )
):
    DATABASES["default"].update(USER="studio_gateway", PASSWORD=env["APP_PASSWORD"])
DATA_UPLOAD_MAX_MEMORY_SIZE = 8_100_000
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "studio.api"
SESSION_COOKIE_AGE = 3600
SESSION_COOKIE_SAMESITE = "Strict"
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
ENV = env
CSRF_FAILURE_VIEW = "studio.api.csrf_failure"
# Keep signed download query parameters out of the development access log.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {"django.server": {"handlers": [], "propagate": False}},
}
