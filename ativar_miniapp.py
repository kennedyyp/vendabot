"""Run from the bot project root after extracting the ZIP there."""
from pathlib import Path

p=Path("main.py")
text=p.read_text(encoding="utf-8")
old='''    if not settings.demo_mode and os.getenv("PIX_ELIGIBLE_ONLY", "false").lower() == "true" and settings.webapp_enabled:
        raise SystemExit("Nesta versão Pix, configure WEBAPP_ENABLED=false: a Mini App ainda usa Stars.")
'''
if old in text:
    backup=Path("main.py.miniapp.bak")
    if not backup.exists(): backup.write_text(text,encoding="utf-8")
    p.write_text(text.replace(old,"",1),encoding="utf-8")
    print("Bloqueio antigo removido. Backup em main.py.miniapp.bak.")
elif "a Mini App ainda usa Stars" in text:
    raise SystemExit("Bloqueio diferente do esperado. Não alterei main.py.")
else:
    print("Bloqueio antigo não encontrado; main.py mantido.")
