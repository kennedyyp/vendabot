from aiogram.client.session.base import BaseSession
from aiogram.methods import CreateInvoiceLink, SendInvoice, SendMessage
from aiogram.types import Chat, Message, User

BOT_USER = User(id=123456,is_bot=True,first_name="VendaBot",username="vendabot_test_bot")


class RecordingSession(BaseSession):
    """API falsa para testes locais: nenhuma conexão ou cobrança é realizada."""
    def __init__(self):
        super().__init__()
        self.calls = []
        self.fail = None
        self.counter = 100

    async def close(self):
        pass

    async def make_request(self,bot,method,timeout=None):
        self.calls.append(method)
        if self.fail and isinstance(method,self.fail[0]):
            error,self.fail = self.fail[1],None
            raise error
        if isinstance(method,CreateInvoiceLink):
            return "https://t.me/$fake_invoice_for_tests"
        if isinstance(method,(SendMessage,SendInvoice)):
            self.counter += 1
            return Message(message_id=self.counter,date=1700000000,
                           chat=Chat(id=int(method.chat_id),type="private"),from_user=BOT_USER,
                           text=getattr(method,"text",None))
        return True

    async def stream_content(self,*args,**kwargs):
        if False:
            yield b""
