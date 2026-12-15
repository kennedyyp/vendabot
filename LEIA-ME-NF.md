# VendaBot: atalho E-book Noite Feliz e ocultar Mini App

Atualiza apenas keyboards/menus.py, com base na versão com subcategorias.
1. Pare o bot, faça backup de keyboards/menus.py.
2. Extraia o ZIP na raiz do projeto.
3. No .env, ajuste WEBAPP_ENABLED=false e deixe WEBAPP_URL=.
4. Inicie python main.py e envie /start no Telegram.

O atalho abre o contato com mensagem pré-preenchida sobre o e-book.
Não cria cobrança nem modifica o saldo ou as formas de pagamento.
Se a Mini App for habilitada novamente com URL válida, o botão volta.
