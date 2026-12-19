/* Shelby Systems · Robôs de grupos — área master do dono (luxo premium v9).
   Conexão em cima (QR Code ou código), menu recolhido igual ao painel,
   cascata de robôs, grupos com caixinhas, ligar/desligar e comandos.
   Cada robô no seu quadrado: não mistura com atendimento nem Marketing. */
(() => {
  const ICONS = {
    bot: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="9" width="16" height="11" rx="3"/><path d="M12 9V5M9 14h.01M15 14h.01"/></svg>',
    groups: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5S13.9 16 14.5 19M16 5.4a3.2 3.2 0 0 1 0 5.9M17.8 14.7c1.9.5 3.2 1.9 3.7 4.3"/></svg>',
    shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 3v5c0 4.6-3 8.4-7 10-4-1.6-7-5.4-7-10V6z"/><path d="M9 12l2 2 4-4"/></svg>',
    list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    chev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
    qr: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><path d="M14 14h3v3h-3zM21 14v.01M14 21v.01M18 18h3v3h-3z"/></svg>',
    code: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 12h.01M11 12h.01M15 12h.01M17.5 12h.01"/></svg>',
    power: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 3v8"/><path d="M6.3 6.5a8 8 0 1 0 11.4 0"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1.4"/><rect x="14" y="4" width="4" height="16" rx="1.4"/></svg>',
    restart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 3v5h-5"/></svg>',
    stop: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="5" y="5" width="14" height="14" rx="2.5"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  };
  const TOGGLES = [
    ['antilink', 'Bloquear links', 'Apaga link de quem não é admin'],
    ['welcome', 'Boas-vindas', 'Recebe quem entra no grupo'],
    ['antispam', 'Anti-spam', 'Segura flood e mensagem repetida'],
    ['interactions', 'Interações', 'Brincadeiras e respostas no grupo'],
  ];
  const STATUS = {
    connected: 'Online agora', qr_required: 'Aguardando leitura do QR',
    code_required: 'Aguardando o código', starting: 'Conectando…',
    unpaired: 'Aguardando conexão', offline: 'Desconectado',
    stopped: 'Desconectado', qr_expired: 'QR expirado', code_expired: 'Código expirado',
    error: 'Precisa de atenção', disconnecting: 'Desconectando…',
    paused: 'Pausado', stopped: 'Parado',
  };

  let data = { catalog: [], robots: [] };
  let selectedId = Number(localStorage.getItem('shelby-robot-id') || 0);
  let open = { bots: true, config: true, upload: false, groups: true, toggles: false, commands: false };
  let addMode = false;
  let groups = null; // null = ainda não carregou
  let groupSearch = '';
  let busy = false;
  let connecting = ''; // 'qr' | 'code' enquanto gera, pra tela responder na hora

  const selected = () => data.robots.find((r) => r.id === selectedId) || data.robots[0] || null;
  const profileOf = (r) => data.catalog.find((c) => c.profile === r.config.profile)
    || { description: r.config.description || 'Robô identificado do arquivo enviado.' };
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);
  const chanBadge = (channel) => channel === 'telegram'
    ? '<span class="rb-chan tg"><i></i>Telegram</span>'
    : '<span class="rb-chan wa"><i></i>WhatsApp</span>';

  function connectionCard() {
    const r = selected();
    if (!r) {
      return `<section class="rb-card">
        <div class="rb-kicker">Primeiro · conexão em cima</div>
        <h3>Conectar o número do robô</h3>
        <p class="rb-sub">Toca em QR Code ou Por código que o primeiro robô (Akame) é criado e a conexão começa aqui em cima. Pra outro robô, escolhe no menu aqui embaixo.</p>
        <div class="rb-btns">
          <button type="button" class="rb-btn gold" data-rb="connect">${ICONS.qr}QR Code</button>
          <button type="button" class="rb-btn glass" data-rb="pair">${ICONS.code}Por código</button>
        </div>
        <div class="rb-note">${ICONS.shield}<div><b>Número só do robô de grupos.</b> Não mistura com o atendimento. Conectou, ele já liga sozinho.</div></div>
      </section>`;
    }
    const connected = r.status === 'connected';
    let stage = '';
    if (r.qr) {
      stage = `<div class="rb-stage"><div class="qr-paper"><img class="qr" src="${esc(r.qr)}" alt="QR Code para conectar o robô"></div>
        <h4>Escaneie para conectar</h4><p>No celular do número do robô: WhatsApp › Aparelhos conectados › Conectar aparelho.</p></div>`;
    } else if (r.pair_code) {
      stage = `<div class="rb-stage"><p>Digite este código no WhatsApp do número do robô:</p>
        <div class="rb-pair">${esc(r.pair_code)}</div>
        <p>Aparelhos conectados › Conectar aparelho › Conectar com número de telefone.</p></div>`;
    } else if (connecting) {
      stage = `<div class="rb-stage"><h4>${connecting === 'code' ? 'Gerando o código…' : 'Gerando o QR Code…'}</h4>
        <p>Aguarda alguns segundos aqui nesta tela. Se demorar mais de um minuto, toca de novo no botão.</p></div>`;
    } else if (connected) {
      stage = `<div class="rb-stage"><h4>✅ ${esc(r.name)} online</h4>
        <p>${esc(r.identity || 'Conta vinculada')} · protegendo ${plural(r.groups_protected, 'grupo', 'grupos')}. Ele já ligou sozinho.</p></div>`;
    } else if (r.detail) {
      stage = `<div class="rb-stage"><p>${esc(r.detail)}</p></div>`;
    }
    const buttons = r.channel === 'telegram'
      ? `<div class="rb-btns single"><button type="button" class="rb-btn gold" data-rb="connect">${ICONS.bot}${connected ? 'Reconectar bot' : 'Conectar bot'}</button></div>`
      : `<div class="rb-btns">
          <button type="button" class="rb-btn gold" data-rb="connect">${ICONS.qr}QR Code</button>
          <button type="button" class="rb-btn glass" data-rb="pair">${ICONS.code}Por código</button>
        </div>`;
    return `<section class="rb-card">
      <div class="rb-kicker">Primeiro · conexão em cima</div>
      <h3>Conectar o número do robô</h3>
      <p class="rb-sub"><b>${esc(r.name)}</b> · ${r.channel === 'telegram' ? 'Telegram' : 'WhatsApp'} &nbsp;<span class="rb-status ${connected ? 'ok' : ''}"><i></i>${esc(STATUS[r.status] || r.status)}</span></p>
      ${buttons}
      <div id="rb-stage">${stage}</div>
      <div class="rb-note">${ICONS.shield}<div><b>Número só do robô de grupos.</b> Não mistura com o atendimento. Conectou, ele já liga sozinho.</div></div>
      <div class="rb-mini-actions">
        <button type="button" class="rb-mini" data-rb="refresh">Atualizar</button>
        <button type="button" class="rb-mini" data-rb="disconnect">Desconectar</button>
        <button type="button" class="rb-mini danger" data-rb="reset">Apagar sessão</button>
      </div>
    </section>`;
  }

  function botsSection() {
    const r = selected();
    const items = [];
    // Robôs já criados: tocar seleciona.
    data.robots.forEach((robot) => {
      const item = profileOf(robot);
      items.push(`<button type="button" class="rb-bot ${r && robot.id === r.id ? 'sel' : ''}" data-rb="select" data-id="${robot.id}">
        <span class="rb-mono">${esc((robot.name || '?').slice(0, 1).toUpperCase())}</span>
        <span class="rb-info"><b>${esc(robot.name)}</b>
        <span class="rb-ds">${esc(item.description || '')}</span>
        ${chanBadge(robot.channel)} <span class="rb-chan ${robot.status === 'connected' ? 'wa' : 'tg'}"><i></i>${esc(STATUS[robot.status] || robot.status)}</span></span>
        <span class="rb-pick"></span></button>`);
    });
    // Perfis ainda não criados (ou todos, no modo adicionar): tocar cria e seleciona.
    data.catalog.forEach((item) => {
      const exists = data.robots.some((robot) => robot.config.profile === item.profile);
      if (exists && !addMode) return;
      items.push(`<button type="button" class="rb-bot" data-rb="create" data-profile="${esc(item.profile)}">
        <span class="rb-mono">${esc(item.name.slice(0, 1).toUpperCase())}</span>
        <span class="rb-info"><b>${esc(item.name)}${exists ? ' (outro)' : ''}</b>
        <span class="rb-ds">${esc(item.description)}</span>
        ${chanBadge(item.channel)}</span>
        <span class="rb-pick"></span></button>`);
    });
    return `<div class="rb-mi ${open.bots ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="bots" aria-expanded="${open.bots}">
        <span class="rb-mi-ic">${ICONS.bot}</span>
        <span class="rb-mi-t"><b>Selecionar robô</b><span>${r ? esc(r.name) + ' selecionado agora · toca pra trocar' : 'Toca e aparecem os robôs disponíveis'}</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.bots ? `<div class="rb-mi-b">${items.join('')}
        <button type="button" class="rb-add ${addMode ? 'on' : ''}" data-rb="add-mode">＋ Adicionar outro robô</button>
        <p class="rb-hint">Robô novo entra aqui quando você mandar o arquivo.<br><b>O sistema identifica e monta a configuração dele.</b></p>
      </div>` : ''}
    </div>`;
  }


  function uploadSection() {
    return `<div class="rb-mi ${open.upload ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="upload" aria-expanded="${open.upload}">
        <span class="rb-mi-ic">${ICONS.bot}</span>
        <span class="rb-mi-t"><b>Subir arquivo do robô</b><span>Área master · só você · o sistema identifica e monta a configuração</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.upload ? `<div class="rb-mi-b">
        <div class="rb-steps"><span><b>1</b>Você sobe o ZIP</span><span><b>2</b>Sistema identifica canal e funções</span><span><b>3</b>Tela pronta pra configurar</span></div>
        <label class="rb-field">Arquivo do robô (ZIP · WhatsApp ou Telegram)
          <input type="file" id="rb-upload-file" accept=".zip,application/zip"></label>
        <label class="rb-field">Token do BotFather (só se for robô de Telegram)
          <input type="password" id="rb-upload-token" autocomplete="off" placeholder="Deixe vazio para WhatsApp"></label>
        <button type="button" class="rb-save" data-rb="upload">＋ Enviar e identificar robô</button>
        <p class="rb-hint">🔒 Só master: cliente não vê esta área. O arquivo é só analisado, <b>nunca executado</b>; as funções rodam no padrão Shelby.</p>
      </div>` : ''}
    </div>`;
  }

  function configSection() {
    const r = selected();
    const body = !r
      ? '<p class="rb-empty">Escolhe o robô primeiro.</p>'
      : `<label class="rb-field">Nome do robô
           <input id="rb-cfg-name" maxlength="80" value="${esc(r.name)}">
           <small>Como ele se apresenta no grupo.</small></label>
         <label class="rb-field">Prefixo dos comandos
           <input id="rb-cfg-prefix" maxlength="3" value="${esc(r.config.prefix || '!')}">
           <small>O sinal antes de cada comando, ex.: ${esc(r.config.prefix || '!')}menu · ${esc(r.config.prefix || '!')}ban. Trocou aqui, muda no grupo na hora.</small></label>
         <label class="rb-field">Número do dono (quem manda no robô)
           <input id="rb-cfg-owner" type="tel" inputmode="numeric" value="${esc(r.config.owner_number || '')}" placeholder="5562999998888">
           <small>Esse número usa todos os comandos e nunca tem link apagado.</small></label>
         <label class="rb-field">Número do robô (o conectado por QR/código)
           <input id="rb-cfg-bot" type="tel" inputmode="numeric" value="${esc(r.config.bot_number || '')}" placeholder="5562999998888">
           <small>É o que fica dentro dos grupos protegendo. Não é o de atendimento.</small></label>
         <button type="button" class="rb-save" data-rb="save-config">Salvar configuração</button>
         <p class="rb-hint">Salvou, já vale. Sem precisar reiniciar o robô.</p>
         <div class="rb-control-title">Controle do robô</div>
         <div class="rb-controls">
           <button type="button" class="rb-ctl on" data-rb="connect">${ICONS.power}Ligar</button>
           <button type="button" class="rb-ctl gold" data-rb="${r.config.state === 'paused' ? 'resume' : 'pause'}">${ICONS.pause}Pausar</button>
           <button type="button" class="rb-ctl" data-rb="restart">${ICONS.restart}Reiniciar</button>
           <button type="button" class="rb-ctl danger" data-rb="stop">${ICONS.stop}Parar</button>
         </div>`;
    return `<div class="rb-mi ${open.config ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="config" aria-expanded="${open.config}">
        <span class="rb-mi-ic">${ICONS.list}</span>
        <span class="rb-mi-t"><b>Configurar robô</b><span>Nome, prefixo, número do dono e número do bot</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.config ? `<div class="rb-mi-b">${body}</div>` : ''}
    </div>`;
  }

  function groupsSection() {
    const r = selected();
    const protectedCount = groups ? groups.filter((g) => g.protected).length : (r ? r.groups_protected : 0);
    let body = '';
    if (!r) {
      body = '<p class="rb-empty">Escolhe o robô primeiro. Depois de conectar, aqui aparece a lista dos grupos daquele número.</p>';
    } else if (groups === null) {
      body = '<p class="rb-empty">Carregando os grupos do número conectado…</p>';
    } else if (!groups.length) {
      body = `<p class="rb-empty">${r.status === 'connected'
        ? 'Nenhum grupo encontrado ainda. Toca em Atualizar lista.'
        : 'Conecta o robô primeiro. Depois a lista dos grupos dele aparece aqui.'}</p>`;
    } else {
      const visible = groups.filter((g) => !groupSearch || g.name.toLowerCase().includes(groupSearch));
      body = `<input class="rb-search" id="rb-group-search" type="search" placeholder="Buscar grupo…" value="${esc(groupSearch)}" aria-label="Buscar grupo">
        ${visible.map((g) => `<button type="button" class="rb-grp" data-rb="group" data-peer="${esc(g.peer)}" aria-pressed="${g.protected}">
          <span class="rb-box ${g.protected ? 'ok' : ''}">${ICONS.check}</span>
          <span class="rb-gi"><b>${esc(g.name)}</b><span>${g.kind === 'channel' ? 'Canal' : 'Grupo'}${g.available ? '' : ' · indisponível agora'}</span></span>
          <span class="rb-shield ${g.protected ? '' : 'off'}">${g.protected ? 'PROTEGIDO' : 'FORA'}</span></button>`).join('')
          || '<p class="rb-empty">Nenhum grupo com esse nome.</p>'}
        <button type="button" class="rb-save" data-rb="save-groups">Salvar seleção · ${plural(protectedCount, 'grupo', 'grupos')}</button>`;
    }
    const tools = r ? `<div class="rb-mini-actions" style="justify-content:flex-start">
        <button type="button" class="rb-mini" data-rb="sync-groups">Atualizar lista de grupos</button>
        ${r.channel === 'telegram' ? '<button type="button" class="rb-mini" data-rb="lookup-group">Adicionar grupo por ID</button>' : ''}
      </div>` : '';
    return `<div class="rb-mi ${open.groups ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="groups" aria-expanded="${open.groups}">
        <span class="rb-mi-ic">${ICONS.groups}</span>
        <span class="rb-mi-t"><b>Selecionar grupos</b><span>${plural(protectedCount, 'grupo protegido', 'grupos protegidos')} · lista do número conectado</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.groups ? `<div class="rb-mi-b">${body}${tools}
        <p class="rb-hint">Marca quantos grupos quiser. Ele só protege os marcados.</p></div>` : ''}
    </div>`;
  }

  function togglesSection() {
    const r = selected();
    const body = !r
      ? '<p class="rb-empty">Escolhe o robô primeiro.</p>'
      : TOGGLES.map(([key, label, hint]) => `<button type="button" class="rb-row" data-rb="config" data-key="${key}" aria-pressed="${Boolean(r.config[key])}">
          <span><b>${label}</b><span>${hint}</span></span>
          <span class="rb-tog ${r.config[key] ? '' : 'off'}"></span></button>`).join('');
    return `<div class="rb-mi ${open.toggles ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="toggles" aria-expanded="${open.toggles}">
        <span class="rb-mi-ic">${ICONS.shield}</span>
        <span class="rb-mi-t"><b>Ligar ou desligar</b><span>Bloquear links, boas-vindas, anti-spam…</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.toggles ? `<div class="rb-mi-b">${body}</div>` : ''}
    </div>`;
  }

  function commandsSection() {
    const r = selected();
    const prefix = r ? (r.config.prefix || (r.channel === 'telegram' ? '/' : '!')) : '!';
    const commands = (r && r.config.commands && r.config.commands.length)
      ? r.config.commands
      : ['menu', 'regras', 'ping', 'antilink on/off', 'boasvindas on/off', 'abrir', 'fechar', 'ban', ...(r && r.channel === 'telegram' ? [] : ['marcar'])];
    return `<div class="rb-mi ${open.commands ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="commands" aria-expanded="${open.commands}">
        <span class="rb-mi-ic">${ICONS.list}</span>
        <span class="rb-mi-t"><b>Lista de comandos${r ? ' · ' + esc(r.name) : ''}</b><span>Comandos deste robô, direto no grupo</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.commands ? `<div class="rb-mi-b">
        <p class="rb-sub">Quem é admin usa direto no grupo. O painel e o comando andam juntos: desligou aqui, desliga lá.</p>
        <div class="rb-cmds">${commands.map((c) => `<span class="rb-cmd">${prefix}${esc(c)}</span>`).join('')}</div>
      </div>` : ''}
    </div>`;
  }

  function render() {
    const online = data.robots.filter((r) => r.status === 'connected').length;
    const protectedTotal = data.robots.reduce((sum, r) => sum + r.groups_protected, 0);
    $('#content').innerHTML = `<div class="rb-wrap">
      <section class="rb-hero">
        <svg class="rb-hero-bot" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="9" width="16" height="11" rx="3"/><path d="M12 9V5M8 5h8M9 14h.01M15 14h.01M9.5 17.5h5"/></svg>
        <div class="rb-hero-in">
          <div class="rb-eyebrow">Área master · só você</div>
          <h2>Robôs de <em>grupos</em></h2>
          <p>Conecta primeiro. Depois toca numa opção do menu e ela abre, igual no seu painel. Cliente não vê esta área.</p>
          <div class="rb-pills" id="rb-pills">
            <span class="rb-pill"><i class="${online ? '' : 'off'}"></i>${plural(online, 'robô online', 'robôs online')}</span>
            <span class="rb-pill">${plural(protectedTotal, 'grupo protegido', 'grupos protegidos')}</span>
          </div>
        </div>
      </section>
      <div class="rb-grid">
        <div>${connectionCard()}<section class="rb-menu">${botsSection()}${configSection()}${uploadSection()}</section></div>
        <div><section class="rb-menu">${groupsSection()}${togglesSection()}${commandsSection()}</section>
        <p class="rb-hint">No celular fica igual ao seu menu: <b>tocou, abre. Tocou de novo, esconde.</b></p></div>
      </div>
    </div>`;
    const search = $('#rb-group-search');
    if (search) {
      search.addEventListener('input', () => {
        groupSearch = search.value.trim().toLowerCase();
        const pos = search.selectionStart;
        render();
        const again = $('#rb-group-search');
        if (again) { again.focus(); again.setSelectionRange(pos, pos); }
      });
    }
  }

  async function loadGroups() {
    const r = selected();
    if (!r) { groups = null; return; }
    try { groups = await api('/api/robots/' + r.id + '/groups'); }
    catch (e) { groups = []; toast(e.message); }
  }

  async function refresh(renderAll = true) {
    data = await api('/api/robots');
    const r = selected();
    if (r) { selectedId = r.id; localStorage.setItem('shelby-robot-id', String(r.id)); }
    if (renderAll) render();
  }

  async function ensureRobot() {
    let r = selected();
    if (r) return r;
    const created = await api('/api/robots', 'POST', { profile: 'akame', name: 'Akame', token: '' });
    selectedId = created.id;
    groups = null;
    await refresh(false);
    return selected();
  }

  async function act(action, extra = {}) {
    if (busy) { toast('Aguarda um instante, já estou gerando…'); return; }
    const r = await ensureRobot();
    if (!r) return;
    busy = true;
    if (action === 'connect') connecting = 'qr';
    if (action === 'pair') connecting = 'code';
    if (connecting) render();
    try {
      await api('/api/robots/' + r.id + '/action', 'POST', { action, ...extra });
      toast(action === 'groups' ? 'Atualizando a lista de grupos…' : 'Solicitação enviada. Acompanhe o status aqui em cima.');
      if (action === 'groups') setTimeout(async () => { await loadGroups(); render(); }, 3000);
      await refresh();
    } catch (e) { toast(e.message); }
    finally { busy = false; }
  }

  async function createRobot(profile) {
    const item = data.catalog.find((c) => c.profile === profile);
    if (!item) return;
    const same = data.robots.filter((r) => r.config.profile === profile).length;
    const suggested = same ? item.name + ' ' + (same + 1) : item.name;
    const fields = [{ name: 'name', label: 'Nome do robô', value: suggested, required: true }];
    if (item.channel === 'telegram') {
      fields.push({ name: 'token', label: 'Token do bot (BotFather)', type: 'password', required: true });
      fields.push({ type: 'note', label: 'Bot exclusivo', value: 'Crie um bot só para os grupos no @BotFather e cole o token aqui. Ele fica protegido e não aparece de novo. Depois adicione o bot como administrador nos grupos.' });
    } else {
      fields.push({ type: 'note', label: 'Número do robô', value: 'Use um número só para os grupos, separado do atendimento. Depois de criar, conecte por QR Code ou código aqui em cima.' });
    }
    modal('Adicionar ' + item.name, fields, async (form) => {
      const created = await api('/api/robots', 'POST', { profile, name: form.name, token: form.token || '' });
      selectedId = created.id;
      addMode = false;
      groups = null;
      toast('Robô criado. Agora conecta ele aqui em cima.');
    });
  }

  document.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-rb]');
    if (!button || page !== 'robots') return;
    const action = button.dataset.rb;
    try {
      if (action === 'toggle') {
        open[button.dataset.section] = !open[button.dataset.section];
        if (button.dataset.section === 'groups' && open.groups && groups === null) await loadGroups();
        render();
      } else if (action === 'select') {
        selectedId = Number(button.dataset.id);
        localStorage.setItem('shelby-robot-id', String(selectedId));
        groups = null;
        await loadGroups();
        render();
      } else if (action === 'add-mode') {
        addMode = !addMode;
        render();
      } else if (action === 'create') {
        await createRobot(button.dataset.profile);
      } else if (action === 'restart' || action === 'pause' || action === 'resume' || action === 'stop') {
        const labels = { restart: 'Reiniciando o robô…', pause: 'Robô pausado. Continua conectado, sem agir nos grupos.',
          resume: 'Robô retomado. Já volta a proteger os grupos.', stop: 'Robô parado. Sessão preservada.' };
        await act(action);
        toast(labels[action]);
      } else if (action === 'save-config') {
        const r = selected();
        if (!r) return;
        const result = await api('/api/robots/' + r.id + '/config', 'PUT', {
          name: $('#rb-cfg-name').value, prefix: $('#rb-cfg-prefix').value,
          owner_number: $('#rb-cfg-owner').value, bot_number: $('#rb-cfg-bot').value,
        });
        r.name = result.name; r.config = result.config;
        render();
        toast('Configuração salva. Já vale no grupo.');
      } else if (action === 'upload') {
        const input = $('#rb-upload-file');
        if (!input || !input.files.length) { toast('Escolhe o arquivo ZIP do robô primeiro.'); return; }
        const form = new FormData();
        form.append('file', input.files[0]);
        form.append('token', $('#rb-upload-token').value || '');
        button.disabled = true;
        try {
          const resp = await fetch('/api/robots/upload', { method: 'POST',
            headers: { 'X-CSRF-Token': csrf }, body: form });
          const created = await resp.json();
          if (!resp.ok) throw new Error(typeof created.detail === 'string' ? created.detail : 'Não consegui identificar o arquivo.');
          selectedId = created.id; groups = null; open.upload = false;
          await refresh(); await loadGroups(); render();
          toast('Robô identificado: ' + created.name + ' (' + (created.channel === 'telegram' ? 'Telegram' : 'WhatsApp') + '). Agora conecta ele aqui em cima.');
        } finally { button.disabled = false; }
      } else if (action === 'connect' || action === 'refresh') {
        await act(action);
      } else if (action === 'pair') {
        await ensureRobot();
        modal('Conectar com código', [
          { name: 'phone', label: 'Número do WhatsApp do robô (DDI + DDD + número)', type: 'tel', required: true, value: (selected() && selected().config.bot_number) || '55' },
          { type: 'note', label: 'Como funciona', value: 'Vamos gerar um código de 8 caracteres. No celular desse número: WhatsApp › Aparelhos conectados › Conectar aparelho › Conectar com número de telefone, e digite o código. Ex.: 5562999998888' },
        ], async (form) => {
          const phone = String(form.phone || '').replace(/\D/g, '');
          if (!/^[1-9]\d{9,14}$/.test(phone)) throw new Error('Digite o número com DDI e DDD, só números. Ex.: 5562999998888');
          await act('pair', { phone });
        });
      } else if (action === 'disconnect' || action === 'reset') {
        modal(action === 'reset' ? 'Apagar sessão do robô' : 'Desconectar robô', [
          { type: 'note', label: 'Confirmar', value: action === 'reset'
            ? 'A conta será desconectada e os dados de pareamento apagados. Para voltar, conecta de novo por QR Code ou código. Grupos marcados e configurações ficam salvos.'
            : 'O robô para de proteger os grupos até conectar de novo. Grupos marcados e configurações ficam salvos.' },
        ], async () => { await act(action); });
      } else if (action === 'group') {
        const group = (groups || []).find((g) => g.peer === button.dataset.peer);
        if (group) { group.protected = !group.protected; render(); }
      } else if (action === 'save-groups') {
        const r = selected();
        if (!r) return;
        const peers = (groups || []).filter((g) => g.protected).map((g) => g.peer);
        const result = await api('/api/robots/' + r.id + '/groups', 'PUT', { peers });
        toast('Seleção salva: ' + plural(result.protected, 'grupo protegido', 'grupos protegidos') + '.');
        await refresh();
      } else if (action === 'sync-groups') {
        await act('groups');
      } else if (action === 'lookup-group') {
        modal('Adicionar grupo do Telegram', [
          { name: 'peer', label: 'ID do grupo (ex.: -1001234567890)', required: true },
          { type: 'note', label: 'Como encontrar', value: 'Adicione o bot ao grupo como administrador e envie uma mensagem lá. O grupo aparece na lista. Se preferir, informe o ID aqui para verificar direto.' },
        ], async (form) => {
          const r = selected();
          await api('/api/robots/' + r.id + '/groups/lookup', 'POST', { peer: form.peer });
          toast('Verificando o grupo…');
          setTimeout(async () => { await act('groups'); }, 2500);
        });
      } else if (action === 'config') {
        const r = selected();
        if (!r) return;
        const next = { ...r.config, [button.dataset.key]: !r.config[button.dataset.key] };
        const result = await api('/api/robots/' + r.id + '/config', 'PUT', next);
        r.config = result.config;
        render();
        toast('Salvo. O robô já usa a nova configuração.');
      }
    } catch (e) { toast(e.message); }
  });

  window.shelbyRobotsPage = async () => {
    await refresh(false);
    await loadGroups();
    render();
    try {
      refreshTimer = setInterval(async () => {
        if (page !== 'robots') return;
        try {
          const before = selected();
          await refresh(false);
          const after = selected();
          // Só redesenha quando o estado da conexão muda, pra não
          // atrapalhar quem está marcando grupos ou digitando a busca.
          if (after && (after.qr || after.pair_code || after.status === 'connected' || after.status === 'error')) connecting = '';
          if (!before || !after || before.status !== after.status || before.qr !== after.qr
              || before.pair_code !== after.pair_code || before.identity !== after.identity
              || before.detail !== after.detail
              || before.config.state !== after.config.state) {
            if (after && after.status === 'connected' && (!groups || !groups.length)) await loadGroups();
            render();
          }
        } catch (e) { /* próxima tentativa em 3s */ }
      }, 3000);
    } catch (e) { /* sem atualização automática */ }
  };
})();
