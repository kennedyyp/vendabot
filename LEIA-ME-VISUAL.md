# CNX Store — atualização visual

Requer a Mini App CNX Store v1 já instalada.
Contém apenas os três arquivos da interface web. Não modifica o banco, chaves,
configurações ou regras de pagamento.

1. Faça backup da pasta webapp atual.
2. Na raiz do projeto, execute:
   unzip -o ~/Downloads/cnx_miniapp_visual.zip
3. Para ver a interface sem dados reais:
   python -m services.webapp --preview --port 8081
4. Abra http://127.0.0.1:8081.

Atalhos: catálogo, busca, pedidos, perfil, acesso de revendedor e suporte.
A seção de categorias é gerada com as categorias reais retornadas pela API.
Compras e recargas continuam no fluxo anterior do bot.
