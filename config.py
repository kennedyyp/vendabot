from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from aiogram.utils.token import validate_token
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: frozenset[int]
    demo_mode: bool
    support_username: str
    support_text: str
    database_path: Path
    webapp_url: str = ""
    webapp_enabled: bool = True
    webapp_host: str = "127.0.0.1"
    webapp_port: int = 8080

    @property
    def mode(self) -> str:
        return "demo" if self.demo_mode else "stars"

    @property
    def banner(self) -> str:
        return "DEMONSTRAÇÃO — sem cobrança real.\n\n" if self.demo_mode else ""


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    try:
        validate_token(token)
    except Exception:
        raise ValueError("BOT_TOKEN ausente ou inválido. Configure o token do @BotFather no .env.") from None
    try:
        ids = frozenset(int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip())
    except ValueError:
        raise ValueError("ADMIN_IDS deve conter IDs numéricos separados por vírgula.") from None
    if not ids or any(x <= 0 or x > 2**63-1 for x in ids):
        raise ValueError("Defina pelo menos um ID numérico positivo em ADMIN_IDS.")
    demo = os.getenv("DEMO_MODE", "true").strip().lower()
    if demo not in {"true", "false"}:
        raise ValueError("DEMO_MODE deve ser true ou false.")
    support = os.getenv("SUPPORT_USERNAME", "").strip().lstrip("@")
    if support and not re.fullmatch(r"[A-Za-z0-9_]{5,32}", support):
        raise ValueError("SUPPORT_USERNAME deve ser um username válido, sem URL.")
    path = Path(os.getenv("DATABASE_PATH", "data/vendabot.sqlite3")).expanduser()
    webapp_url = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
    if webapp_url:
        parsed = urlsplit(webapp_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
            raise ValueError("WEBAPP_URL deve ser uma URL HTTPS na raiz, sem credenciais, query ou fragmento.")
    enabled = os.getenv("WEBAPP_ENABLED", "true").strip().lower()
    if enabled not in {"true", "false"}:
        raise ValueError("WEBAPP_ENABLED deve ser true ou false.")
    host = os.getenv("WEBAPP_HOST", "127.0.0.1").strip()
    if host not in {"127.0.0.1", "::1"}:
        raise ValueError("WEBAPP_HOST deve ser 127.0.0.1 ou ::1. Use um túnel/proxy para HTTPS.")
    try:
        port = int(os.getenv("WEBAPP_PORT", "8080"))
        if not 1024 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ValueError("WEBAPP_PORT deve estar entre 1024 e 65535.") from None
    return Settings(token, ids, demo == "true", support,
                    os.getenv("SUPPORT_TEXT", "Informe o pedido e descreva o problema.").strip()[:500],
                    path if path.is_absolute() else BASE_DIR / path,
                    webapp_url, enabled == "true", host, port)
