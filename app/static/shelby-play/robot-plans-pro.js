/* Shelby Systems · Planos e clientes dos robôs (Master).
   Preço/limite, pacotes/consumo de créditos, banners e avisos editáveis
   aqui, sem código nem deploy, sincronizados com a área do cliente. */
(() => {
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const money = v => 'R$ ' + (v / 100).toFixed(2).replace('.', ',');
  const cents = v => Math.round(parseFloat(String(v).replace(',', '.')) * 100) || 0;
  const reais = v => (v / 100).toFixed(2).replace('.', ',');
  let data = null, loading = false, tab = 'planos';
  const TABS = [['planos','Planos'],['clientes','Clientes'],['coins','Shelby Coins'],['avisos','Avisos e banners'],['portal','Portal de autoatendimento']];

  function toast(t) {
    const el = document.querySelector('#toast');
    if (el) { el.textContent = t; el.classList.add('show'); setTimeout(() => el.classList.remove('show'), 4200); }
  }
  async function call(path, method = 'GET', body) {
    if (typeof api === 'function') return api(path, method, body);
    const r = await fetch(path, {method, headers: {'Content-Type': 'application/json'},
      body: body === undefined ? undefined : JSON.stringify(body)});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : 'Não foi possível concluir.');
    return j;
  }
  function planForm(p) {
    return `<form class="rp-plan" data-rp-plan="${p.id}">
      <h4>${esc(p.name)}</h4>
      <label>Nome<input name="name" maxlength="60" value="${esc(p.name)}" required></label>
      <div class="rp-row">
        <label>Lançamento (R$/mês)<input name="price_launch" inputmode="decimal" value="${reais(p.price_launch)}"></label>
        <label>Base (R$/mês)<input name="price_base" inputmode="decimal" value="${reais(p.price_base)}"></label>
      </div>
      <div class="rp-row">
        <label>Robôs ativos<input name="max_robots" type="number" min="1" max="20" value="${p.max_robots}"></label>
        <label>Grupos<input name="max_groups" type="number" min="1" max="500" value="${p.max_groups}"></label>
      </div>
      <label class="rp-check"><input type="checkbox" name="forwarding" ${p.forwarding ? 'checked' : ''}>
        <span>Encaminhamento entre canais incluso</span></label>
      <label class="rp-check"><input type="checkbox" name="active" ${p.active ? 'checked' : ''}>
        <span>Plano ativo para vender</span></label>
      <button type="submit" class="rp-primary">Salvar plano</button>
    </form>`;
  }
  function statusLabel(s) {
    if (!s) return 'Sem plano';
    const map = {active: 'Ativo', expired: 'Vencido', suspended: 'Suspenso', pending: 'Aguardando'};
    const exp = s.expires_at ? new Date(s.expires_at * 1000).toLocaleDateString('pt-BR') : '—';
    return `${esc(s.plan_name)} · ${map[s.status] || s.status} · vence ${exp}`;
  }
  function render() {
    const host = document.querySelector('#rp-plans');
    if (!host || !data) return;
    const pending = data.requests.filter(r => r.status === 'pending');
    host.innerHTML = `
    <div class="rp-head">
      <div><span class="rp-kicker">ÁREA DO CLIENTE DOS ROBÔS</span>
      <h3>Planos e clientes</h3>
      <p>Gestão separada dos bots: edite aqui e vale na hora na área do cliente, sem código nem deploy.
      Cliente entra em <b>${esc(location.origin)}/cliente</b> e só vê os robôs dele.</p></div>
    </div>
    <nav class="rp-tabs" aria-label="Área do cliente">
      ${TABS.map(([id,label]) => `<button type="button" data-rp-tab="${id}" class="${tab===id?'active':''}">${label}${id==='clientes'&&pending.length?` <b>${pending.length}</b>`:''}</button>`).join('')}
    </nav>
    ${tab === 'clientes' && pending.length ? `<section class="rp-box rp-pending"><h4>Pedidos aguardando sua conferência</h4>
      ${pending.map(r => `<div class="rp-line">
        <span><b>${esc(r.customer_name || 'Cliente')}</b> · ${r.kind === 'credits' ? r.coins + ' Shelby Coins' : esc(r.plan_name) + ' · ' + money(r.amount) + '/mês'}${r.kind === 'credits' ? ' · ' + money(r.amount) : ''}${r.email || r.phone ? `<br><small>${esc(r.email || '')}${r.email && r.phone ? ' · ' : ''}${esc(r.phone || '')}${r.source === 'public_checkout' ? ' · conta automática após liberar' : ''}</small>` : ''}</span>
        <span class="rp-actions">
          <button type="button" class="rp-primary small" data-rp-approve="${r.id}">${r.kind === 'credits' ? 'Liberar Shelby Coins' : 'Liberar 30 dias'}</button>
          <button type="button" class="rp-ghost small" data-rp-cancel="${r.id}">Cancelar</button>
        </span></div>`).join('')}
    </section>` : ''}
    ${tab === 'planos' ? `<div class="rp-plans">${data.plans.map(planForm).join('')}
      <form class="rp-plan rp-new" id="rp-new-plan">
        <h4>Novo plano</h4>
        <label>Nome<input name="name" maxlength="60" placeholder="Ex.: Premium" required></label>
        <div class="rp-row">
          <label>Lançamento (R$/mês)<input name="price_launch" inputmode="decimal" value="34,99"></label>
          <label>Base (R$/mês)<input name="price_base" inputmode="decimal" value="49,90"></label>
        </div>
        <div class="rp-row">
          <label>Robôs ativos<input name="max_robots" type="number" min="1" max="20" value="1"></label>
          <label>Grupos<input name="max_groups" type="number" min="1" max="500" value="3"></label>
        </div>
        <label class="rp-check"><input type="checkbox" name="forwarding"><span>Encaminhamento incluso</span></label>
        <label class="rp-check"><input type="checkbox" name="active" checked><span>Plano ativo</span></label>
        <button type="submit" class="rp-ghost">Criar plano</button>
      </form>
    </div>` : ''}
    ${tab === 'clientes' ? `<section class="rp-box">
      <h4>Liberar ou suspender cliente</h4>
      <form id="rp-sub-form">
        <div class="rp-row">
          <label>Cliente já cadastrado
            <select name="customer_id"><option value="">— novo cliente abaixo —</option>
            ${data.customers.map(c => `<option value="${c.customer_id}">${esc(c.name)} · ${esc(c.phone)} · ${statusLabel(c.subscription)}</option>`).join('')}
            </select></label>
          <label>Plano
            <select name="plan_id">${data.plans.map(p =>
              `<option value="${p.id}">${esc(p.name)} · ${money(p.price_launch || p.price_base)}/mês · ${p.max_robots} robô(s) · ${p.max_groups} grupos</option>`).join('')}
            </select></label>
        </div>
        <div class="rp-row">
          <label>Nome (cliente novo)<input name="name" maxlength="80" placeholder="Nome do cliente"></label>
          <label>Telefone com DDD (cliente novo)<input name="phone" inputmode="tel" placeholder="62 99999-9999"></label>
          <label>Dias<input name="days" type="number" min="1" max="3650" value="30"></label>
        </div>
        <div class="rp-actions">
          <button type="submit" class="rp-primary" name="action" value="activate">Liberar / renovar</button>
          <button type="submit" class="rp-ghost danger" name="action" value="suspend">Suspender</button>
        </div>
      </form>
      <h4 class="rp-sub">Clientes e robôs</h4>
      ${data.customers.filter(c => c.subscription || c.robots.length).length
        ? data.customers.filter(c => c.subscription || c.robots.length).map(c => `
        <div class="rp-line"><span><b>${esc(c.name)}</b> · ${esc(c.phone)}<br>
          <small>${statusLabel(c.subscription)} · grupos ${c.groups_used}${c.subscription ? ' de ' + c.subscription.max_groups_eff : ''} · ${c.credits || 0} Shelby Coins</small></span>
          <span class="rp-robots">${c.robots.length
            ? c.robots.map(id => {
                const r = data.robots.find(x => x.id === id);
                return `<span class="rp-chip">${esc(r ? r.name : '#' + id)}
                  <button type="button" title="Tirar deste cliente" data-rp-unassign="${id}" data-rp-customer="${c.customer_id}">×</button></span>`;
              }).join('')
            : '<small>sem robô vinculado</small>'}</span></div>`).join('')
        : '<p class="rp-muted">Nenhum cliente com plano de robô ainda.</p>'}
      <form id="rp-assign-form">
        <div class="rp-row">
          <label>Vincular robô existente ao cliente
            <select name="account_id">${data.robots.map(r =>
              `<option value="${r.id}">${esc(r.name)} · ${r.channel === 'telegram' ? 'Telegram' : 'WhatsApp'}${r.customer_id ? ' · já vinculado' : ''}</option>`).join('')}
            </select></label>
          <label>Cliente
            <select name="customer_id">${data.customers.map(c =>
              `<option value="${c.customer_id}">${esc(c.name)} · ${esc(c.phone)}</option>`).join('')}
            </select></label>
        </div>
        <button type="submit" class="rp-ghost">Vincular robô</button>
      </form>
    </section>` : ''}
    ${tab === 'coins' ? `<section class="rp-box">
      <h4>Shelby Coins — pacotes e consumo dos extras</h4><p class="rp-muted">Compra mínima do cliente: 250 Shelby Coins.</p>
      <div class="rp-plans">${(data.credit_packs || []).map(pk => `
        <form class="rp-plan" data-rp-pack="${pk.id}">
          <h4>${pk.coins} Shelby Coins</h4>
          <label>Shelby Coins<input name="coins" type="number" min="250" value="${pk.coins}"></label>
          <label>Preço (R$)<input name="price" inputmode="decimal" value="${reais(pk.price)}"></label>
          <label class="rp-check"><input type="checkbox" name="active" ${pk.active ? 'checked' : ''}>
            <span>Pacote ativo para vender</span></label>
          <button type="submit" class="rp-primary">Salvar pacote</button>
        </form>`).join('')}
        <form class="rp-plan rp-new" id="rp-new-pack">
          <h4>Novo pacote</h4>
          <label>Shelby Coins<input name="coins" type="number" min="250" value="250"></label>
          <label>Preço (R$)<input name="price" inputmode="decimal" value="29,90"></label>
          <label class="rp-check"><input type="checkbox" name="active" checked><span>Pacote ativo</span></label>
          <button type="submit" class="rp-ghost">Criar pacote</button>
        </form>
      </div>
      <form id="rp-costs-form">
        <div class="rp-row">
          <label>Extra de grupos: Shelby Coins<input name="groups_cost" type="number" min="0" value="${data.credit_costs.groups_cost}"></label>
          <label>Grupos extras<input name="groups_amount" type="number" min="1" value="${data.credit_costs.groups_amount}"></label>
          <label>+1 robô: Shelby Coins<input name="robot_cost" type="number" min="0" value="${data.credit_costs.robot_cost}"></label>
          <label>Encaminhamento: Shelby Coins<input name="forwarding_cost" type="number" min="0" value="${data.credit_costs.forwarding_cost}"></label>
        </div>
        <button type="submit" class="rp-primary">Salvar consumo dos extras</button>
      </form>
      <form id="rp-credit-adjust">
        <div class="rp-row">
          <label>Cliente
            <select name="customer_id">${data.customers.map(c =>
              `<option value="${c.customer_id}">${esc(c.name)} · ${c.credits || 0} Shelby Coins</option>`).join('')}</select></label>
          <label>Adicionar/remover Shelby Coins<input name="delta" type="number" value="10"></label>
        </div>
        <button type="submit" class="rp-ghost">Ajustar saldo do cliente</button>
      </form>
    </section>` : ''}
    ${tab === 'avisos' ? `<section class="rp-box">
      <h4>Banners do carrossel do cliente</h4>
      ${(data.banners || []).map(b => `
      <form class="rp-banner" data-rp-banner="${b.id}">
        <div class="rp-row">
          <label>Título<input name="title" maxlength="90" value="${esc(b.title)}"></label>
          <label>Texto<input name="text" maxlength="240" value="${esc(b.text)}"></label>
        </div>
        <div class="rp-row">
          <label>Botão<input name="cta_label" maxlength="40" value="${esc(b.cta_label)}"></label>
          <label>Abre a seção
            <select name="cta_section">${['inicio','robo','grupos','configurar','plano','creditos','renovar','suporte','perfil'].map(x =>
              `<option value="${x}" ${b.cta_section === x ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
          <label class="rp-check"><input type="checkbox" name="active" ${b.active ? 'checked' : ''}><span>Banner ativo</span></label>
        </div>
        <button type="submit" class="rp-ghost">Salvar banner</button>
      </form>`).join('')}
      <form id="rp-new-banner">
        <div class="rp-row">
          <label>Novo banner — título<input name="title" maxlength="90" required></label>
          <label>Texto<input name="text" maxlength="240"></label>
          <label>Botão<input name="cta_label" maxlength="40"></label>
          <label>Abre a seção
            <select name="cta_section">${['inicio','robo','grupos','configurar','plano','creditos','renovar','suporte','perfil'].map(x =>
              `<option value="${x}">${x}</option>`).join('')}</select></label>
        </div>
        <button type="submit" class="rp-ghost">Adicionar banner</button>
      </form>
    </section>
    <section class="rp-box">
      <h4>Avisos para clientes</h4>
      <p class="rp-muted">O aviso aparece quando o cliente abre a área dele; ele lê, fecha e vê o painel. Depois fica no sino para rever.</p>
      <form id="rp-notice-form">
        <div class="rp-row">
          <label>Para quem
            <select name="customer_id"><option value="">Todos os clientes</option>
            ${data.customers.map(c => `<option value="${c.customer_id}">${esc(c.name)} · ${esc(c.phone)}</option>`).join('')}</select></label>
          <label>Título<input name="title" maxlength="90" required></label>
        </div>
        <label>Mensagem<textarea name="text" rows="3" maxlength="600"></textarea></label>
        <button type="submit" class="rp-primary">Enviar aviso</button>
      </form>
      ${(data.notices || []).filter(n => n.active).map(n => `
      <div class="rp-line"><span><b>${esc(n.title)}</b>
        <small>${n.customer_id ? 'para ' + esc(n.customer_name || 'cliente') : 'para todos'} · ${new Date(n.created * 1000).toLocaleDateString('pt-BR')}</small></span>
        <button type="button" class="rp-ghost small" data-rp-notice-off="${n.id}">Desativar</button></div>`).join('')}
    </section>` : ''}
    ${tab === 'portal' ? '<div id="rp-portal"><p class="rp-muted">Carregando portal de autoatendimento…</p></div>' : ''}`;
    if (tab === 'portal' && window.shelbyPortalPage) {
      const host = document.querySelector('#rp-portal');
      if (host) window.shelbyPortalPage(host).catch(e => toast(e.message));
    }
  }
  async function load() {
    if (loading) return;
    loading = true;
    try { data = await call('/api/robot-plans'); render(); }
    catch (e) { toast(e.message); }
    finally { loading = false; }
  }
  // Área própria no menu Master, separada de Robôs de grupos:
  // nada de planos/clientes/coins misturados na página dos bots.
  window.shelbyClientAreaPage = async () => {
    const content = document.querySelector('#content');
    if (!content) return;
    content.innerHTML = '<section id="rp-plans"><p class="rp-muted">Carregando área do cliente…</p></section>';
    await load();
  };

  document.addEventListener('submit', async e => {
    const f = e.target;
    if (!f.closest || !f.closest('#rp-plans')) return;
    e.preventDefault();
    const fd = new FormData(f);
    try {
      if (f.dataset.rpPlan || f.id === 'rp-new-plan') {
        const body = {name: fd.get('name'), price_launch: cents(fd.get('price_launch')),
          price_base: cents(fd.get('price_base')), max_robots: Number(fd.get('max_robots')),
          max_groups: Number(fd.get('max_groups')), forwarding: !!fd.get('forwarding'),
          active: !!fd.get('active')};
        if (f.dataset.rpPlan) await call('/api/robot-plans/' + f.dataset.rpPlan, 'PUT', body);
        else await call('/api/robot-plans', 'POST', body);
        toast('Plano salvo. Já vale para os clientes.');
      } else if (f.id === 'rp-sub-form') {
        const action = (e.submitter && e.submitter.value) || 'activate';
        await call('/api/robot-subscriptions', 'POST', {
          customer_id: Number(fd.get('customer_id')) || null, name: fd.get('name') || '',
          phone: fd.get('phone') || '', plan_id: Number(fd.get('plan_id')),
          days: Number(fd.get('days') || 30), action});
        toast(action === 'suspend' ? 'Cliente suspenso e robô pausado.' : 'Plano liberado para o cliente.');
      } else if (f.id === 'rp-assign-form') {
        await call('/api/robot-subscriptions/' + fd.get('customer_id') + '/assign', 'POST',
          {account_id: Number(fd.get('account_id')), assign: true});
        toast('Robô vinculado ao cliente.');
      } else if (f.dataset.rpPack || f.id === 'rp-new-pack') {
        const body = {coins: Number(fd.get('coins')), price: cents(fd.get('price')),
          active: !!fd.get('active')};
        if (f.dataset.rpPack) await call('/api/robot-credit-packs/' + f.dataset.rpPack, 'PUT', body);
        else await call('/api/robot-credit-packs', 'POST', body);
        toast('Pacote de Shelby Coins salvo. Já vale para os clientes.');
      } else if (f.id === 'rp-costs-form') {
        await call('/api/robot-credit-costs', 'PUT', {
          groups_cost: Number(fd.get('groups_cost')), groups_amount: Number(fd.get('groups_amount')),
          robot_cost: Number(fd.get('robot_cost')), forwarding_cost: Number(fd.get('forwarding_cost'))});
        toast('Consumo dos extras salvo.');
      } else if (f.id === 'rp-credit-adjust') {
        const r = await call('/api/robot-credits/' + fd.get('customer_id') + '/adjust', 'POST',
          {delta: Number(fd.get('delta'))});
        toast('Saldo do cliente: ' + r.credits + ' Shelby Coins.');
      } else if (f.dataset.rpBanner || f.id === 'rp-new-banner') {
        const body = {title: fd.get('title'), text: fd.get('text') || '',
          cta_label: fd.get('cta_label') || '', cta_section: fd.get('cta_section') || '',
          active: f.id === 'rp-new-banner' ? true : !!fd.get('active')};
        if (f.dataset.rpBanner) await call('/api/robot-banners/' + f.dataset.rpBanner, 'PUT', body);
        else await call('/api/robot-banners', 'POST', body);
        toast('Banner salvo. Já aparece no carrossel do cliente.');
      } else if (f.id === 'rp-notice-form') {
        await call('/api/robot-notices', 'POST', {
          customer_id: Number(fd.get('customer_id')) || null,
          title: fd.get('title'), text: fd.get('text') || ''});
        toast('Aviso enviado. Aparece quando o cliente abrir a área dele.');
      } else return;
      await load();
    } catch (err) { toast(err.message); }
  });
  document.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.rpTab) { tab = b.dataset.rpTab; render(); try { window.scrollTo(0, 0); } catch (e) {} return; }
    try {
      if (b.dataset.rpApprove) {
        const decided = await call('/api/robot-requests/' + b.dataset.rpApprove + '/decide', 'POST', {approve: true, days: 30});
        toast(decided.account_email_queued
          ? 'Pedido liberado. Conta criada e acesso enviado ao e-mail do cliente.'
          : 'Pedido liberado e conta criada. Confira o e-mail/Brevo para enviar o acesso.');
        await load();
      } else if (b.dataset.rpCancel) {
        await call('/api/robot-requests/' + b.dataset.rpCancel + '/decide', 'POST', {approve: false});
        toast('Pedido cancelado.');
        await load();
      } else if (b.dataset.rpNoticeOff) {
        await call('/api/robot-notices/' + b.dataset.rpNoticeOff + '/off', 'POST', {});
        toast('Aviso desativado.');
        await load();
      } else if (b.dataset.rpUnassign) {
        await call('/api/robot-subscriptions/' + b.dataset.rpCustomer + '/assign', 'POST',
          {account_id: Number(b.dataset.rpUnassign), assign: false});
        toast('Robô desvinculado do cliente.');
        await load();
      }
    } catch (err) { toast(err.message); }
  });
})();
