# VendaBot

MVP local de vendas e revendedores para Telegram. Python 3.11+, Aiogram 3, SQLite, `python-dotenv` e `asyncio`. O bot usa long polling e funciona sem domínio, IP público, webhook ou serviço pago. O App da Loja é uma Mini App opcional em HTML/CSS/JavaScript, servida por `aiohttp`, já utilizado pelo Aiogram. Para abri-la dentro do Telegram, é necessária uma URL HTTPS acessível; isso não altera o polling do bot. O computador precisa permanecer ligado e conectado à internet para atender e entregar automaticamente.

O software pode ser executado gratuitamente. **Pagamentos reais usam Telegram Stars, que têm custo para o comprador** e regras próprias de saldo, devolução e retirada. DEMO é a opção sem cobrança para experimentar o bot.

## Funcionalidades prontas

- Cadastro automático pelo ID do Telegram em conversas privadas.
- Tela inicial baseada na referência: saudação, bloco de instruções, botões em uma ou duas colunas e destaques nativos. Os atalhos foram adaptados para Stars, catálogo, perfil, pedidos, revenda, suporte e regras.
- Mini App responsiva com tema escuro, catálogo, busca, categorias, perfil autenticado, pedidos, entrega, revenda e suporte.
- Menu inline em português, categorias, catálogo paginado, estoque e preço normal/de revendedor.
- Solicitação de revenda, aprovação/recusa, concessão e remoção de acesso pelo administrador.
- Pedidos, histórico paginado, retomada de faturas e cancelamento antes da aprovação do checkout.
- Produtos digitais autorizados entregues **como texto**: uma chave, licença ou link individual por unidade.
- Telegram Stars: fatura oficial `XTR`, validação do usuário/pedido/valor/produto/estoque e processamento de `successful_payment`.
- Demonstração identificada em menus, pedidos e entregas, com produtos e estoque separados.
- Entrega automática persistente, novas tentativas após falhas e consulta da própria entrega no histórico.
- Suporte dentro do Telegram, `/paysupport`, resposta administrativa e condições em `/terms`.
- Administração integral pelo Telegram: produtos, estoque, usuários, revendedores, pedidos, faturamento e reembolsos reais pela API oficial.
- Transações, restrições e índices únicos para proteger reservas, alocações e pagamentos.

## Estrutura

```text
vendabot/
├── main.py
├── config.py
├── database.py
├── handlers/
│   ├── common.py
│   ├── customer.py
│   ├── admin.py
│   ├── reseller.py
│   └── payments.py
├── keyboards/
│   └── menus.py
├── services/
│   ├── middleware.py
│   ├── states.py
│   ├── ui.py
│   ├── delivery.py
│   ├── content.py
│   ├── webapp.py
│   ├── get_id.py
│   └── backup.py
├── webapp/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── data/
├── tests/
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

As sete tabelas são `users`, `categories`, `products`, `stock_items`, `orders`, `payments` e `reseller_requests`. O banco é criado na primeira inicialização. Não há produto fictício inserido silenciosamente.

## 1. Instalar no Debian 13 / Zsh

Os comandos abaixo instalam pacotes do sistema e criam o ambiente virtual no projeto. Não alteram configurações de serviços.

```zsh
sudo apt update
sudo apt install python3 python3-venv python3-pip
```

```zsh
cd /home/kenny/Projetos/vendabot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Se o projeto estiver em outro diretório, ajuste somente o `cd`. As dependências diretas estão fixadas nas versões verificadas; nenhuma dependência de testes adicional é necessária.

## 2. Criar o bot e configurar o token

