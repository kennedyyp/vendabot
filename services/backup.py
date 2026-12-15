"""Backup consistente do SQLite, incluindo dados do WAL, sem dependências extras."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from config import BASE_DIR, load_settings


def main():
    os.umask(0o077)
    settings = load_settings()
    if not settings.database_path.is_file():
        raise SystemExit("Banco ainda não existe. Inicie o VendaBot primeiro.")
    target_dir = BASE_DIR/"backups"
    target_dir.mkdir(mode=0o700,exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = target_dir/f"vendabot-{stamp}.sqlite3"
    with closing(sqlite3.connect(settings.database_path.as_uri()+"?mode=ro",uri=True)) as source:
        with closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
    target.chmod(0o600)
    print(f"Backup criado: {target}")


if __name__ == "__main__":
    main()
