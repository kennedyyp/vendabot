from urllib.parse import quote
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo


def keyboard(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text[:120], callback_data=data) for text, data in row]
        for row in rows
    ])


def back_button(target="main"):
    return keyboard([("Voltar", target)])


def main_menu(is_admin=False, webapp_url=""):
    rows = []
    if webapp_url:
        rows.append([InlineKeyboardButton(text="🚀 App da Loja",style="primary",
            web_app=WebAppInfo(url=webapp_url))])
    ebook_text = "Tenho interesse na compra de NF ."
    ebook_url = "https://t.me/atentado77?text=" + quote(ebook_text, safe="")
    rows += [[InlineKeyboardButton(text="🛒 Ver catálogo",callback_data="catalog",style="success")],
            [InlineKeyboardButton(text="📚 NF",url=ebook_url)],
            [InlineKeyboardButton(text="💰 Meu saldo",callback_data="payments_info"),
             InlineKeyboardButton(text="👤 Meu Perfil",callback_data="profile")],
            [InlineKeyboardButton(text="📦 Meus Pedidos",callback_data="orders:0")],
            [InlineKeyboardButton(text="👥 Revendedores",callback_data="reseller"),
             InlineKeyboardButton(text="💬 Suporte",callback_data="support")],
            [InlineKeyboardButton(text="📚 Como comprar",callback_data="how"),
             InlineKeyboardButton(text="📜 Regras",callback_data="rules")],
            [InlineKeyboardButton(text="🔄 Atualizar menu",callback_data="main")]]
    if is_admin:
        rows.append([InlineKeyboardButton(text="⚙️ Administração",callback_data="adm:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_menu():
    return keyboard(
        [("📁 Gerenciar categorias", "adm:cats:0:0")],
        [("➕ Cadastrar produto", "adm:new")],
        [("✏️ Editar produto", "adm:products:0")],
        [("🚫 Desativar produto", "adm:products:0")],
        [("📦 Adicionar estoque", "adm:products:0")],
        [("👤 Gerenciar usuários", "adm:users:0")],
        [("🤝 Aprovar revendedores", "adm:resellers:0")],
        [("📋 Consultar pedidos", "adm:orders:0")],
        [("📊 Consultar faturamento", "adm:revenue")],
        [("💳 Pagamentos e reembolsos", "adm:payments:0")],
        [("⬅️ Menu principal", "main")],
    )


def page_rows(prefix, page, has_next):
    row = []
    if page > 0:
        row.append(("Anterior", f"{prefix}:{page-1}"))
    if has_next:
        row.append(("Próxima", f"{prefix}:{page+1}"))
    return [row] if row else []
