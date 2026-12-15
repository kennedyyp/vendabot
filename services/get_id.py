"""Consulta inicial do ID sem bot de terceiros e sem imprimir o token.

Executar antes de colocar o bot em operação, com main.py parado. Não confirma
updates: esta consulta não envia um offset que descarte eventos pendentes.
"""
import asyncio
import os

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from dotenv import load_dotenv

from config import BASE_DIR


async def main():
    load_dotenv(BASE_DIR/".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    try:
        bot = Bot(token)
    except Exception:
        raise SystemExit("Configure BOT_TOKEN no .env com o token do @BotFather.") from None
    try:
        print("Envie /start ao bot no Telegram. A consulta aguarda até 20 segundos.")
        updates = await bot.get_updates(timeout=20)
        users = {u.message.from_user.id: u.message.from_user for u in updates
                 if u.message and u.message.chat.type == "private" and u.message.from_user
                 and not u.message.from_user.is_bot}
        if not users:
            print("Nenhuma mensagem privada encontrada. Envie /start e execute novamente.")
        for uid,user in users.items():
            print(f"ID: {uid} | Conta: {('@'+user.username) if user.username else user.first_name}")
        print("Copie somente o ID da SUA conta para ADMIN_IDS e então execute main.py.")
    except TelegramAPIError as exc:
        raise SystemExit(f"Não foi possível consultar ({type(exc).__name__}). Verifique token, internet e se main.py está parado.") from None
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
