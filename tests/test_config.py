import logging
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from config import load_settings
from main import RedactToken
from services.backup import main as backup_main


class ConfigTests(unittest.TestCase):
    def settings(self,extra=None):
        values = {"BOT_TOKEN":"123456:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx","ADMIN_IDS":"99,100","DEMO_MODE":"true"}
        values.update(extra or {})
        with patch.dict(os.environ,values,clear=True),patch("config.load_dotenv"):
            return load_settings()

    def test_numeric_admins_and_default_local_path(self):
        settings = self.settings()
        self.assertEqual(settings.admin_ids,frozenset({99,100}))
        self.assertEqual(settings.mode,"demo")
        self.assertTrue(settings.database_path.is_absolute())

    def test_rejects_missing_invalid_token_without_exposing_it(self):
        for token in ["","TOKEN_SECRETO_INVALIDO"]:
            with self.assertRaises(ValueError) as context:
                self.settings({"BOT_TOKEN":token})
            self.assertNotIn("TOKEN_SECRETO_INVALIDO",str(context.exception))

    def test_rejects_empty_username_or_negative_admin(self):
        for ids in ["","@admin","0","-1","1,2x"]:
            with self.assertRaises(ValueError):
                self.settings({"ADMIN_IDS":ids})

    def test_demo_flag_fails_closed_on_typo(self):
        for value in ["tru","yes","1",""]:
            with self.assertRaises(ValueError):
                self.settings({"DEMO_MODE":value})
        self.assertEqual(self.settings({"DEMO_MODE":"false"}).mode,"stars")

    def test_log_filter_removes_credentials(self):
        token = "TOKEN-DE-TESTE"
        record = logging.LogRecord("telegram",logging.ERROR,"",0,"Falha ao acessar %s",("https://api/bot"+token,),None)
        self.assertTrue(RedactToken(token).filter(record))
        self.assertNotIn(token,record.getMessage())
        self.assertIn("[TOKEN REMOVIDO]",record.getMessage())

    def test_webapp_url_requires_https_without_credentials_or_paths(self):
        for url in ["http://example.com", "https://user:secret@example.com", "https://example.com/app", "https://example.com?token=x"]:
            with self.assertRaises(ValueError):
                self.settings({"WEBAPP_URL":url})
        self.assertEqual(self.settings({"WEBAPP_URL":"https://loja.example.com/"}).webapp_url,"https://loja.example.com")

    def test_webapp_stays_on_loopback_and_validates_port(self):
        for values in [{"WEBAPP_HOST":"0.0.0.0"},{"WEBAPP_PORT":"80"},{"WEBAPP_PORT":"abc"},{"WEBAPP_ENABLED":"tru"}]:
            with self.assertRaises(ValueError):
                self.settings(values)
        self.assertFalse(self.settings({"WEBAPP_ENABLED":"false"}).webapp_enabled)

    def test_backup_includes_committed_wal_rows(self):
        import sqlite3
        from dataclasses import replace
        from database import Database
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"database.sqlite3"
            database = Database(path)
            database.initialize()
            database.upsert_user(99,"admin","Administrador")
            settings = replace(self.settings(),database_path=path)
            # Manter uma conexão aberta para exercitar a cópia com WAL ativo.
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("INSERT INTO categories(name) VALUES(?)",("Em WAL",))
                connection.commit()
                with patch("services.backup.BASE_DIR",Path(folder)),patch("services.backup.load_settings",return_value=settings),patch("builtins.print"):
                    old_mask = os.umask(0o077)
                    try:
                        backup_main()
                    finally:
                        os.umask(old_mask)
            backup = next((Path(folder)/"backups").glob("*.sqlite3"))
            with closing(sqlite3.connect(backup)) as restored:
                self.assertEqual(restored.execute("SELECT COUNT(*) FROM categories WHERE name='Em WAL'").fetchone()[0],1)
                self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(backup.stat().st_mode & 0o777,0o600)


if __name__ == "__main__":
    unittest.main()
