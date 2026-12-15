# VendaBot

Bot de loja para Telegram, com catálogo, estoque, pedidos e acesso para revendedores. A administração fica na própria conversa com o bot. A interface web opcional se chama **CNX Store** e usa um tema preto e vermelho.

O projeto roda com Python, Aiogram 3, SQLite, `python-dotenv`, `asyncio` e `aiohttp`. O bot usa long polling: basta manter o computador ligado e com internet. Não precisa de webhook, Docker ou painel administrativo web.

## O que tem hoje

- Cadastro pelo ID do Telegram e menu com botões.
- Categorias e subcategorias, com descrições próprias.
- Produtos, estoque e preços diferentes para clientes e revendedores.
- Solicitação e aprovação de revendedores pelo administrador.
- Histórico de pedidos, suporte e comando `/paysupport`.
- Produtos digitais com pagamento em Telegram Stars e entrega de texto, chave ou link individual.
- Modo DEMO com pagamentos e saldo simulados, separados do dinheiro real.
- Carteira em reais com recarga Pix via SyncPay para o fluxo de produtos físicos.
- Mini App para consultar catálogo físico, saldo, perfil e pedidos. Compras e recargas continuam no bot.

**Comece pelo DEMO.** Nesse modo não há cobrança real. Stars e Pix reais dependem da configuração e não devem ser usados como teste gratuito.

## Instalar no Debian

Na primeira vez, instale o Python e o suporte a ambientes virtuais. Estes comandos instalam pacotes no sistema:

```zsh
sudo apt update
sudo apt install python3 python3-venv python3-pip
```

Entre na pasta do projeto e prepare o ambiente. Se sua pasta for outra, ajuste o `cd`:

```zsh
cd /home/kenny/Projetos/vendabot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install 'qrcode[pil]'
```

O pacote `qrcode` é usado para gerar o QR code do Pix e é importado pelo código atual. Ele ainda não está listado no `requirements.txt`, por isso a instalação está explícita acima. O projeto usa Python 3.11 ou superior.

## Configurar o bot

