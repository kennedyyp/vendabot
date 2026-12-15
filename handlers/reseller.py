import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database import StoreError
from keyboards.menus import back_button
from services.states import ResellerRequest
from services.ui import edit

logger = logging.getLogger(__name__)


def create_router(database, settings):
    router = Router(name="reseller")

    @router.callback_query(F.data == "reseller")
    async def request(callback: CallbackQuery, state: FSMContext):
        user = await database.run("get_user", callback.from_user.id)
        if user["is_reseller"]:
            await edit(callback,"Você já é revendedor. Seus preços especiais aparecem no catálogo.",back_button())
        else:
            await state.set_state(ResellerRequest.message)
            await edit(callback,"Escreva de 3 a 500 caracteres explicando seu interesse em revender. "
                       "A solicitação será analisada pelo administrador. Use /cancel para sair.",back_button())
        await callback.answer()

    @router.message(ResellerRequest.message, F.text, ~F.text.startswith("/"))
    async def submit(message: Message, state: FSMContext):
        try:
            rid = await database.run("add_reseller_request",message.from_user.id,message.text)
        except StoreError as exc:
            await message.answer(str(exc))
            return
        await state.clear()
        await message.answer(f"Solicitação #{rid} registrada. Aguarde a análise.",reply_markup=back_button())
        for admin in settings.admin_ids:
            try:
                await message.bot.send_message(admin,f"Solicitação de revendedor #{rid}. Consulte /admin para analisar.")
            except Exception as exc:
                logger.warning("Aviso de revenda adiado (%s).",type(exc).__name__)

    return router
