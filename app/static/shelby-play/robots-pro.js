/* Shelby Systems · Robôs de grupos — área master do dono (luxo premium v10 · terminal + menu lateral).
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
    gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6A7 7 0 0 0 5 12c0 .4 0 .8.1 1.2l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M6.5 9.5 12 4l5.5 5.5M4 20h16"/></svg>',
    terminal: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9l3 3-3 3M12.5 15H17"/></svg>',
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
    error: 'Não gerou — tenta de novo', disconnecting: 'Desconectando…',
    paused: 'Pausado', stopped: 'Parado',
  };

  const AVATARS = { akame: 'data:image/jpeg;base64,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', venom: 'data:image/jpeg;base64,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' };
  const avatarOf = (profile, name) => AVATARS[profile]
    ? `<img class="rb-avatar" src="${AVATARS[profile]}" alt="Foto de perfil ${esc(name)}" loading="lazy">`
    : `<span class="rb-mono">${esc((name || '?').slice(0, 1).toUpperCase())}</span>`;
  let data = { catalog: [], robots: [] };
  let selectedId = Number(localStorage.getItem('shelby-robot-id') || 0);
  let activeNav = 'terminal';
  let open = { bots: true, config: true, upload: false, groups: true, toggles: false, commands: false, terminal: true };
  let addMode = false;
  let groups = null; // null = ainda não carregou
  let groupSearch = '';
  let busy = false;
  let connecting = ''; // 'qr' | 'code' enquanto gera, pra tela responder na hora
  let connectingSince = 0; // quando clicou: mostra o tempo e nunca trava em "Gerando…"
  let lastPhone = ''; // pra tentar de novo sem redigitar o número
  const CONNECT_TIMEOUT = 45000; // passou disso, a tela mostra o erro e o botão de novo

  const selected = () => data.robots.find((r) => r.id === selectedId) || data.robots[0] || null;
  const profileOf = (r) => data.catalog.find((c) => c.profile === r.config.profile)
    || { description: r.config.description || 'Robô identificado do arquivo enviado.' };
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);
  const chanBadge = (channel) => channel === 'telegram'
    ? '<span class="rb-chan tg"><i></i>Telegram</span>'
    : '<span class="rb-chan wa"><i></i>WhatsApp</span>';

  // Passo atual da conexão, em português claro, pro dono saber onde está.
  function connectStep(r) {
    if (!r.worker_online) return [1, 'Acordando o robô…'];
    if (r.pending) return [2, 'Pedido recebido, abrindo o WhatsApp do robô…'];
    return [3, connecting === 'code' ? 'Pedindo o código ao WhatsApp…' : 'Pedindo o QR Code ao WhatsApp…'];
  }

  function connectionStage(r) {
    const connected = r.status === 'connected';
    const secs = connectingSince ? Math.max(0, Math.round((Date.now() - connectingSince) / 1000)) : 0;
    const timedOut = connecting && secs * 1000 > CONNECT_TIMEOUT;
    if (r.qr) {
      const left = r.qr_expires ? Math.max(0, Math.round(r.qr_expires - Date.now() / 1000)) : 0;
      return `<div class="rb-stage ok"><div class="qr-paper"><img class="qr" src="${esc(r.qr)}" alt="QR Code para conectar o robô"></div>
        <h4>Escaneie para conectar</h4><p>No celular do número do robô: WhatsApp › Aparelhos conectados › Conectar aparelho.${left ? ` Este QR vale por mais ${left}s.` : ''}</p></div>`;
    }
    if (r.pair_code) {
      const left = r.pair_expires ? Math.max(0, Math.round(r.pair_expires - Date.now() / 1000)) : 0;
      return `<div class="rb-stage ok"><p>Digite este código no WhatsApp do número do robô:</p>
        <div class="rb-pair">${esc(r.pair_code)}</div>
        <p>Aparelhos conectados › Conectar aparelho › Conectar com número de telefone.${left ? ` Vale por mais ${Math.floor(left / 60)}min ${left % 60}s.` : ''}</p>
        <button type="button" class="rb-mini gold" data-rb="copy-code">Copiar código</button></div>`;
    }
    if (connected) {
      return `<div class="rb-stage ok"><h4>✅ ${esc(r.name)} online</h4>
        <p>${esc(r.identity || 'Conta vinculada')} · protegendo ${plural(r.groups_protected, 'grupo', 'grupos')}. Ele já ligou sozinho.</p></div>`;
    }
    // Erro/expirado aparece na hora, nunca escondido atrás de "Gerando…".
    if (timedOut || r.status === 'error' || r.status === 'offline'
        || r.status === 'qr_expired' || r.status === 'code_expired'
        || (r.status === 'qr_required' && !connecting)
        || (r.status === 'code_required' && !connecting)) {
      const msg = timedOut
        ? 'Demorou demais e não gerou. Toca de novo que eu reinicio o robô e tento outra vez.'
        : (r.detail || 'A conexão precisa de atenção. Tenta de novo aqui embaixo.');
      return `<div class="rb-stage err"><h4>Não gerou desta vez</h4><p>${esc(msg)}</p>
        <div class="rb-btns">
          <button type="button" class="rb-btn gold" data-rb="connect">${ICONS.qr}Gerar QR Code</button>
          <button type="button" class="rb-btn glass" data-rb="pair">${ICONS.code}Gerar código</button>
        </div></div>`;
    }
    if (connecting) {
      const [step, label] = connectStep(r);
      const dots = [1, 2, 3].map((n) => `<span class="rb-step ${n <= step ? 'on' : ''}">${n}</span>`).join('<span class="rb-step-line"></span>');
      return `<div class="rb-stage"><div class="rb-spinner" aria-hidden="true"></div>
        <h4>${connecting === 'code' ? 'Gerando o código…' : 'Gerando o QR Code…'}</h4>
        <p>${esc(r.detail || label)} <b>${secs}s</b></p>
        <div class="rb-steps">${dots}</div>
        <p class="rb-stage-hint">Normalmente leva poucos segundos. Se passar de 45s, eu te mostro o botão pra tentar de novo.</p></div>`;
    }
    if (r.detail) return `<div class="rb-stage"><p>${esc(r.detail)}</p></div>`;
    return '';
  }

  function connectionCard() {
    const r = selected();
    if (!r) {
      return `<section class="rb-card" id="rb-sec-connection">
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
    const stage = connectionStage(r);
    const buttons = r.channel === 'telegram'
      ? `<div class="rb-btns single"><button type="button" class="rb-btn gold" data-rb="connect">${ICONS.bot}${connected ? 'Reconectar bot' : 'Conectar bot'}</button></div>`
      : `<div class="rb-btns">
          <button type="button" class="rb-btn gold" data-rb="connect">${ICONS.qr}QR Code</button>
          <button type="button" class="rb-btn glass" data-rb="pair">${ICONS.code}Por código</button>
        </div>`;
    return `<section class="rb-card" id="rb-sec-connection">
      <div class="rb-kicker">Primeiro · conexão em cima</div>
      <h3>Conectar o número do robô</h3>
      <p class="rb-sub"><b>${esc(r.name)}</b> · ${r.channel === 'telegram' ? 'Telegram' : 'WhatsApp'} · menu no grupo: <b>${esc(r.config.prefix || (r.config.profile === 'akame' ? '.' : '!'))}menu</b> &nbsp;<span class="rb-status ${connected ? 'ok' : (r.status === 'error' || r.status === 'offline') ? 'err' : 'warn'}"><i></i>${esc(STATUS[r.status] || r.status)}</span></p>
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
        ${avatarOf(robot.config.profile, robot.name)}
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
        ${avatarOf(item.profile, item.name)}
        <span class="rb-info"><b>${esc(item.name)}${exists ? ' (outro)' : ''}</b>
        <span class="rb-ds">${esc(item.description)}</span>
        ${chanBadge(item.channel)}</span>
        <span class="rb-pick"></span></button>`);
    });
    return `<div class="rb-mi ${open.bots ? 'open' : ''}" id="rb-sec-bots">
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
    return `<div class="rb-mi ${open.upload ? 'open' : ''}" id="rb-sec-upload">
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
           <input id="rb-cfg-prefix" maxlength="3" value="${esc(r.config.prefix || (r.config.profile === 'akame' ? '.' : '!'))}">
           <small>O sinal antes de cada comando, ex.: ${esc(r.config.prefix || (r.config.profile === 'akame' ? '.' : '!'))}menu · ${esc(r.config.prefix || (r.config.profile === 'akame' ? '.' : '!'))}ban. Trocou aqui, muda no grupo na hora.</small></label>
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
    return `<div class="rb-mi ${open.config ? 'open' : ''}" id="rb-sec-config">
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
    return `<div class="rb-mi ${open.groups ? 'open' : ''}" id="rb-sec-groups">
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
    return `<div class="rb-mi ${open.toggles ? 'open' : ''}" id="rb-sec-toggles">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="toggles" aria-expanded="${open.toggles}">
        <span class="rb-mi-ic">${ICONS.shield}</span>
        <span class="rb-mi-t"><b>Ligar ou desligar</b><span>Bloquear links, boas-vindas, anti-spam…</span></span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.toggles ? `<div class="rb-mi-b">${body}</div>` : ''}
    </div>`;
  }

  function commandsSection() {
    const r = selected();
    const prefix = r ? (r.config.prefix || (r.channel === 'telegram' ? '/' : r.config.profile === 'akame' ? '.' : '!')) : '!';
    const commands = (r && r.config.commands && r.config.commands.length)
      ? r.config.commands
      : ['menu', 'regras', 'ping', 'antilink on/off', 'boasvindas on/off', 'abrir', 'fechar', 'ban', ...(r && r.channel === 'telegram' ? [] : ['marcar'])];
    return `<div class="rb-mi ${open.commands ? 'open' : ''}" id="rb-sec-commands">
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

  function terminalSection() {
    const r = selected();
    const logs = (r && Array.isArray(r.logs)) ? r.logs : [];
    const time = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString('pt-BR', { hour12: false }) : '--:--:--';
    const lines = logs.length
      ? logs.map((log) => `<div class="rb-log ${esc(log.level || 'info')}"><span>${time(log.created)}</span><p>${esc(log.message || '')}</p></div>`).join('')
      : '<div class="rb-log info"><span>--:--:--</span><p>Aguardando o robô ligar… toca em Ligar/QR Code e acompanha aqui.</p></div>';
    return `<section class="rb-menu rb-terminal-menu" id="rb-sec-terminal"><div class="rb-mi ${open.terminal ? 'open' : ''}">
      <button type="button" class="rb-mi-h" data-rb="toggle" data-section="terminal" aria-expanded="${open.terminal}">
        <span class="rb-mi-ic">${ICONS.terminal}</span>
        <span class="rb-mi-t"><b>Terminal do robô${r ? ' · ' + esc(r.name) : ''}</b><span>Veja ele ligando e respondendo, ao vivo</span></span>
        <span class="rb-live ${r && r.status === 'connected' ? 'on' : ''}"><i></i>${r && r.status === 'connected' ? 'online' : 'ao vivo'}</span>
        <span class="rb-chev">${ICONS.chev}</span></button>
      ${open.terminal ? `<div class="rb-mi-b">
        <div class="rb-terminal" id="rb-terminal" role="log" aria-label="Terminal do robô">
          <div class="rb-terminal-top"><span class="rb-dots"><i></i><i></i><i></i></span><b>${esc((r && r.name) || 'robô')} — terminal</b><span>● AO VIVO · sem senhas/códigos</span></div>
          <div class="rb-terminal-body" id="rb-terminal-body">${lines}<div class="rb-log cursor"><span>${time(Date.now() / 1000)}</span><p>aguardando próximo evento…</p></div></div>
        </div>
        <div class="rb-mini-actions">
          <button type="button" class="rb-mini" data-rb="terminal-refresh">Atualizar terminal</button>
          <button type="button" class="rb-mini" data-rb="terminal-copy">Copiar logs</button>
        </div>
      </div>` : ''}
    </div></section>`;
  }


  function sideMenu() {
    const r = selected();
    const item = (key, icon, label, tag = '') => `<button type="button" class="rb-side-item ${activeNav === key ? 'on' : ''}" data-rb="nav" data-target="${key}" aria-current="${activeNav === key}"><span class="rb-side-ic">${icon}</span><span class="rb-side-lbl">${label}</span>${tag}</button>`;
    return `<aside class="rb-side" aria-label="Opções dos robôs de grupos">
      <div class="rb-side-logo"><span>S</span><div><b>SHELBY</b><small>SYSTEMS · ÁREA MASTER</small></div></div>
      <h4>ROBÔS DE GRUPOS</h4>
      ${item('connection', ICONS.qr, 'Conexão', r && r.status === 'connected' ? '<span class="rb-side-tag">ONLINE</span>' : '')}
      ${item('bots', ICONS.bot, 'Selecionar robô')}
      ${item('config', ICONS.gear, 'Configurar robô')}
      ${item('groups', ICONS.groups, 'Selecionar grupos')}
      ${item('toggles', ICONS.power, 'Ligar / desligar')}
      ${item('commands', ICONS.list, 'Lista de comandos')}
      <h4>ACOMPANHAR</h4>
      ${item('terminal', ICONS.terminal, 'Terminal do robô')}
      ${item('upload', ICONS.upload, 'Subir arquivo')}
      <div class="rb-side-foot"><b>Só você vê esta área.</b><br>Cliente não tem acesso ao terminal nem às configurações.</div>
    </aside>`;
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
      <div class="rb-layout">${sideMenu()}<div class="rb-main">
        <div class="rb-grid">
          <div>${connectionCard()}${terminalSection()}<section class="rb-menu">${botsSection()}${configSection()}${uploadSection()}</section></div>
          <div><section class="rb-menu">${groupsSection()}${togglesSection()}${commandsSection()}</section>
          <p class="rb-hint">No celular fica igual ao seu menu: <b>tocou, abre. Tocou de novo, esconde.</b></p></div>
        </div>
      </div></div>
    </div>`;
    const term = $('#rb-terminal-body');
    if (term) term.scrollTop = term.scrollHeight;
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
    if (action === 'pair') { connecting = 'code'; lastPhone = extra.phone || lastPhone; }
    if (connecting) { connectingSince = Date.now(); render(); }
    try {
      await api('/api/robots/' + r.id + '/action', 'POST', { action, ...extra });
      toast(action === 'groups' ? 'Atualizando a lista de grupos…' : 'Solicitação enviada. Acompanhe o status aqui em cima.');
      if (action === 'groups') setTimeout(async () => { await loadGroups(); render(); }, 3000);
      await refresh();
      // Conferência rápida nos primeiros segundos: QR/código aparece sem esperar.
      if (connecting) [900, 2200].forEach((ms) => setTimeout(() => pollOnce().catch(() => {}), ms));
    } catch (e) { connecting = ''; connectingSince = 0; render(); toast(e.message); }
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
      if (action === 'nav') {
        activeNav = button.dataset.target;
        if (activeNav in open) open[activeNav] = true;
        if (activeNav === 'groups' && groups === null) await loadGroups();
        render();
        const target = document.getElementById('rb-sec-' + activeNav);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start', inline: 'nearest' });
      } else if (action === 'toggle') {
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
      } else if (action === 'terminal-refresh') {
        await refresh();
        toast('Terminal atualizado.');
      } else if (action === 'terminal-copy') {
        const r = selected();
        const text = ((r && r.logs) || []).map((log) =>
          new Date((log.created || 0) * 1000).toLocaleTimeString('pt-BR', { hour12: false }) + '  ' + (log.message || '')).join('\n');
        await navigator.clipboard.writeText(text || 'Terminal do robô ainda sem logs.');
        toast('Logs copiados, sem senhas nem códigos.');
      } else if (action === 'copy-code') {
        const r = selected();
        if (r && r.pair_code) { await navigator.clipboard.writeText(r.pair_code.replace('-', '')); toast('Código copiado. Cola no WhatsApp do robô.'); }
      } else if (action === 'connect' || action === 'refresh') {
        await act(action);
      } else if (action === 'pair') {
        await ensureRobot();
        modal('Conectar com código', [
          { name: 'phone', label: 'Número do WhatsApp do robô (DDI + DDD + número)', type: 'tel', required: true, value: lastPhone || (selected() && selected().config.bot_number) || '55' },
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

  async function pollOnce() {
    if (page !== 'robots') return;
    const before = selected();
    await refresh(false);
    const after = selected();
    if (!after) return;
    if (after.qr || after.pair_code || after.status === 'connected' || after.status === 'error') {
      connecting = ''; connectingSince = 0;
    }
    const changed = !before || before.status !== after.status || before.qr !== after.qr
      || before.pair_code !== after.pair_code || before.identity !== after.identity
      || before.detail !== after.detail || before.worker_online !== after.worker_online
      || JSON.stringify(before.pending) !== JSON.stringify(after.pending)
      || before.config.state !== after.config.state
      || JSON.stringify(before.logs || []) !== JSON.stringify(after.logs || []);
    if (changed) {
      if (after.status === 'connected' && (!groups || !groups.length)) await loadGroups();
      render();
    } else if (connecting) {
      // Só o cartão de conexão se mexe (tempo/passo), sem atrapalhar o resto.
      const stage = document.getElementById('rb-stage');
      if (stage) stage.innerHTML = connectionStage(after);
      if (Date.now() - connectingSince > CONNECT_TIMEOUT) render();
    }
  }

  window.shelbyRobotsPage = async () => {
    await refresh(false);
    await loadGroups();
    render();
    const loop = async () => {
      try { await pollOnce(); } catch (e) { /* tenta de novo no próximo ciclo */ }
      // Gerando QR/código: confere a cada 1,2s. Parado: a cada 3s.
      refreshTimer = setTimeout(loop, connecting ? 1200 : 3000);
    };
    refreshTimer = setTimeout(loop, 1500);
  };
})();
