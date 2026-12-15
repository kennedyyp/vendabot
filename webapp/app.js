/* Nenhum token, credencial de estoque ou identidade é persistido no navegador. */
(() => {
  'use strict';
  const tg = window.Telegram?.WebApp;
  const initData = tg?.initData || '';
  const app = document.querySelector('#app');
  const dialog = document.querySelector('#modal');
  const state = { store: null, me: null, view: 'home', catalogPage: 0, orderPage: 0, category: '', query: '', revision: 0 };

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) {
      if (name === 'class') node.className = value;
      else if (name.startsWith('on')) node.addEventListener(name.slice(2).toLowerCase(), value);
      else if (value !== false && value != null) node.setAttribute(name, value === true ? '' : String(value));
    }
    for (const child of children.flat(Infinity)) {
      if (child != null) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status; }
  }

  async function api(path, options = {}) {
    const headers = { Accept: 'application/json' };
    if (initData) headers.Authorization = `tma ${initData}`;
    if (options.body) headers['Content-Type'] = 'application/json';
    let response;
    try {
      response = await fetch(path, { ...options, headers, cache: 'no-store', credentials: 'omit' });
    } catch {
      throw new Error('Não foi possível conectar à loja. Confira sua conexão e tente novamente.');
    }
    const data = await response.json();
    if (!response.ok) throw new ApiError(data.error || 'Não foi possível concluir.', response.status);
    return data;
  }
  const post = (path, data = {}) => api(path, { method: 'POST', body: JSON.stringify(data) });
  const isDemo = () => state.store?.mode === 'demo';
  const money = amount => `${new Intl.NumberFormat('pt-BR').format(amount)} ${isDemo() ? 'Stars simulados' : 'Stars'}`;

  function modal(title, content, actions = []) {
    document.querySelector('#modal-title').textContent = title;
    document.querySelector('#modal-body').replaceChildren(...[content].flat());
    document.querySelector('#modal-actions').replaceChildren(...actions);
    if (!dialog.open) dialog.showModal();
  }
  function closeModal() { dialog.close(); }
  function info(title, message) {
    modal(title, el('p', { class: 'modal-copy' }, message), [button('Entendi', closeModal, 'secondary')]);
  }
  function report(error) { info('Não foi possível concluir', error.message || 'Tente novamente mais tarde.'); }
  async function busy(button, task) {
    button.disabled = true;
    button.classList.add('button-busy');
    try { await task(); } catch (error) { report(error); }
    finally { button.disabled = false; button.classList.remove('button-busy'); }
  }
  function button(text, task, style = '', attrs = {}) {
    return el('button', { type: 'button', class: `action-button ${style}`, ...attrs,
      onClick: event => busy(event.currentTarget, task) }, text);
  }
  function needsLogin() {
    if (state.store?.authenticated) return false;
    info('Abra pelo Telegram', state.store?.preview
      ? 'Esta é uma prévia local com produtos fictícios. Compras, perfil e pedidos só funcionam na loja aberta pelo bot no Telegram.'
      : 'Abra o App da Loja pelo botão do VendaBot no Telegram para acessar seus dados e comprar. No navegador, o catálogo funciona como vitrine.');
    return true;
  }
  function notice() {
    if (!state.store?.authenticated) {
      return el('div', { class: 'notice' }, state.store?.preview
        ? 'PRÉVIA LOCAL · Produtos fictícios. Sem login, cobrança ou compra.'
        : 'Vitrine no navegador. Abra pelo Telegram para comprar e acessar sua conta.');
    }
    return isDemo() ? el('div', { class: 'notice' }, 'MODO DEMO · Pagamentos simulados, sem cobrança real.') : null;
  }
  function heading(title, subtitle) {
    return [el('div', { class: 'page-title' }, el('h1', {}, title)),
      subtitle ? el('p', { class: 'page-subtitle' }, subtitle) : null];
  }
  function menuItem(icon, text, view, style = '', full = false) {
    return el('button', { type: 'button', class: `menu-button ${style} ${full ? 'full' : ''}`,
      onClick: () => navigate(view) }, el('span', { class: 'emoji', 'aria-hidden': 'true' }, icon), text);
  }
  function home() {
    const firstName = state.me?.first_name || (state.store?.preview ? 'visitante' : 'bem-vindo');
    const welcome = el('section', { class: 'welcome-card', 'aria-label': 'Bem-vindo à loja' },
      el('h1', { class: 'greeting' }, '👋 Olá, ', el('strong', {}, firstName), '!'),
      el('p', { class: 'payment-line' }, '💰 Pagamento: ', el('strong', {}, 'Telegram Stars')),
      el('div', { class: 'how-box' }, el('h2', {}, '🛒 COMO FUNCIONA　❞'),
        el('ol', {}, el('li', {}, 'Acesse o catálogo'), el('li', {}, 'Pague com Stars'), el('li', {}, 'Receba seu produto'))),
      el('p', { class: 'tip' }, '💡 ', el('code', {}, '/paysupport'), ' → ajuda com pagamentos'),
      el('p', { class: 'note-line' }, '📚 Entrega digital automática'),
      el('p', { class: 'note-line' }, '⚠️ Regras obrigatórias'),
      el('p', { class: 'choose' }, '👇 Escolha abaixo:'));
    const menu = el('section', { class: 'menu-grid', 'aria-label': 'Menu da loja' },
      menuItem('🚀', 'App da Loja', 'catalog', 'primary', true),
      menuItem('📋', 'Ver Catálogo', 'catalog', 'success', true),
      menuItem('💰', 'Pagamentos', 'payments'), menuItem('👤', 'Meu Perfil', 'profile'),
      menuItem('📦', 'Meus Pedidos', 'orders', '', true),
      menuItem('👥', 'Revendedores', 'reseller'), menuItem('💬', 'Suporte', 'support'),
      menuItem('📚', 'Como comprar', 'how'), menuItem('📜', 'Regras', 'rules'),
      menuItem('⬅️', 'Voltar ao início', 'home', 'danger return-button', true));
    app.replaceChildren(...[notice(), welcome, menu,
      el('p', { class: 'session-note' }, 'VendaBot · Produtos digitais autorizados', el('br'), 'Pagamentos por pedido. Sem carteira ou depósitos em reais.')].filter(Boolean));
  }
  function empty(title, description, icon = '📦') {
    return el('div', { class: 'empty-state' }, el('span', { class: 'empty-icon', 'aria-hidden': 'true' }, icon),
      el('h2', {}, title), el('p', {}, description), button('Ver catálogo', () => navigate('catalog'), 'secondary'));
  }
  function pager(page, hasNext, onChange) {
    return el('div', { class: 'pager' },
      el('button', { type: 'button', disabled: page === 0, onClick: () => onChange(page - 1) }, 'Anterior'),
      el('small', {}, `Página ${page + 1}`),
      el('button', { type: 'button', disabled: !hasNext, onClick: () => onChange(page + 1) }, 'Próxima'));
  }
  async function catalog(revision) {
    const params = new URLSearchParams({ page: state.catalogPage, q: state.query });
    if (state.category) params.set('category', state.category);
    const data = await api(`/api/catalog?${params}`);
    if (revision !== state.revision) return;
    const search = el('input', { type: 'search', class: 'search-field', placeholder: 'Buscar produtos', maxlength: 80,
      value: state.query, 'aria-label': 'Buscar produtos' });
    const form = el('form', { class: 'search-form', onSubmit: event => {
      event.preventDefault(); state.query = search.value.trim(); state.catalogPage = 0; navigate('catalog');
    } }, search, el('button', { type: 'submit' }, 'Buscar'));
    const categories = [{ id: '', name: 'Todos' }, ...data.categories];
    const chips = el('div', { class: 'category-list', 'aria-label': 'Filtrar por categoria' }, categories.map(c =>
      el('button', { type: 'button', class: String(c.id) === String(state.category) ? 'selected' : '',
        'aria-pressed': String(c.id) === String(state.category) ? 'true' : 'false', onClick: () => {
          state.category = c.id; state.catalogPage = 0; navigate('catalog');
        } }, c.name)));
    const products = data.products.map(p => el('article', { class: 'product-card' },
      el('span', { class: 'product-category' }, p.category_name), el('h2', {}, p.name),
      el('p', { class: 'product-description' }, p.description || 'Produto digital com entrega automática.'),
      el('div', { class: 'product-footer' }, el('div', {},
        el('span', { class: 'price' }, p.price, el('small', {}, isDemo() ? 'Stars DEMO' : 'Stars')),
        el('span', { class: 'stock-label' }, `${p.stock_count} ${p.stock_count === 1 ? 'unidade disponível' : 'unidades disponíveis'}`)),
      button(p.stock_count ? 'Comprar' : 'Sem estoque', () => purchase(p), '', { class: 'buy-button', disabled: !p.stock_count }))));
    app.replaceChildren(...[...heading('Catálogo', data.reseller ? 'Seus preços de revendedor já estão aplicados.' : 'Escolha seu produto. A entrega acontece após a confirmação.'), notice(), form, chips,
      products.length ? el('div', { class: 'product-list' }, products) : empty('Nenhum produto encontrado', 'Tente outra busca ou categoria. Se o catálogo estiver vazio, o administrador precisa cadastrar produtos e estoque.'),
      pager(state.catalogPage, data.has_next, page => { state.catalogPage = page; navigate('catalog'); })].filter(Boolean));
  }
  function purchase(product) {
    if (needsLogin()) return;
    const accepted = el('input', { type: 'checkbox' });
    const proceed = button(isDemo() ? 'Criar pedido DEMO' : 'Pagar com Stars', async () => {
      if (!accepted.checked) return;
      const data = await post('/api/orders', { product_id: product.id, accepted_terms: true });
      closeModal();
      if (data.invoice_url) openInvoice(data.invoice_url);
      else if (data.order.status === 'pending' && data.order.mode === 'demo') simulate(data.order);
      else { await navigate('orders'); info('Confira seu pedido', 'Este pedido já está em processamento. Consulte o status antes de tentar comprar novamente.'); }
    }, '', { disabled: true });
    accepted.addEventListener('change', () => { proceed.disabled = !accepted.checked; });
    const rulesLink = el('button', { type: 'button', class: 'action-button secondary', onClick: () => { closeModal(); navigate('rules'); } }, 'Ler regras');
    modal(product.name, [el('p', { class: 'modal-copy' }, `Uma unidade digital por ${money(product.price)}. `,
      isDemo() ? 'A próxima etapa será uma simulação identificada. Não haverá cobrança real.' : 'A fatura oficial será aberta no Telegram. O produto só será liberado após a confirmação do pagamento.'),
      el('label', { class: 'accept-label' }, accepted, 'Li e aceito as regras da loja e a entrega digital deste pedido.')], [rulesLink, proceed]);
  }
  function openInvoice(url) {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || parsed.hostname !== 't.me') throw new Error('Link de fatura inválido. Use /paysupport.');
    if (!tg?.openInvoice) throw new Error('Abra a loja em uma versão atualizada do Telegram para pagar. Seu pedido está salvo em Meus pedidos.');
    tg.openInvoice(url, () => {
      navigate('orders');
      // O callback do navegador não confirma pagamento nem libera estoque.
      info('Consulte o status do pedido', 'A confirmação é recebida diretamente do Telegram pelo bot. Se pagou, aguarde a atualização e a entrega na conversa.');
    });
  }
  function simulate(order) {
    modal('Simular pagamento — DEMO', el('p', { class: 'modal-copy' },
      `Pedido #${order.id}. Nenhuma cobrança será realizada. A simulação usa somente o estoque DEMO e não conta como faturamento.`), [
      button('Voltar', closeModal, 'secondary'), button('Confirmar simulação', async () => {
        await post(`/api/orders/${order.id}/simulate`, { confirm: true }); closeModal(); await navigate('orders');
        info('Simulação concluída', 'O conteúdo fictício está disponível no pedido. O bot também envia a entrega na conversa.');
      })]);
  }
  async function orders(revision) {
    if (needsLogin()) { home(); return; }
    const data = await api(`/api/orders?page=${state.orderPage}`);
    if (revision !== state.revision) return;
    const cards = data.orders.map(order => {
      const actions = [];
      if (order.status === 'pending') {
        if (order.mode === 'demo' && isDemo()) actions.push(button('Simular — DEMO', () => simulate(order)));
        if (order.mode === 'stars' && !isDemo()) actions.push(button('Pagar com Stars', async () => {
          const data = await post(`/api/orders/${order.id}/invoice`); openInvoice(data.invoice_url);
        }));
        actions.push(button('Cancelar', () => modal('Cancelar pedido?', el('p', { class: 'modal-copy' },
          `O pedido #${order.id} será cancelado e a unidade voltará ao estoque.`), [button('Voltar', closeModal, 'secondary'),
            button('Cancelar pedido', async () => { await post(`/api/orders/${order.id}/cancel`); closeModal(); await navigate('orders'); }, 'danger')]), 'secondary'));
      }
      if (order.status === 'paid') actions.push(button('Ver entrega', async () => {
        const data = await api(`/api/orders/${order.id}/delivery`);
        modal(data.mode === 'demo' ? 'Entrega DEMO — conteúdo fictício' : 'Sua entrega digital',
          el('pre', { class: 'delivery-content' }, data.content), [button('Fechar', closeModal, 'secondary')]);
      }, 'secondary'));
      return el('article', { class: 'order-card' }, el('div', { class: 'order-top' }, el('span', {}, `PEDIDO #${order.id}`),
        el('span', {}, order.mode === 'demo' ? 'DEMO' : 'TELEGRAM STARS')),
        el('h2', {}, order.product_name), el('p', { class: 'order-status' }, order.status_label),
        el('span', { class: 'subtle' }, `${order.total_stars} ${order.mode === 'demo' ? 'Stars simulados' : 'Stars'}`),
        order.status === 'checkout' ? el('p', { class: 'subtle' }, 'Reserva protegida. Aguarde a confirmação ou fale com o suporte; não repita a compra.') : null,
        el('div', { class: 'order-actions' }, actions));
    });
    app.replaceChildren(...[...heading('Meus pedidos', 'Acompanhe seu pagamento e consulte suas entregas.'), notice(),
      ...cards, !cards.length ? empty('Nenhum pedido nesta página', 'Seus pedidos aparecerão aqui após a primeira compra.') : null,
      pager(state.orderPage, data.has_next, page => { state.orderPage = page; navigate('orders'); })].filter(Boolean));
  }
  async function profile(revision) {
    if (needsLogin()) { home(); return; }
    const me = await api('/api/me');
    if (revision !== state.revision) return;
    state.me = me;
    app.replaceChildren(...heading('Meu perfil', 'Sua conta está vinculada ao seu ID do Telegram.'),
      el('section', { class: 'profile-card' }, el('div', { class: 'profile-avatar', 'aria-hidden': 'true' }, me.first_name.slice(0, 1).toUpperCase()),
        el('h2', {}, me.first_name), el('p', { class: 'profile-meta' }, me.username ? `@${me.username}` : 'Sem username público', el('br'),
          `ID: ${me.telegram_id}`, el('br'), me.is_reseller ? 'Revendedor aprovado' : 'Cliente'),
        el('div', { class: 'stats' }, [[me.summary.orders, 'Pedidos'], [me.summary.paid, 'Pagos'], [me.summary.open, 'Em aberto']].map(([value, label]) =>
          el('div', {}, el('strong', {}, value), el('small', {}, label))))),
      button('Consultar meus pedidos', () => navigate('orders'), 'secondary full-width'),
      el('p', { class: 'subtle' }, 'Não armazenamos saldo em reais nem acessamos o saldo da sua carteira de Stars. Cada compra tem uma fatura própria.'));
  }
  function textPage(title, text) {
    app.replaceChildren(...heading(title), el('section', { class: 'text-panel' },
      text.split('\n\n').map(paragraph => el('p', {}, paragraph))), button('Voltar ao início', () => navigate('home'), 'secondary full-width'));
  }
  function contactForm(type) {
    if (needsLogin()) { home(); return; }
    const reseller = type === 'reseller';
    if (reseller && state.me?.is_reseller) {
      textPage('Revendedores', 'Você já é revendedor aprovado. Seus preços especiais aparecem automaticamente no catálogo.'); return;
    }
    const textarea = el('textarea', { maxlength: reseller ? 500 : 1000, minlength: 3, required: true, id: 'request-message',
      placeholder: reseller ? 'Conte por que deseja revender nossos produtos…' : 'Informe o número do pedido e descreva o problema…' });
    const send = button(reseller ? 'Solicitar acesso de revendedor' : 'Enviar ao suporte', async () => {
      if (!textarea.reportValidity() || textarea.value.trim().length < 3) return;
      const data = await post(reseller ? '/api/reseller' : '/api/support', { message: textarea.value.trim() });
      await navigate('home'); info(reseller ? 'Solicitação registrada' : 'Mensagem enviada', reseller
        ? `Solicitação #${data.request_id}. Aguarde a análise do administrador.` : 'O suporte responderá pela conversa do bot no Telegram.');
    }, 'full-width');
    app.replaceChildren(...heading(reseller ? 'Seja revendedor' : 'Suporte', reseller
      ? 'Solicite acesso e tenha preços especiais após a aprovação.' : state.store.support_text),
      el('section', { class: 'text-panel' },
        el('p', {}, reseller ? 'O administrador analisará sua solicitação. A aprovação não exige pagamento pelo app.'
          : 'Não envie senhas, token ou códigos de produtos. Para pagamentos, você também pode usar /paysupport no bot.'),
        el('label', { for: 'request-message', class: 'form-label' }, reseller ? 'Sua justificativa' : 'Como podemos ajudar?'), textarea, send,
        !reseller && state.store.support_username ? el('p', { class: 'subtle' }, `Contato adicional: @${state.store.support_username}`) : null));
  }
  async function navigate(view) {
    if (['orders', 'profile', 'reseller', 'support'].includes(view) && needsLogin()) return;
    state.view = view;
    const revision = ++state.revision;
    document.querySelectorAll('[data-view]').forEach(b => {
      if (b.dataset.view === view) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    if (tg?.BackButton) {
      if (view === 'home') tg.BackButton.hide(); else tg.BackButton.show();
    }
    app.replaceChildren(el('div', { class: 'loading', role: 'status' }, 'Carregando…'));
    try {
      if (view === 'catalog') await catalog(revision);
      else if (view === 'orders') await orders(revision);
      else if (view === 'profile') await profile(revision);
      else if (view === 'reseller' || view === 'support') contactForm(view);
      else if (view === 'rules') textPage('Regras da loja', state.store.terms);
      else if (view === 'how') textPage('Como comprar', '1. Acesse o catálogo e escolha um produto digital disponível.\n\n2. Leia as regras e crie seu pedido. Pague pela fatura oficial do Telegram Stars. No modo DEMO, confirme a simulação identificada.\n\n3. Aguarde a confirmação. Sua entrega aparece no pedido e na conversa do bot.\n\nPrecisa de ajuda? Abra Suporte ou envie /paysupport ao bot.');
      else if (view === 'payments') textPage('Pagamentos', 'As compras são feitas com Telegram Stars (XTR), por pedido. O VendaBot não guarda saldo em reais, não recebe PIX e não acessa sua carteira de Stars.\n\nA fatura oficial aparece no Telegram. Apenas a confirmação recebida pelo bot libera o produto; comprovantes não confirmam pagamentos.\n\nNo modo DEMO, os valores são simulados e não há cobrança real.\n\nPara questões de pagamento ou reembolso, use Suporte ou /paysupport.');
      else home();
    } catch (error) {
      if (revision !== state.revision) return;
      app.replaceChildren(el('div', { class: 'empty-state' }, el('h2', {}, 'Não foi possível carregar'),
        el('p', { class: 'error-text' }, error.message), button('Tentar novamente', () => navigate(view), 'secondary')));
    }
    if (revision === state.revision) window.scrollTo({ top: 0, behavior: 'instant' });
  }
  async function bootstrap() {
    try {
      tg?.ready(); tg?.expand();
      if (tg?.isVersionAtLeast?.('6.1')) { tg.setHeaderColor('#0e1621'); tg.setBackgroundColor('#0e1621'); }
      state.store = await api('/api/store');
      if (state.store.authenticated) state.me = await api('/api/me');
      const badge = document.querySelector('#mode-badge');
      badge.textContent = state.store.preview ? 'PRÉVIA LOCAL' : (isDemo() ? 'MODO DEMO' : 'TELEGRAM STARS');
      badge.classList.toggle('demo', isDemo());
      await navigate('home');
    } catch (error) {
      app.replaceChildren(el('div', { class: 'empty-state' }, el('h1', {}, 'Loja indisponível'),
        el('p', {}, error.message), button('Tentar novamente', bootstrap, 'secondary')));
    }
  }
  document.querySelector('#modal-close').addEventListener('click', closeModal);
  dialog.addEventListener('click', event => { if (event.target === dialog) { const r = dialog.getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) closeModal(); } });
  document.querySelector('#brand-home').addEventListener('click', () => navigate('home'));
  document.querySelectorAll('[data-view]').forEach(b => b.addEventListener('click', () => navigate(b.dataset.view)));
  tg?.BackButton?.onClick(() => { if (dialog.open) closeModal(); else navigate('home'); });
  // Atualização silenciosa: o status vem do banco após o evento recebido pelo bot.
  window.setInterval(() => {
    if (state.view === 'orders' && state.store?.authenticated && !dialog.open &&
        document.visibilityState === 'visible' && !document.querySelector('.button-busy')) {
      const revision = ++state.revision;
      orders(revision).catch(() => {});
    }
  }, 15000);
  bootstrap();
})();
