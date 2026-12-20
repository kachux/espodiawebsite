import os
import secrets
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _detect_readonly_runtime(base_dir: Path) -> bool:
    """Detect serverless or read-only deployments where project root cannot be written."""
    if any(
        os.environ.get(var)
        for var in ("VERCEL", "VERCEL_ENV", "AWS_LAMBDA_FUNCTION_NAME", "NOW_REGION")
    ):
        return True

    probe_dir = base_dir / "instance"
    probe_file = probe_dir / f".write_probe_{os.getpid()}"
    try:
        probe_dir.mkdir(parents=True, exist_ok=True)
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink(missing_ok=True)
        return False
    except OSError:
        return True


IS_SERVERLESS_RUNTIME = _detect_readonly_runtime(BASE_DIR)

if IS_SERVERLESS_RUNTIME:
    _RUNTIME_BASE = Path(tempfile.gettempdir()) / "espodia_runtime"
    INSTANCE_DIR = _RUNTIME_BASE / "instance"
    DEFAULT_GALLERY_DIR = _RUNTIME_BASE / "uploads" / "gallery"
else:
    INSTANCE_DIR = BASE_DIR / "instance"
    DEFAULT_GALLERY_DIR = BASE_DIR / "static" / "uploads" / "gallery"

try:
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass


def _load_dotenv() -> None:
    """Load simple KEY=VALUE pairs from project .env without extra dependencies."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    try:
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_dotenv()


def _load_or_create_secret_key() -> str:
    env_secret = os.environ.get("ESPODIA_SECRET_KEY")
    if env_secret:
        return env_secret

    key_file = INSTANCE_DIR / ".secret_key"
    try:
        if key_file.exists():
            content = key_file.read_text(encoding="utf-8").strip()
            if len(content) >= 32:
                return content
    except OSError:
        pass

    generated = secrets.token_hex(32)
    try:
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        key_file.write_text(generated, encoding="utf-8")
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated


from urllib.parse import quote_plus


def _normalize_database_url(raw: str) -> str:
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def _resolve_database_url() -> str:
    for var in (
        "DATABASE_URL",
        "POSTGRES_URL",
        "POSTGRES_URL_NON_POOLING",
        "STORAGE_DATABASE_URL",
        "STORAGE_POSTGRES_URL",
        "STORAGE_POSTGRES_URL_NON_POOLING",
    ):
        val = _normalize_database_url(os.environ.get(var, ""))
        if val:
            return val

    host = os.environ.get("PGHOST") or os.environ.get("POSTGRES_HOST") or ""
    user = os.environ.get("PGUSER") or os.environ.get("POSTGRES_USER") or ""
    password = os.environ.get("PGPASSWORD") or os.environ.get("POSTGRES_PASSWORD") or ""
    dbname = os.environ.get("PGDATABASE") or os.environ.get("POSTGRES_DATABASE") or ""
    if host and user and password and dbname:
        return (
            f"postgresql://{quote_plus(user)}:{quote_plus(password)}@{host}/{quote_plus(dbname)}"
            "?sslmode=require"
        )
    return ""


DATABASE_URL = _resolve_database_url()


class Config:
    IS_SERVERLESS_RUNTIME = IS_SERVERLESS_RUNTIME
    DATABASE_URL = DATABASE_URL
    DB_BACKEND = "postgresql" if DATABASE_URL else "sqlite"
    SECRET_KEY = _load_or_create_secret_key()
    DATABASE_PATH = Path(
        os.environ.get("ESPODIA_DB_PATH", str(INSTANCE_DIR / "espodia.db"))
    )
    SESSION_COOKIE_NAME = "espodia_admin_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("ESPODIA_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12  # 12 hours
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB for gallery uploads
    GALLERY_UPLOAD_DIR = Path(
        os.environ.get("ESPODIA_GALLERY_DIR", str(DEFAULT_GALLERY_DIR))
    )
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    JSON_SORT_KEYS = False