Crie um bot no [@BotFather](https://t.me/BotFather) com `/newbot` e guarde o token. Depois crie seu arquivo de configuração, sem sobrescrever um `.env` que já exista:

```zsh
cp -n .env.example .env
chmod 600 .env
code .env
```

Para começar pelo chat em modo DEMO, use seus dados nestes campos:

```dotenv
BOT_TOKEN=COLE_SEU_TOKEN
ADMIN_IDS=COLE_SEU_ID_NUMERICO
DEMO_MODE=true
SUPPORT_USERNAME=
SUPPORT_TEXT=Informe o número do pedido e conte o que aconteceu.
DATABASE_PATH=data/vendabot.sqlite3
WEBAPP_ENABLED=false
WEBAPP_HOST=127.0.0.1
WEBAPP_PORT=8081
WEBAPP_URL=
```

Nunca publique o `.env`. O token dá acesso ao bot; se ele vazar, gere outro no @BotFather. Variáveis já exportadas no terminal têm prioridade sobre o arquivo.

### Descobrir seu ID

Com apenas `BOT_TOKEN` preenchido e o bot parado, execute:

```zsh
python -m services.get_id
```

Envie `/start` ao seu bot em uma conversa privada. Copie o ID da sua conta para `ADMIN_IDS`. Se a consulta terminar antes de você mandar a mensagem, execute novamente.

Você pode cadastrar mais de um administrador, separando os IDs por vírgula. Use IDs de usuários, não usernames ou IDs de grupos. Depois que o bot estiver rodando, `/id` também mostra seu ID.

## Rodar e fazer a primeira compra de teste

Com o `.env` pronto:

```zsh
source .venv/bin/activate
python main.py
```

Use `Ctrl+C` para parar. Reinicie o processo sempre que mudar o `.env`. Mantenha uma única instância por token e banco; o programa remove um webhook anterior para usar polling, preservando as atualizações pendentes.

No Telegram:

1. Envie `/start` e depois `/admin` com a conta administradora.
2. Em **Gerenciar categorias**, crie a categoria ou subcategoria. Você também pode informar um caminho como `Acessórios > Cabos > Tipo C` durante o cadastro do produto.
3. Cadastre um produto DEMO com nome, descrição e preços.
4. Abra o produto no painel e adicione estoque fictício, uma unidade por linha. Por exemplo, `DEMO-CHAVE-001` e `DEMO-CHAVE-002`.
5. Volte ao menu, abra **Ver catálogo**, escolha o produto e siga a compra de demonstração.
6. Confira o pedido, a entrega e a redução de uma unidade no estoque. A fila de entrega trabalha em ciclos de 15 segundos quando não há falhas.

Use apenas conteúdo fictício em produtos DEMO. Itens digitais repetidos são rejeitados, inclusive quando o mesmo conteúdo já foi entregue. Não apague o banco para repetir um teste: adicione novas unidades fictícias pelo painel.

### Testar o saldo simulado e a revenda

Em **Meu saldo**, você pode adicionar saldo DEMO e consultar o histórico. Esse crédito não é dinheiro real e não vira saldo Pix.

Para usar a carteira DEMO na compra de um produto, o administrador pode definir preços de teste com `/precodemo`. Troque `1` pelo ID do produto; os valores são o preço normal e o de revendedor:

```text
/precodemo 1 | 10,00 | 8,00
```

Para testar a revenda, solicite acesso com uma segunda conta. Na conta administradora, abra **Aprovar revendedores** e confirme a decisão. Os novos pedidos daquela conta devem usar o preço de revendedor.

## App da Loja: CNX Store

A Mini App atual é uma **vitrine autenticada do catálogo físico em reais**. Ela mostra categorias, busca, produtos, saldo, perfil e os últimos pedidos físicos da conta. Os botões de compra e recarga abrem a conversa com o bot; não há checkout dentro dessa edição do app.

O servidor valida a assinatura de `Telegram.WebApp.initData` e usa o ID confirmado pelo Telegram para consultar os dados. A sessão vale por até uma hora. Se ela expirar, feche e abra o app novamente.

### Ver a interface sem token

Para conferir o visual no navegador, sem acessar o banco da loja:

```zsh
source .venv/bin/activate
python -m services.webapp --preview --port 8081
```

Abra `http://127.0.0.1:8081`. Essa prévia usa produtos e saldo fictícios e não faz compras ou recargas. Pare com `Ctrl+C` antes de iniciar outro servidor na mesma porta.

### Conectar ao Telegram

Para consultar dados reais nesta edição da Mini App, o código exige `DEMO_MODE=false` e `PIX_ELIGIBLE_ONLY=true`. O modo DEMO do bot e o catálogo digital em Stars continuam disponíveis pelo chat, mas não são exibidos por essa versão da API do app. Não ative pagamentos reais só para conferir a aparência: use a prévia acima.

Com o fluxo físico já configurado, habilite o app:

```dotenv
WEBAPP_ENABLED=true
WEBAPP_HOST=127.0.0.1
WEBAPP_PORT=8081
WEBAPP_URL=https://SEU_ENDERECO_HTTPS
```

A URL precisa ser HTTPS, estar na raiz e encaminhar para `http://127.0.0.1:8081`. Ela não pode conter `/api`, credenciais, query ou fragmento. `localhost` no botão do Telegram não dá acesso ao computador pelo celular.

Se você já tem `cloudflared` instalado, pode criar um endereço temporário para desenvolvimento em outro terminal:

```zsh
cloudflared tunnel --url http://127.0.0.1:8081
```

Mantenha o túnel aberto, copie a URL gerada para `WEBAPP_URL`, reinicie o bot e envie `/start` para receber o botão atualizado. Se o endereço não resolver no DNS ou não abrir a loja, não o use no menu. Os [Quick Tunnels da Cloudflare](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) são temporários e não têm garantia de disponibilidade.

Para ocultar a Mini App, use `WEBAPP_ENABLED=false`, deixe `WEBAPP_URL` vazio e reinicie. As cores dos botões do chat dependem do tema e da versão do Telegram; as cores da CNX Store ficam em `webapp/style.css`.

### Atalho NF

O botão **NF** no bot e o atalho **NF · E-book Noite Feliz** no app abrem o contato `@atentado77` com uma mensagem preenchida. A pessoa decide se envia. Esse atalho não cria pedido nem confirma pagamento. Aqui, NF é o nome do atalho do e-book, não uma função de emissão de nota fiscal.

## Pagamentos reais

### Produtos digitais: Telegram Stars

Para vender produtos digitais pelo chat, use `DEMO_MODE=false` e deixe `PIX_ELIGIBLE_ONLY=false`. Cadastre produtos reais e adicione somente unidades que você tem autorização para distribuir. Mantenha a Mini App desativada nesse modo, pois a edição atual exibe o catálogo físico BRL.

O bot emite faturas em `XTR`, valida o checkout e só libera o conteúdo após receber `successful_payment` válido. O identificador da transação fica registrado para evitar processamento repetido e permitir reembolso. Comprovantes, fotos e mensagens não confirmam pagamento.

Consulte o [fluxo oficial de Telegram Stars](https://core.telegram.org/bots/payments-stars) antes de vender. Antes de abrir a loja ao público, confira uma compra e um reembolso controlados: testes simulados não comprovam uma cobrança real.

### Produtos físicos: carteira Pix

O código também tem recarga Pix com SyncPay e compra de produtos físicos usando saldo em reais. Para habilitar esse fluxo, os campos adicionais do `.env` são:

```dotenv
DEMO_MODE=false
PIX_ENABLED=true
PIX_ELIGIBLE_ONLY=true
SYNCPAY_CLIENT_ID=SEU_CLIENT_ID
SYNCPAY_CLIENT_SECRET=SEU_CLIENT_SECRET
```

Esses campos são lidos pelos módulos Pix, embora ainda não estejam no `.env.example`. Use suas próprias credenciais e confira as condições do provedor. Esse fluxo depende de um serviço externo e não deve ser apresentado como teste sem cobrança.

A recarga consulta a transação no provedor antes de creditar o saldo. O processo de conciliação tenta verificar recargas pendentes a cada 30 segundos. A compra física debita a carteira e reduz o estoque em transação; a entrega é combinada com o cliente e marcada pelo administrador. Esse saldo não é usado para pagar produtos digitais.

O catálogo físico é separado do estoque digital. Ao adicionar estoque físico no painel, informe a **quantidade total disponível**. No estoque digital, envie uma unidade de conteúdo por linha.

## Administração e suporte

| Comando | Para que serve |
| --- | --- |
| `/start` | Abre o menu atualizado. |
| `/admin` | Abre categorias, produtos, estoque, usuários, pedidos e pagamentos. |
| `/id` | Mostra seu ID do Telegram. |
| `/support` e `/paysupport` | Encaminham uma mensagem ao suporte. |
| `/responder ID mensagem` | Permite ao administrador responder ao cliente pelo bot. |
| `/terms` | Mostra as condições de compra e os dados guardados. |
| `/cancel` | Sai do formulário atual. Não cancela um pagamento. |
| `/precodemo ID \| normal \| revendedor` | Define preços de carteira DEMO para um produto DEMO. |

Os administradores são conferidos pelo ID em cada ação, inclusive nos formulários. Ocultar botões não é o controle de acesso. Todos devem iniciar a conversa com `/start` para receber avisos.

As solicitações de revenda, a concessão e a remoção de acesso ficam no painel. Operações como desativar produtos e solicitar reembolsos exigem confirmação. Em pagamentos Stars, o reembolso usa a API do Telegram; devolver o valor não revoga automaticamente uma chave ou um link já recebido.

## Estoque, dados e backup

Pedidos digitais pendentes reservam uma unidade por até 15 minutos. Antes da aprovação do checkout, o comprador pode cancelar. Depois da aprovação, a reserva permanece até confirmação ou resolução pelo suporte, para proteger pagamentos que cheguem atrasados.

Cada unidade digital fica vinculada a um único pedido. Em uma falha de rede, a mensagem pode ser reenviada ao mesmo comprador, com o mesmo conteúdo. Isso não aloca outra unidade. Uma unidade reembolsada também não volta ao estoque.

O SQLite guarda cadastros, categorias, pedidos, pagamentos e as tabelas auxiliares de carteira. O conteúdo digital fica em texto simples no disco, então proteja a conta Linux e os backups. Formulários e confirmações ficam em memória e precisam ser reabertos após reiniciar.

Para criar um backup consistente, incluindo os dados do WAL:

```zsh
python -m services.backup
```

O arquivo vai para `backups/`. Para restaurar, pare o bot, preserve o banco atual e use uma cópia do backup em outro caminho, ajustando `DATABASE_PATH`. Confira as transações posteriores ao backup antes de voltar a vender: restaurar um banco antigo sem essa conferência pode disponibilizar itens já vendidos.

O `.gitignore` mantém `.env`, bancos, backups, logs e o ambiente virtual fora do Git. Não use `git add -f` nesses arquivos.

## Conferir o projeto

Os testes usam dados locais e sessões simuladas. Execute com o ambiente virtual ativo:

```zsh
python -m unittest discover -v
```

Para conferir a sintaxe e as dependências:

```zsh
python -m compileall -q main.py config.py database.py handlers keyboards services tests
python -m pip check
```

Se tiver Node instalado, também pode conferir o JavaScript. Ele não é necessário para executar o bot:

```zsh
node --check webapp/app.js
```

## Onde fica cada parte

| Caminho | Conteúdo |
| --- | --- |
| `main.py`, `config.py` | Inicialização, polling e configuração. |
| `database.py` | Banco e transações do catálogo digital. |
| `handlers/` | Fluxos do cliente, administrador, revenda e pagamentos. |
| `keyboards/` | Botões e menus do Telegram. |
| `services/category_tree.py` | Categorias, subcategorias e descrições. |
| `services/wallet*.py`, `services/physical_wallet.py`, `services/syncpay.py` | Carteiras DEMO/BRL, compras e integração Pix. |
| `services/delivery.py`, `services/content.py` | Fila de entrega e textos compartilhados do bot. |
| `services/webapp.py`, `webapp/` | API de consulta e interface CNX Store. |
| `data/`, `backups/` | Dados locais e cópias de segurança, fora do Git. |
| `tests/` | Testes automatizados. |

`migrar_pix.py` e `ativar_miniapp.py` são utilitários de atualizações anteriores. Não fazem parte da inicialização normal: leia o código e faça backup antes de usar. Para atualizar esta versão, use os arquivos do repositório; as instruções antigas de aplicação de ZIPs foram consolidadas neste README.
