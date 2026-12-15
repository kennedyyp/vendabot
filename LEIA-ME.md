# CNX Store — tema preto e vermelho, atalho do e-book

Requer a Mini App CNX Store v1 já instalada. Atualização somente de interface.
O botão NF · E-book Noite Feliz abre o contato @atentado77 com o texto:
Tenho interesse na compra de NF (e-book Noite Feliz).

A mensagem é preenchida como rascunho: o usuário confirma o envio.
Não há checkout nem cobrança em nome do e-book. Para bens digitais, respeite
as regras de pagamento do Telegram (Stars quando vendidos dentro do Telegram).

1. Faça backup da pasta webapp.
2. Na raiz do projeto: unzip -o ~/Downloads/cnx_miniapp_ebook.zip
3. Prévia local: python -m services.webapp --preview --port 8081
4. Abra http://127.0.0.1:8081. A prévia mostra a mensagem sem iniciar conversa.
5. No Telegram, use a Mini App no endereço HTTPS existente e teste o botão.

O servidor, o catálogo, o banco e as configurações de pagamentos não são alterados.