No Telegram, abra o [@BotFather](https://t.me/BotFather), envie `/newbot`, escolha o nome **VendaBot** e um username disponível terminado em `bot`. Copie o token fornecido.

Crie sua configuração local sem sobrescrever um `.env` existente:

```zsh
cp -n .env.example .env
chmod 600 .env
code .env
```

Preencha primeiro `BOT_TOKEN`. O arquivo completo ficará assim, com os seus valores:

```dotenv
BOT_TOKEN=COLE_O_TOKEN_DO_BOTFATHER
ADMIN_IDS=COLE_SEU_ID_NUMERICO
DEMO_MODE=true
SUPPORT_USERNAME=
SUPPORT_TEXT=Informe o número do pedido e descreva sua dúvida. Não envie senhas ou códigos de produtos.
DATABASE_PATH=data/vendabot.sqlite3
WEBAPP_ENABLED=true
WEBAPP_HOST=127.0.0.1
WEBAPP_PORT=8080
WEBAPP_URL=
```

O token permanece no `.env`: não o publique, não o passe na linha de comando e não o envie ao suporte. Em caso de vazamento, revogue-o no @BotFather e gere outro.

## 3. Descobrir seu ID e definir o administrador

Antes de iniciar `main.py`, com apenas o token preenchido, execute:

```zsh
python -m services.get_id
```

Envie `/start` na conversa **privada** com seu bot. A consulta imprime os IDs das contas que enviaram mensagens recentes. Identifique a sua conta e copie o ID numérico para `ADMIN_IDS` no `.env`. Se a consulta terminar sem mensagens, envie `/start` e execute novamente. Essa ferramenta não imprime o token nem avança o offset dos eventos.

Exemplo de vários administradores:

```dotenv
ADMIN_IDS=123456789,987654321
```

IDs do exemplo são fictícios. Use IDs de **usuários**, não username, nome de exibição, ID do bot ou de grupo. Toda ação administrativa, inclusive cada etapa dos formulários, verifica os IDs no servidor. O programa recusa inicialização sem administrador válido.

Depois de iniciado, `/id` também informa o ID de qualquer usuário. Todos os administradores devem abrir a conversa e enviar `/start` para receber notificações. O Telegram pode impedir contato do bot com uma conta que ainda não o iniciou.

## 4. Executar

```zsh
source .venv/bin/activate
python main.py
```

O banco padrão é `data/vendabot.sqlite3`. Com `WEBAPP_ENABLED=true`, o app também é servido em `http://127.0.0.1:8080`. Para parar, use `Ctrl+C`. Mudanças no `.env` exigem reiniciar o processo. Variáveis já exportadas no terminal têm prioridade sobre o `.env`.

Execute **uma única instância por token e banco**. O bot remove um webhook anterior do mesmo token, preservando updates pendentes, para iniciar long polling. Não execute a ferramenta de consulta de ID junto com o bot.

## 5. Testar gratuitamente no modo DEMO

Mantenha `DEMO_MODE=true`.

1. Envie `/start` e `/admin` ao bot com a conta administradora.
2. Selecione **Cadastrar produto**. Informe categoria, nome, descrição e os dois preços inteiros, de 1 a 100.000 Stars.
3. Abra **Adicionar estoque**, selecione o produto e escolha **Adicionar estoque** nos detalhes.
4. Envie unidades fictícias, uma por linha, por exemplo:

   ```text
   DEMO-LICENCA-FICTICIA-001
   DEMO-LICENCA-FICTICIA-002
   ```

5. No menu principal, abra **Comprar produtos**, selecione a categoria e o produto e use **Comprar (DEMO)**.
6. Toque em **Simular pagamento — DEMO**. Não é criada nenhuma fatura Stars e não há cobrança.
7. A entrega automática aparece na conversa em até um ciclo da fila (15 segundos normalmente). Consulte também **Meus pedidos → Consultar minha entrega**.
8. Em outra conta, peça acesso em **Tornar-se revendedor**. Na conta administradora, analise em **Aprovar revendedores** e confirme a decisão. Novos pedidos usarão o preço de revenda.

**Nunca cadastre chaves, acessos ou links reais em produtos DEMO.** A separação é estrutural por produto; o conteúdo cadastrado é responsabilidade do administrador. DEMO consome somente estoque DEMO e não entra no faturamento real. O banco rejeita conteúdo idêntico já cadastrado em qualquer produto, inclusive unidades entregues; um lote com duplicatas é rejeitado por inteiro.

## 6. Ativar pagamentos reais em Telegram Stars

Pare o processo, altere `.env` e execute novamente:

```dotenv
DEMO_MODE=false
```

```zsh
python main.py
```

Cadastre **novos produtos reais** e adicione apenas unidades que você está autorizado a distribuir. Produtos DEMO permanecem no histórico e no painel, mas não aparecem no catálogo real. Não se converte produto DEMO em real. Não é necessário configurar token de provedor para Stars.

O fluxo implementado segue a [documentação oficial do Telegram Stars](https://core.telegram.org/bots/payments-stars) e o [sendInvoice do Aiogram](https://docs.aiogram.dev/en/dev-3.x/api/methods/send_invoice.html):

1. A compra cria ou reutiliza um pedido aberto e reserva uma unidade em transação `BEGIN IMMEDIATE`. O preço e o nome ficam registrados no pedido.
2. A fatura usa moeda `XTR`, um único preço inteiro em Stars, `provider_token=""` e payload aleatório vinculado ao pedido. O parâmetro de encaminhamento impede pagamento direto de cópias encaminhadas.
3. `pre_checkout_query` valida payload, comprador, moeda, total, modo, produto ativo e unidade reservada. A aprovação é persistida **antes** da resposta ao Telegram.
4. Apenas `successful_payment` válido transforma o pedido real em pago. O identificador `telegram_payment_charge_id` é único; confirmar novamente a mesma transação não entrega outro item nem soma faturamento novamente.
5. Pagamento e alocação definitiva do estoque são gravados juntos. A fila persistente envia o conteúdo e registra o envio.
6. Confirmações divergentes, desconhecidas ou cobranças adicionais ficam em **Pagamentos e reembolsos → requer análise**, sem entrega. O registro preserva a transação para conciliação/reembolso.

Comprovantes, fotos e mensagens de clientes **nunca** confirmam pagamentos. A simulação só funciona no modo DEMO e em pedidos DEMO. Confirmações de pedidos reais já aprovados ainda são processadas se o operador trocar o bot para DEMO enquanto aguardava o evento.

**A integração com a API foi verificada por testes locais com respostas simuladas. Não foi efetuada cobrança real nem validação ponta a ponta com um token de produção.** Antes de divulgar a loja, faça uma compra controlada com o seu bot e valide entrega, suporte e devolução. Esse teste real consome Stars; o DEMO local não comprova movimentação financeira.

## Reservas, cancelamentos e entrega única

- O mesmo usuário/produto tem no máximo um pedido aberto; há limite de cinco pedidos abertos por usuário.
- Pedidos **antes do checkout aprovado** expiram em 15 minutos ou podem ser cancelados pelo próprio comprador. Isso libera a unidade atomicamente.
- Pedidos **com checkout aprovado** não expiram e não podem ser cancelados pelo cliente. Uma confirmação pode chegar tarde: liberar essa unidade automaticamente permitiria vender o mesmo conteúdo a duas pessoas.
- Se o comprador abandonar o pagamento depois da aprovação, a unidade pode permanecer reservada. No MVP, esse caso exige conciliação pelo operador com o Telegram/suporte; não há botão que libere a reserva sem confirmação. Não edite o SQLite manualmente para forçar nova venda.
- Uma unidade é alocada definitivamente a **um único pedido**. Repetir evento de pagamento não aloca outra unidade. Mesmo com reembolso, ela não volta ao estoque.
- Falhas de rede ou reinícios não apagam entregas pendentes. A fila tenta novamente; depois de falha de envio, aguarda normalmente cinco minutos. Uma tentativa interrompida é recuperada após dois minutos.
- O comprador pode consultar novamente **o mesmo conteúdo** no próprio histórico. Outro usuário não tem acesso.
- SQLite e Telegram não participam da mesma transação. Se o Telegram aceitar a mensagem e a conexão cair antes da resposta ou o processo parar antes de registrar o envio, a tentativa seguinte pode reenviar **o mesmo conteúdo ao mesmo comprador**. O sistema garante exclusividade da unidade entre pedidos; não promete envio de mensagem exatamente uma vez.

## Administração e suporte

`/admin` abre os menus de produto, estoque, usuários, revendedores, pedidos, faturamento e pagamentos. As listas têm paginação. Usuários, pedidos e pagamentos também podem ser procurados por ID.

- **Editar produto:** nome, descrição, categoria e preços. Pedidos já criados mantêm nome/preço anteriores.
- **Desativar/reativar:** exige confirmação com validade de dois minutos e uso único. Desativação bloqueia novas compras/checkouts; preserva entregas de pagamentos cujo checkout já foi aprovado.
- **Gerenciar usuários:** consultar cadastro e conceder/remover revenda, com confirmação.
- **Aprovar revendedores:** decisão confirmada e registrada com ID do administrador.
- **Pagamentos e reembolsos:** consultar identificador da transação, pagador, pedido e status. Reembolso exige confirmação e usa `refundStarPayment`. O status permanece pendente em falhas de API e a operação é retomada após reinício. Erros permanentes exigem intervenção do operador.
- **Faturamento:** soma Stars confirmados e não reembolsados; separa devoluções e valores DEMO. Reembolsos solicitados saem do total confirmado. Não representa saldo disponível para saque, moeda fiduciária, lucro ou contabilidade fiscal.
- **Suporte / `/paysupport`:** coleta uma mensagem e encaminha aos administradores. O administrador responde com `/responder ID_NUMERICO mensagem`. O comando também verifica autorização. Com `SUPPORT_USERNAME` preenchido, aparece o contato direto adicional.
- **`/cancel`:** sai de um formulário; para cancelar um pedido, use o botão no próprio pedido. Não cancela pagamentos nem pedidos com checkout aprovado.
- **`/terms`:** apresenta as condições básicas e os dados guardados. Revise o texto compartilhado em `services/content.py` para adequar a operação à sua loja antes de vender publicamente.

O atendimento humano e a análise de disputas são responsabilidade do operador. Não existe aprovação de pagamento por comprovante nem botão de “marcar como pago”. Reembolsar não revoga automaticamente um código ou link que o comprador já recebeu; trate essa revogação com o emissor quando aplicável.

## Segurança e operação

- SQL parametrizado; campos dinâmicos de edição limitados por lista explícita.
- Chaves estrangeiras, WAL, transações de escrita e índices únicos; conexões fechadas por operação e SQLite executado com `asyncio.to_thread`.
- Acesso somente por conversa privada e ID numérico de usuário. Botões ocultos não substituem validação.
- Logs próprios registram IDs e classes de erro; não registram token, corpo das mensagens ou conteúdo do estoque. O token também é removido das mensagens de log de bibliotecas.
- `.env`, bancos, backups e ambiente virtual ignorados pelo Git. Banco com permissão `600`; processo usa `umask 077`. **O estoque é texto simples no disco**: proteja a conta Linux, o disco e os backups. A permissão do arquivo não é criptografia.
- Formulários e confirmações ficam em memória; após reinício, recomece-os. Usuários, pedidos, estoque, pagamentos, revendas e a fila de entrega ficam no SQLite.
- Polling sequencial adequado ao baixo volume do MVP. Uma falha persistente de escrita durante confirmação de pagamento suspende o processamento e repete a gravação; acompanhe os logs e resolva espaço/permissões do disco. O Telegram exige resposta de checkout em até 10 segundos, por isso não use este MVP como serviço de alto volume sem reavaliar a fila e a arquitetura.
- O Telegram retém updates por tempo limitado. Mantenha o bot online e faça conciliação de pagamentos após interrupções prolongadas. Não use `drop_pending_updates=True` nem apague o banco para “corrigir” um erro.
- Inicialização de esquema idempotente. Se encontrar um banco antigo incompatível, o programa interrompe sem apagá-lo. Preserve o original e use um novo `DATABASE_PATH` para testar; migração de bancos antigos não está incluída.

## Backup e restauração

Crie um backup consistente usando a API de backup do SQLite, inclusive se houver dados no WAL:

```zsh
python -m services.backup
```

O arquivo é criado em `backups/`, com data UTC e permissão `600`. Guarde cópia protegida em outro dispositivo. Não copie somente o `.sqlite3` enquanto o bot grava: arquivos WAL podem conter dados ainda não consolidados.

Para restaurar: pare o bot, preserve o banco atual e os arquivos auxiliares e defina `DATABASE_PATH` para uma **cópia restaurada em um novo caminho**, sem sobrescrever o banco anterior. Confira a integridade e concilie transações posteriores ao backup antes de reiniciar a loja. Restaurar backup antigo sem conciliação pode recolocar no estoque unidades já vendidas.

## Testes e verificações locais

Com `.venv` ativo:

```zsh
python -m unittest discover -v
```

```zsh
python -m compileall -q main.py config.py database.py handlers keyboards services tests
```

```zsh
python -m pip check
```

Os testes não exigem token real, `.env`, internet ou Stars. Usam bancos temporários e uma sessão falsa da API. Cobrem concorrência na última unidade, reservas, expiração, checkout, pagamentos repetidos/divergentes, exclusividade da entrega, recuperação após falha, separação DEMO/real, reembolso, autorização administrativa em callbacks e formulários, suporte e criação de produtos pelos handlers reais do Aiogram.

Também verificam o arranjo da tela inicial, a assinatura e a validade de `initData`, a configuração HTTPS, a API local do app e o bloqueio de acesso entre contas. Os testes HTTP usam apenas conexões locais. O JavaScript pode ter a sintaxe conferida com `node --check webapp/app.js`, se Node estiver instalado; Node não é necessário para executar a loja.

## Tela inicial e App da Loja

A tela inicial do bot usa mensagem HTML, saudação personalizada, bloco de instruções e o mesmo arranjo de botões da referência. Foram adaptados os rótulos para as funções existentes: **App da Loja**, **Ver Catálogo**, **Pagamentos / Meu Perfil**, **Meus Pedidos**, **Revendedores / Suporte**, **Como comprar / Regras** e **Voltar ao início**. O administrador recebe também seu atalho de administração.

As cores dos botões nativos são solicitadas com os estilos `primary`, `success` e `danger`. O tom exato, o fundo da mensagem e a tipografia nativa dependem do aplicativo/tema do Telegram; o bot não consegue impor cores hexadecimais nesses elementos. Clientes antigos podem ignorar os estilos. A Mini App tem seu próprio CSS responsivo baseado nas cores da referência.

### Prévia local, sem token

Para conhecer a interface sem configurar um bot:

```zsh
source .venv/bin/activate
python -m services.webapp --preview
```

Abra `http://127.0.0.1:8080` no navegador. Essa prévia usa **banco temporário e produtos fictícios**, explicitamente identificados, e não permite login, compras ou cobrança. Não modifica o banco da loja. Pare com `Ctrl+C`. Para outra porta, use `--port 8088`.

### App conectado ao bot

Ao executar `python main.py`, a Mini App usa **o mesmo banco e os mesmos produtos, pedidos, preços e reservas** do bot. Não há outro catálogo para manter. Sem `WEBAPP_URL`, o botão do chat explica a configuração pendente; o restante do bot funciona normalmente. O navegador local mostra somente a vitrine sem login.

Configure no `.env`:

```dotenv
WEBAPP_ENABLED=true
WEBAPP_HOST=127.0.0.1
WEBAPP_PORT=8080
WEBAPP_URL=https://SUA_URL_HTTPS
```

`WEBAPP_URL` deve ser a URL raiz, sem `/api`, caminho, query, fragmento ou credenciais. Ela precisa encaminhar para `http://127.0.0.1:8080` na sua máquina. Apenas colocar `localhost` no botão não permite que o Telegram no celular acesse o computador. Para desativar o servidor do app e usar apenas o bot, configure `WEBAPP_ENABLED=false`. Se a porta estiver ocupada, altere `WEBAPP_PORT` e ajuste o túnel.

O bot configura automaticamente o botão **App da Loja** na mensagem inicial e o botão de menu da conversa com a URL informada. Reinicie o bot e envie `/start` para receber a nova mensagem. Se alterar a URL, botões de mensagens antigas ainda apontarão para o endereço anterior. Opcionalmente configure a Main Mini App no @BotFather para expor também o atalho no perfil do bot; isso não é necessário para o botão inline funcionar.

### HTTPS gratuito para desenvolvimento com Cloudflare Quick Tunnel

Uma opção para testar sem comprar domínio é o [Quick Tunnel oficial da Cloudflare](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/). A URL é temporária, muda a cada execução do túnel e não tem garantia de disponibilidade; use para desenvolvimento, não como endereço permanente de uma loja em produção.

Se `cloudflared` ainda não estiver instalado, os comandos seguintes **adicionam o repositório oficial da Cloudflare ao APT e instalam o programa no sistema**, conforme as [instruções oficiais para Debian](https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/partials/cloudflare-one/tunnel/cloudflared-debian-install.mdx):

```zsh
sudo apt install curl ca-certificates
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
printf '%s\n' 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt update
sudo apt install cloudflared
```

Com o bot configurado, siga a sequência:

1. Deixe `WEBAPP_URL` vazio e execute `python main.py` no primeiro terminal. O app local será iniciado.
2. Em outro terminal, abra o túnel:

   ```zsh
   cloudflared tunnel --url http://127.0.0.1:8080
   ```

3. Copie a URL `https://...trycloudflare.com` exibida para `WEBAPP_URL` no `.env`.
4. **Mantenha o túnel aberto**, pare somente o bot e execute `python main.py` novamente para carregar a URL.
5. No Telegram, envie `/start` e toque em **App da Loja**. A autenticação será fornecida pelo próprio Telegram.

Esse comando torna a vitrine acessível pela URL pública. Perfil, pedidos, entregas e operações continuam exigindo autenticação assinada válida. Não cria webhook nem expõe arquivos do projeto. Encerrar o túnel interrompe o acesso remoto ao app; o bot continua funcionando por polling.

Não foi aberto túnel público nem publicado endereço automaticamente durante a implementação.

### Autenticação e pagamentos do app

- O front-end envia `Telegram.WebApp.initData` no cabeçalho `Authorization`. O servidor verifica HMAC com o token do bot, unicidade dos campos e validade de 15 minutos. Feche e reabra o app se a sessão expirar. Não confia em `initDataUnsafe`, IDs ou preços enviados pelo navegador.
- APIs privadas verificam o proprietário de cada pedido. A vitrine pública não revela conteúdo do estoque, payloads de pagamento ou dados de usuários. A sessão não é gravada em `localStorage` nem em cookies.
- A API limita o tamanho das requisições e aplica limites de frequência. Não habilita CORS, verifica a origem quando enviada pelo navegador e inclui CSP e cabeçalhos para impedir cache de dados privados. O servidor só escuta em loopback; access logs HTTP ficam desativados para não registrar dados de autenticação.
- O app exige aceite das regras antes de criar um pedido. O preço e a reserva são calculados no servidor. No modo real, a API cria um link oficial de fatura `XTR` e `Telegram.WebApp.openInvoice` abre a cobrança.
- **O retorno de `openInvoice` não confirma pagamento.** Apenas o handler `successful_payment` do bot confirma e libera a entrega, exatamente como nas compras pelo chat. A página de pedidos consulta o servidor a cada 15 segundos enquanto estiver aberta e visível.
- DEMO exige confirmação explícita adicional e só consome unidades DEMO. Não existe endpoint para aprovar pagamento real pelo navegador.
- As regras são compartilhadas entre app e bot em `services/content.py`. A administração continua exclusivamente no Telegram.

A autenticação e o fluxo de faturas seguem a [documentação oficial de Mini Apps](https://core.telegram.org/bots/webapps). Os testes de API usam sessão simulada e bancos temporários; não comprovam uma cobrança real. A revisão visual no navegador automatizado ficou indisponível no ambiente de implementação, portanto não foi afirmada equivalência visual exata com a referência.

## Limites do MVP

Sem painel administrativo web, processamento de produtos físicos, anexos/arquivos binários como entrega, estoque criptografado, cupons, carrinho com vários itens, conversão para reais, retirada de Stars, conciliação automática de todo o extrato ou escalabilidade de múltiplas instâncias. O processamento e a devolução oficiais seguem as condições do Telegram; consulte a [API oficial de pagamentos](https://core.telegram.org/bots/api#payments) antes de operar publicamente.
