"""Application configuration, read from environment variables or backend/.env."""
import os
import secrets
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = f"sqlite:///{BACKEND_DIR / 'ignitehr.db'}"
    secret_key: str = ""
    session_hours: int = 12
    # Set to true in production, where the app is served over HTTPS.
    cookie_secure: bool = False
    upload_dir: Path = BACKEND_DIR / "uploads"
    max_upload_mb: int = 10


def _local_secret() -> str:
    """Create a per-machine signing key so development works with no setup."""
    path = BACKEND_DIR / ".secret_key"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    return path.read_text().strip()


config = Config()
if not config.secret_key:
    config.secret_key = _local_secret()
