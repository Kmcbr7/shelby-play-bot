/* Shelby Systems · Área do Cliente dos robôs, vinculada ao Master.
   Menu lateral com nomes completos; dashboard sem duplicar o menu:
   só plano mensal, créditos, uso, vencimento, banner e avisos.
   Status online dentro de Meu robô. Sem terminal, sem Master. */
(() => {
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const money = v => 'R$ ' + (v / 100).toFixed(2).replace('.', ',');
  let data = null, selectedId = null, section = 'inicio', groups = null, poll = null, bannerIdx = 0, bannerTimer = null, noticeShown = false;

  function toast(t) {
    const el = $('#cl-toast'); if (!el) return;
    el.textContent = t; el.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => el.hidden = true, 4200);
  }
  async function api(path, method = 'GET', body) {
    const opt = {method, credentials: 'same-origin', headers: {}};
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    const r = await fetch(path, opt);
    let j = {}; try { j = await r.json(); } catch (e) {}
    if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : 'Não foi possível concluir. Tente novamente.');
    return j;
  }
  const robot = () => (data.robots || []).find(r => r.id === selectedId) || data.robots[0] || null;
  const sub = () => data.subscription;
  const active = () => sub() && sub().status === 'active';

  async function load() {
    data = await api('/api/cliente/robos');
    if (!robot() && data.robots.length) selectedId = data.robots[0].id;
    if (robot()) selectedId = robot().id;
  }
  function statusLabel(r) {
    if (!r) return ['Sem robô ainda', 'Conecte seu primeiro robô para começar.'];
    if (!active()) return [sub() && sub().status === 'expired' ? 'Plano vencido' : 'Plano pausado',
      'Seu robô está pausado e a configuração guardada. Renove para voltar.'];
    const map = {connected: ['Online agora', 'Conectado e atuando nos seus grupos.'],
      paused: ['Pausado', 'Continua conectado, só parou de atuar nos grupos.'],
      stopped: ['Parado', 'Sessão guardada. Toque Ligar para voltar.'],
      qr_required: ['Aguardando QR Code', 'Escaneie o QR Code com o número do robô.'],
      code_required: ['Aguardando código', 'Digite o código no WhatsApp do número do robô.'],
      starting: ['Ligando…', 'Gerando a conexão, aguarde alguns segundos.'],
      offline: ['Desconectado', 'Toque Ligar ou conecte por QR Code / código.']};
    return map[r.status] || [r.status, ''];
  }
  const NAV = [
    ['inicio', 0, 'Dashboard'], ['robo', 1, 'Meu robô'], ['grupos', 2, 'Grupos'],
    ['configurar', 3, 'Configurar'], ['plano', 4, 'Meu plano'],
    ['creditos', 5, 'Shelby Coins'], ['renovar', 6, 'Renovar'], ['suporte', 7, 'Suporte'],
    ['perfil', 4, 'Meu perfil'],
  ];
  const icon = i => `<span class="cr-ico" style="background-position:${(i % 4) * 33.333}% ${Math.floor(i / 4) * 100}%" aria-hidden="true"></span>`;
  const unread = () => (data.notices || []).filter(n => !n.read).length;
  function shell(content) {
    const theme = (data.profile && data.profile.theme) || 'dark';
    return `<div class="cr-shell" data-theme="${theme}">
      <aside class="cr-side">
        <div class="cr-brand"><img src="/static/shelby-play/login-robo.webp" alt="">
          <span><b>SHELBY</b> SYSTEMS<small>ÁREA DO CLIENTE</small></span></div>
        <nav>${NAV.map(([id, ico, label]) => `
          <button type="button" class="${section === id ? 'active' : ''}" data-cr-section="${id}">
            ${icon(ico)}<span>${label}</span></button>`).join('')}
        </nav>
        <button type="button" class="cr-bell" data-cr-section="avisos" aria-label="Avisos">
          <span aria-hidden="true">♧</span><span>Avisos</span>
          ${unread() ? `<i>${unread()}</i>` : ''}</button>
        <div class="cr-side-foot">${esc((data.profile && data.profile.display_name) || 'Cliente')}
          <small>${sub() ? 'Plano ' + esc(sub().plan_name) : 'Sem plano ativo'}</small></div>
      </aside>
      <div class="cr-main">${content}</div>
      ${!noticeShown && unread() ? `<div class="cr-modal" role="dialog" aria-modal="true" aria-label="Avisos da Shelby">
        <div class="cr-modal-card">
          <span class="cr-kicker">AVISO SHELBY SYSTEMS</span>
          ${noticesBox(50)}
          <button type="button" class="cr-primary" id="cr-notice-close">Li, fechar e ver meu painel</button>
        </div></div>` : ''}
    </div>`;
  }
  function usage(label, used, max) {
    const pct = max ? Math.min(100, used / max * 100) : 0;
    return `<div class="cr-usage"><span>${label}</span><b>${used} de ${max || '—'}</b>
      <span class="cr-bar"><i style="width:${pct}%"></i></span></div>`;
  }
  function banner() {
    const list = data.banners || [];
    if (!list.length) return '';
    const b = list[bannerIdx % list.length];
    return `<section class="cr-banner" aria-label="Novidades Shelby">
      <span class="cr-kicker">SHELBY SYSTEMS</span>
      <h3>${esc(b.title)}</h3><p>${esc(b.text)}</p>
      ${b.cta_label && b.cta_section
        ? `<button type="button" class="cr-primary cr-auto" data-cr-section="${esc(b.cta_section)}">${esc(b.cta_label)}</button>` : ''}
      <div class="cr-dots">${list.map((_, i) =>
        `<button type="button" class="${i === bannerIdx % list.length ? 'active' : ''}"
          data-cr-banner="${i}" aria-label="Banner ${i + 1}"></button>`).join('')}</div>
    </section>`;
  }
  function noticesBox(limit) {
    const list = (data.notices || []).slice(0, limit || 50);
    if (!list.length) return '<p class="cr-muted">Nenhum aviso por aqui.</p>';
    return list.map(n => `<article class="cr-notice ${n.read ? '' : 'unread'}">
      <b>${esc(n.title)}</b><small>${new Date(n.created * 1000).toLocaleDateString('pt-BR')}</small>
      <p>${esc(n.text)}</p>
      ${n.read ? '' : `<button type="button" class="cr-ghost" data-cr-read="${n.id}">Marcar como lido</button>`}
    </article>`).join('');
  }
  function home() {
    const s = sub();
    const days = s && s.expires_at ? Math.max(0, Math.ceil((s.expires_at - Date.now() / 1000) / 86400)) : null;
    const price = s ? (data.plans.find(p => p.id === s.plan_id) || {}) : {};
    const warn = !s ? 'Você ainda não tem plano de robô ativo. Escolha um em Renovar.'
      : s.status === 'expired' ? 'Seu plano venceu e o robô foi pausado, com a configuração guardada. Renove para voltar.'
      : s.status !== 'active' ? 'Seu plano está suspenso. Fale com a equipe em Suporte.'
      : days !== null && days <= 7 ? `Seu plano vence em ${days} dia(s). Renove para não pausar.` : '';
    return `${banner()}
    ${warn ? `<p class="cr-warn" role="alert">${esc(warn)}</p>` : ''}
    <div class="cr-duo">
      <section class="cr-box cr-planbox">
        <span class="cr-kicker">PLANO MENSAL</span>
        <h3>${s ? esc(s.plan_name) : 'Sem plano'}</h3>
        <p class="cr-price">${s ? money(price.price_launch || price.price_base || 0) + '<small>/mês</small>' : '—'}</p>
        <p class="cr-muted">${s ? (s.status === 'expired' ? 'Venceu' : 'Vence') +
          (days === null ? '' : ` em ${days} dia(s)`) : 'Contrate para começar'}</p>
        ${usage('Grupos', data.groups_used, s ? s.max_groups_eff : 0)}
        ${usage('Robôs', data.robots.length, s ? s.max_robots_eff : 0)}
        <button type="button" class="cr-primary" data-cr-section="renovar">Renovar plano</button>
      </section>
      <section class="cr-box cr-planbox">
        <span class="cr-kicker">SHELBY COINS</span>
        <h3>${data.credits || 0} <small>coins</small></h3>
        <p class="cr-muted">Para extras, quando precisar: mais grupos, outro robô ou encaminhamento.</p>
        <button type="button" class="cr-primary" data-cr-section="creditos">Comprar Shelby Coins</button>
        <button type="button" class="cr-ghost cr-wide" data-cr-section="robo">Meu robô</button>
      </section>
    </div>
    <p class="cr-fine">Renovação e Shelby Coins conferidos pela equipe — o Pix automático ainda não está ligado.</p>`;
  }
  function back(title) {
    return `<h3 class="cr-section-title">${title}</h3>`;
  }
  function robotPicker() {
    if (data.robots.length < 2) return '';
    return `<div class="cr-chips">${data.robots.map(r =>
      `<button type="button" class="${r.id === selectedId ? 'active' : ''}" data-cr-robot="${r.id}">${esc(r.name)}</button>`).join('')}</div>`;
  }

  function showcase() {
    const s = sub();
    const atLimit = !active() || (s && data.robots.length >= s.max_robots_eff);
    const cards = (data.catalog || []).map(m => {
      const locked = atLimit || (m.profile === 'zapgram' && !(s && s.forwarding_eff));
      return `<section class="cr-plan-card ${locked ? 'cr-locked' : ''}">
        <span class="cr-kicker">${esc(m.channel === 'telegram' ? 'TELEGRAM' : 'WHATSAPP')}</span>
        <img class="cr-robot-photo" src="${esc(m.image || '')}" alt="${esc(m.name)}" loading="lazy">
        <h4>${esc(m.name)}</h4><p class="cr-muted">${esc(m.description || '')}</p>
        ${locked ? `<p class="cr-lock">🔒 Bloqueado — pagou, usou</p>
          <button type="button" class="cr-primary" data-cr-section="creditos">Liberar com Shelby Coins</button>
          <button type="button" class="cr-ghost cr-wide" data-cr-section="renovar">Subir de plano</button>`
        : '<p class="cr-lock cr-open">Disponível no seu plano</p>'}
      </section>`;
    }).join('');
    return `<section class="cr-box"><h4>Outros robôs Shelby</h4>
      <p class="cr-muted">Veja todos os modelos. Robô incluso no plano não consome Shelby Coins; extra só libera pagando.</p>
      <div class="cr-plans">${cards}</div></section>`;
  }
  function createBox() {
    const s = sub();
    if (!active()) return `<section class="cr-box"><h4>Contratar robô</h4>
      <p class="cr-muted">Escolha um plano em Renovar. A equipe confere e libera aqui na sua área.</p></section>${showcase()}`;
    if (data.robots.length >= s.max_robots_eff) return `<section class="cr-box"><h4>Limite do plano</h4>
      <p class="cr-muted">Seu plano ${esc(s.plan_name)} permite ${s.max_robots_eff} robô(s). Use Shelby Coins para um extra ou suba de plano.</p></section>${showcase()}`;
    const models = data.catalog.filter(m => m.profile !== 'zapgram' || s.forwarding_eff);
    return `<section class="cr-box"><h4>Adicionar robô</h4>
      <label>Modelo</label>
      <select id="cr-new-profile">${models.map(m =>
        `<option value="${m.profile}">${esc(m.name)} · ${m.channel === 'telegram' ? 'Telegram' : 'WhatsApp'}</option>`).join('')}</select>
      <p class="cr-muted" id="cr-new-desc"></p>
      <div id="cr-new-token" hidden><label>Token do BotFather</label>
        <input id="cr-token" placeholder="Cole o token do seu bot" autocomplete="off"></div>
      <button type="button" class="cr-primary" id="cr-create">Criar meu robô</button></section>${showcase()}`;
  }
  function viewRobo() {
    const r = robot();
    if (!r) return `${back('Meu robô')}${createBox()}`;
    const [title, subTitle] = statusLabel(r);
    const cfg = r.config || {};
    const models = data.catalog.filter(m => m.channel === 'whatsapp');
    return `${back('Meu robô')}${robotPicker()}
    <section class="cr-box">
      <span class="cr-kicker">${esc(r.channel === 'telegram' ? 'TELEGRAM' : 'WHATSAPP')}</span>
      <h4>${esc(r.name)}</h4>
      <p class="cr-status"><i class="cr-dot ${r.status === 'connected' && active() ? 'on' : ''}"></i><b>${esc(title)}</b> · ${esc(subTitle)}</p>
      ${r.qr ? `<div class="cr-qr"><img alt="QR Code para conectar" src="${esc(r.qr.startsWith('data:') ? r.qr : 'data:image/png;base64,' + r.qr)}">
        <p class="cr-muted">WhatsApp do número do robô › Aparelhos conectados › Conectar aparelho.</p></div>` : ''}
      ${r.pair_code ? `<div class="cr-pair"><small>Código de pareamento</small><strong>${esc(r.pair_code)}</strong>
        <button type="button" class="cr-ghost" id="cr-copy-pair">Copiar código</button></div>` : ''}
      <div class="cr-actions">
        <button type="button" class="cr-primary" data-cr-action="connect">Ligar / QR Code</button>
        ${r.channel === 'whatsapp' ? `<button type="button" class="cr-ghost" data-cr-action="pair">Por código</button>` : ''}
        <button type="button" class="cr-ghost" data-cr-action="pause">Pausar</button>
        <button type="button" class="cr-ghost" data-cr-action="resume">Retomar</button>
        <button type="button" class="cr-ghost" data-cr-action="restart">Reiniciar</button>
        <button type="button" class="cr-ghost" data-cr-action="stop">Parar</button>
        <button type="button" class="cr-ghost danger" data-cr-action="disconnect">Desconectar</button>
      </div>
      <div id="cr-pair-box" hidden>
        <label>Número do robô com DDI e DDD</label>
        <input id="cr-pair-phone" inputmode="tel" placeholder="5562999998888" value="${esc(cfg.bot_number || '')}">
        <button type="button" class="cr-primary" id="cr-pair-send">Gerar código</button>
      </div>
    </section>
    ${r.channel === 'whatsapp' ? `<section class="cr-box"><h4>Trocar de modelo sem desconectar</h4>
      <p class="cr-muted">Mesmo número conectado, mesmos grupos. Só muda o modelo e o menu.</p>
      <select id="cr-switch-profile">${models.map(m =>
        `<option value="${m.profile}" ${m.profile === cfg.profile ? 'selected' : ''}>${esc(m.name)}</option>`).join('')}</select>
      <button type="button" class="cr-ghost cr-wide" id="cr-switch">Trocar neste número</button></section>` : ''}
    ${createBox()}`;
  }
  function viewGrupos() {
    const r = robot();
    if (!r) return `${back('Grupos')}<section class="cr-box"><p class="cr-muted">Crie seu robô primeiro em Meu robô.</p></section>`;
    const s = sub();
    const list = groups === null ? '<p class="cr-muted">Carregando grupos…</p>'
      : groups.length ? groups.map(g => `<label class="cr-group">
          <input type="checkbox" value="${esc(g.peer)}" ${g.protected ? 'checked' : ''}>
          <span><b>${esc(g.name || g.peer)}</b><small>${g.available ? 'Robô está neste grupo' : 'Indisponível agora'}</small></span>
        </label>`).join('')
      : '<p class="cr-muted">Nenhum grupo encontrado ainda. Conecte o robô, coloque ele nos grupos como admin e toque Atualizar lista.</p>';
    return `${back('Grupos')}${robotPicker()}
    <section class="cr-box">
      <p class="cr-muted">Marque onde <b>${esc(r.name)}</b> atua. Seu plano permite
      <b>${s ? s.max_groups_eff : 0} grupos</b> no total — usando ${data.groups_used}.</p>
      <div class="cr-group-list">${list}</div>
      <div class="cr-actions">
        <button type="button" class="cr-ghost" id="cr-groups-refresh">Atualizar lista</button>
        <button type="button" class="cr-primary" id="cr-groups-save">Salvar grupos</button>
      </div>
    </section>`;
  }
  function viewConfigurar() {
    const r = robot();
    if (!r) return `${back('Configurar')}<section class="cr-box"><p class="cr-muted">Crie seu robô primeiro em Meu robô.</p></section>`;
    const cfg = r.config || {};
    const admins = (cfg.authorized_admins || []).map(a => `${a.name} - ${a.number}`).join('\n');
    const zap = (cfg.settings || {}).zapgram || {};
    return `${back('Configurar')}${robotPicker()}
    <form class="cr-box" id="cr-config-form">
      <label>Nome do robô</label><input name="name" maxlength="80" value="${esc(r.name)}">
      <label>Prefixo dos comandos</label><input name="prefix" maxlength="3" value="${esc(cfg.prefix || '!')}">
      <label>Nome do dono</label><input name="owner_name" maxlength="80" value="${esc(cfg.owner_name || '')}">
      <label>Número do dono (DDI + DDD)</label><input name="owner_number" inputmode="tel" value="${esc(cfg.owner_number || '')}">
      <label>Número do robô (DDI + DDD)</label><input name="bot_number" inputmode="tel" value="${esc(cfg.bot_number || '')}">
      <label>Admins autorizados (um por linha: nome - número)</label>
      <textarea name="authorized_admins" rows="3" placeholder="Nome do cliente - 5562999998888">${esc(admins)}</textarea>
      <div class="cr-toggles">
        ${[['antilink', 'Bloquear links'], ['welcome', 'Boas-vindas'], ['antispam', 'Anti-spam'], ['interactions', 'Interações']]
          .map(([k, label]) => `<label class="cr-toggle"><input type="checkbox" name="${k}" ${cfg[k] ? 'checked' : ''}><span>${label}</span></label>`).join('')}
      </div>
      ${cfg.profile === 'zapgram' ? `
      <h4>Encaminhamento</h4>
      <label>Grupo/canal de origem no Telegram (ID)</label>
      <input name="zap_source" value="${esc(zap.source || '')}" placeholder="-1001234567890">
      <label>Destinos no Telegram (um ID por linha)</label>
      <textarea name="zap_telegram_dests" rows="2">${esc((zap.telegram_dests || []).join('\n'))}</textarea>
      <label>Robô de WhatsApp que envia</label>
      <select name="zap_whatsapp_account_id">
        <option value="0">Não enviar ao WhatsApp</option>
        ${data.robots.filter(x => x.channel === 'whatsapp').map(x =>
          `<option value="${x.id}" ${Number(zap.whatsapp_account_id) === x.id ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}
      </select>
      <label>Grupos de WhatsApp destino (um ID por linha)</label>
      <textarea name="zap_whatsapp_dests" rows="2">${esc((zap.whatsapp_dests || []).join('\n'))}</textarea>
      <label>Topo da mensagem</label><input name="zap_header" maxlength="500" value="${esc(zap.header || '')}">
      <label>Rodapé da mensagem</label><input name="zap_footer" maxlength="500" value="${esc(zap.footer || '')}">
      <label class="cr-toggle"><input type="checkbox" name="zap_block_links" ${zap.block_links ? 'checked' : ''}><span>Remover links ao encaminhar</span></label>` : ''}
      <button type="submit" class="cr-primary">Salvar configuração</button>
    </form>`;
  }
  function planCards(actionLabel) {
    return `<div class="cr-plans">${data.plans.map(p => `
      <section class="cr-plan-card ${sub() && sub().plan_id === p.id ? 'current' : ''}">
        <span class="cr-kicker">${esc(p.name.toUpperCase())}</span>
        <strong>${money(p.price_launch || p.price_base)}<small>/mês</small></strong>
        ${p.price_base && p.price_launch && p.price_base !== p.price_launch
          ? `<p class="cr-muted">Lançamento · depois ${money(p.price_base)}/mês</p>` : ''}
        <ul>
          <li>${p.max_robots} robô(s) ativo(s)</li>
          <li>Até ${p.max_groups} grupos</li>
          <li>${p.forwarding ? 'Encaminhamento entre canais incluso' : 'Proteção e interações nos grupos'}</li>
        </ul>
        <button type="button" class="cr-primary" data-cr-renew="${p.id}">${actionLabel}</button>
      </section>`).join('')}</div>
      <p class="cr-fine">${esc(data.payment_note)}</p>`;
  }
  function viewPlano() {
    const s = sub();
    if (!s) return `${back('Meu plano')}<section class="cr-box">
      <p class="cr-muted">Você ainda não tem plano de robô. Escolha um em Renovar.</p></section>${planCards('Quero este plano')}`;
    const expires = s.expires_at ? new Date(s.expires_at * 1000).toLocaleDateString('pt-BR') : '—';
    const status = {active: 'Ativo', expired: 'Vencido', suspended: 'Suspenso', pending: 'Aguardando liberação'}[s.status] || s.status;
    return `${back('Meu plano')}
    <section class="cr-box">
      <span class="cr-kicker">PLANO ATUAL</span>
      <h4>${esc(s.plan_name)} · ${status}</h4>
      <ul class="cr-limits">
        <li>Validade: <b>${expires}</b>${s.status === 'active' ? ` (${s.days_left} dias)` : ''}</li>
        <li>Robôs: <b>${data.robots.length} de ${s.max_robots_eff}</b></li>
        <li>Grupos: <b>${data.groups_used} de ${s.max_groups_eff}</b></li>
        <li>Encaminhamento entre canais: <b>${s.forwarding_eff ? 'incluso' : 'não incluso'}</b></li>
        <li>Shelby Coins: <b>${data.credits || 0} Shelby Coins</b></li>
      </ul>
      <p class="cr-muted">Precisa de mais robôs ou grupos? Use Shelby Coins para extras ou suba de plano em Renovar.</p>
    </section>`;
  }
  function viewRenovar() {
    return `${back('Renovar')}
    <p class="cr-muted">Escolha o plano e envie o pedido. A equipe confere o pagamento e libera aqui na sua área.</p>
    ${planCards(sub() && sub().status === 'active' ? 'Pedir este plano' : 'Renovar neste plano')}`;
  }
  function viewCreditos() {
    const costs = data.credit_costs || {};
    const ex = (sub() && sub().extras) || {};
    const extraBtn = (kind, label, cost) => `<div class="cr-line"><span><b>${label}</b>
      <small>${ex[kind] ? 'ativo até ' + new Date(ex[kind] * 1000).toLocaleDateString('pt-BR') : 'por 30 dias'} · ${cost} Shelby Coins</small></span>
      <button type="button" class="cr-ghost" data-cr-extra="${kind}">Usar Shelby Coins</button></div>`;
    return `${back('Shelby Coins')}
    <section class="cr-box"><span class="cr-kicker">SEU SALDO</span>
      <h4>${data.credits || 0} Shelby Coins</h4>
      <p class="cr-muted">Shelby Coins são só para extras. O plano mensal continua sendo a base. Compra mínima: 250 Shelby Coins.</p>
      ${extraBtn('groups', `+${costs.groups_amount || 2} grupos`, costs.groups_cost || 5)}
      ${extraBtn('robots', '+1 robô ativo', costs.robot_cost || 10)}
      ${extraBtn('forwarding', 'Encaminhamento entre canais', costs.forwarding_cost || 10)}
    </section>
    <div class="cr-plans">${(data.credit_packs || []).filter(p => p.coins >= 250).map(p => `
      <section class="cr-plan-card"><span class="cr-kicker">PACOTE</span>
        <strong>${p.coins}<small> Shelby Coins</small></strong>
        <p class="cr-muted">${money(p.price)}</p>
        <button type="button" class="cr-primary" data-cr-buy-credits="${p.id}">Comprar Shelby Coins</button>
      </section>`).join('')}</div>
    <p class="cr-fine">${esc(data.payment_note)}</p>`;
  }
  function viewAvisos() {
    return `${back('Avisos')}<section class="cr-box">${noticesBox(50)}</section>`;
  }
  function viewPerfil() {
    const prof = data.profile || {};
    return `${back('Meu perfil')}
    <form class="cr-box" id="cr-profile-form">
      <label>Nome que aparece na sua área</label>
      <input name="display_name" maxlength="80" value="${esc(prof.display_name || '')}">
      <label>Tema do painel</label>
      <div class="cr-theme">
        <button type="button" class="${prof.theme !== 'light' ? 'active' : ''}" data-cr-theme="dark">Escuro premium</button>
        <button type="button" class="${prof.theme === 'light' ? 'active' : ''}" data-cr-theme="light">Claro premium</button>
      </div>
      <button type="submit" class="cr-primary">Salvar perfil</button>
      <p class="cr-muted">O tema fica salvo na sua conta e vale neste e em outros aparelhos.</p>
    </form>`;
  }
  function render() {
    const v = $('#cl-view'); if (!v || !data) return;
    document.querySelectorAll('.cl-tabs button').forEach(b =>
      b.classList.toggle('active', b.dataset.tab === 'robos'));
    const content = section === 'robo' ? viewRobo()
      : section === 'grupos' ? viewGrupos()
      : section === 'configurar' ? viewConfigurar()
      : section === 'plano' ? viewPlano()
      : section === 'creditos' ? viewCreditos()
      : section === 'avisos' ? viewAvisos()
      : section === 'perfil' ? viewPerfil()
      : section === 'renovar' ? viewRenovar()
      : home();
    v.innerHTML = shell(content);
    clearInterval(bannerTimer);
    if (section === 'inicio' && (data.banners || []).length > 1) {
      bannerTimer = setInterval(() => { bannerIdx++; if (section === 'inicio') render(); }, 6000);
    }
    const sel = $('#cr-new-profile');
    if (sel) {
      const sync = () => {
        const m = data.catalog.find(x => x.profile === sel.value);
        $('#cr-new-desc').textContent = m ? m.description : '';
        $('#cr-new-token').hidden = !(m && m.channel === 'telegram');
      };
      sel.onchange = sync; sync();
    }
    clearInterval(poll);
    const r = robot();
    if (section === 'robo' && r && (r.qr || r.pair_code || r.status === 'starting' || r.pending)) {
      poll = setInterval(async () => {
        try { await load(); if (section === 'robo') render(); } catch (e) { clearInterval(poll); }
      }, 3000);
    }
  }
  async function open() {
    const v = $('#cl-view'); if (!v) return;
    v.innerHTML = '<section class="cr-box cr-center"><p>Carregando seus robôs…</p></section>';
    try { await load(); section = 'inicio'; render(); }
    catch (e) { v.innerHTML = `<section class="cr-box cr-center"><p>${esc(e.message)}</p></section>`; }
  }
  function ensureTab() {
    const nav = document.querySelector('.cl-tabs');
    if (!nav || nav.querySelector('[data-tab="robos"]')) return;
    const b = document.createElement('button');
    b.dataset.tab = 'robos'; b.textContent = 'Meus robôs';
    nav.insertBefore(b, nav.children[1] || null);
  }
  new MutationObserver(ensureTab).observe(document.body, {childList: true, subtree: true});
  ensureTab();

  document.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    try {
      if (b.dataset.tab === 'robos') { e.preventDefault(); await open(); }
      else if (b.dataset.crSection) {
        section = b.dataset.crSection;
        if (section === 'suporte') {
          const tab = document.querySelector('.cl-tabs [data-tab="suporte"]');
          if (tab) tab.click();
          return;
        }
        if (section === 'grupos' && robot()) {
          groups = null; render();
          groups = await api(`/api/cliente/robos/${robot().id}/groups`);
        }
        render();
      }
      else if (b.dataset.crRobot) { selectedId = Number(b.dataset.crRobot); groups = null; render(); }
      else if (b.dataset.crAction) {
        const action = b.dataset.crAction;
        if (action === 'pair') { $('#cr-pair-box').hidden = false; $('#cr-pair-phone').focus(); return; }
        b.disabled = true;
        await api(`/api/cliente/robos/${robot().id}/action`, 'POST', {action});
        toast('Pronto! Atualizando…');
        await load(); render();
      }
      else if (b.id === 'cr-pair-send') {
        await api(`/api/cliente/robos/${robot().id}/action`, 'POST',
          {action: 'pair', phone: $('#cr-pair-phone').value});
        toast('Gerando seu código…');
        await load(); render();
      }
      else if (b.id === 'cr-copy-pair') {
        await navigator.clipboard.writeText(robot().pair_code).catch(() => {});
        toast('Código copiado.');
      }
      else if (b.id === 'cr-create') {
        const profile = $('#cr-new-profile').value;
        const created = await api('/api/cliente/robos', 'POST',
          {profile, token: ($('#cr-token') || {}).value || ''});
        selectedId = created.id;
        toast('Robô criado! Agora conecte ele.');
        await load(); section = 'robo'; render();
      }
      else if (b.id === 'cr-switch') {
        await api(`/api/cliente/robos/${robot().id}/switch`, 'POST',
          {profile: $('#cr-switch-profile').value});
        toast('Modelo trocado no mesmo número, sem desconectar.');
        await load(); render();
      }
      else if (b.id === 'cr-groups-refresh') {
        await api(`/api/cliente/robos/${robot().id}/action`, 'POST', {action: 'groups'});
        toast('Atualizando a lista de grupos…');
        setTimeout(async () => {
          groups = await api(`/api/cliente/robos/${robot().id}/groups`);
          if (section === 'grupos') render();
        }, 4000);
      }
      else if (b.id === 'cr-groups-save') {
        const peers = [...document.querySelectorAll('.cr-group input:checked')].map(i => i.value);
        const r = await api(`/api/cliente/robos/${robot().id}/groups`, 'PUT', {peers});
        toast(`Grupos salvos: ${r.groups_used} de ${r.max_groups}.`);
        await load(); render();
      }
      else if (b.dataset.crBanner !== undefined && b.dataset.crBanner !== '') {
        bannerIdx = Number(b.dataset.crBanner); render();
      }
      else if (b.id === 'cr-notice-close') {
        noticeShown = true;
        for (const n of (data.notices || []).filter(x => !x.read)) {
          await api(`/api/cliente/robos/avisos/${n.id}/ler`, 'POST', {});
        }
        await load(); render();
      }
      else if (b.dataset.crRead) {
        await api(`/api/cliente/robos/avisos/${b.dataset.crRead}/ler`, 'POST', {});
        await load(); render();
      }
      else if (b.dataset.crBuyCredits) {
        const r = await api('/api/cliente/robos/creditos', 'POST',
          {pack_id: Number(b.dataset.crBuyCredits)});
        toast(r.message);
      }
      else if (b.dataset.crExtra) {
        const r = await api('/api/cliente/robos/extras', 'POST', {kind: b.dataset.crExtra});
        toast(`Extra liberado por 30 dias. Saldo: ${r.credits} Shelby Coins.`);
        await load(); render();
      }
      else if (b.dataset.crTheme) {
        data.profile = {...(data.profile || {}), theme: b.dataset.crTheme};
        render();
      }
      else if (b.dataset.crRenew) {
        const r = await api('/api/cliente/robos/renovar', 'POST', {plan_id: Number(b.dataset.crRenew)});
        toast(r.message);
      }
    } catch (err) { toast(err.message); }
    finally { if (b && document.body.contains(b)) b.disabled = false; }
  });
  document.addEventListener('submit', async e => {
    const f = e.target;
    if (f.id === 'cr-profile-form') {
      e.preventDefault();
      try {
        const r = await api('/api/cliente/robos/perfil', 'PUT', {
          display_name: new FormData(f).get('display_name'),
          theme: (data.profile && data.profile.theme) || 'dark'});
        data.profile = r.profile;
        toast('Perfil salvo.');
        render();
      } catch (err) { toast(err.message); }
      return;
    }
    if (f.id !== 'cr-config-form') return;
    e.preventDefault();
    const fd = new FormData(f);
    const admins = String(fd.get('authorized_admins') || '').split('\n').map(line => {
      const [name, number] = line.split('-').map(x => (x || '').trim());
      return number ? {name, number} : null;
    }).filter(Boolean);
    const body = {
      name: fd.get('name'), prefix: fd.get('prefix'), owner_name: fd.get('owner_name'),
      owner_number: fd.get('owner_number'), bot_number: fd.get('bot_number'),
      authorized_admins: admins,
      antilink: !!fd.get('antilink'), welcome: !!fd.get('welcome'),
      antispam: !!fd.get('antispam'), interactions: !!fd.get('interactions'),
    };
    if (robot() && robot().config.profile === 'zapgram') {
      const lines = k => String(fd.get(k) || '').split('\n').map(x => x.trim()).filter(Boolean);
      body.zapgram = {
        source: fd.get('zap_source'), telegram_dests: lines('zap_telegram_dests'),
        whatsapp_account_id: Number(fd.get('zap_whatsapp_account_id') || 0),
        whatsapp_dests: lines('zap_whatsapp_dests'),
        header: fd.get('zap_header'), footer: fd.get('zap_footer'),
        block_links: !!fd.get('zap_block_links'),
      };
    }
    try {
      await api(`/api/cliente/robos/${robot().id}/config`, 'PUT', body);
      toast('Configuração salva. Já vale no grupo.');
      await load(); render();
    } catch (err) { toast(err.message); }
  });
})();
