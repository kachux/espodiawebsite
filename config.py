import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)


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
    if key_file.exists():
        content = key_file.read_text(encoding="utf-8").strip()
        if len(content) >= 32:
            return content

    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated


class Config:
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
        os.environ.get("ESPODIA_GALLERY_DIR", str(BASE_DIR / "static" / "uploads" / "gallery"))
    )
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    JSON_SORT_KEYS = False
