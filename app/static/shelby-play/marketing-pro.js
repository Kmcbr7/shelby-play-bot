/* Marketing Pro 2.5.0: escudo anti-spam, score de entrega e proteção inteligente. */
icons.megaphone='M3 11v2a1 1 0 0 0 1 1h3l5 4V6L7 10H4a1 1 0 0 0-1 1z M16 9a3 3 0 0 1 0 6 M19 6a7 7 0 0 1 0 12';
icons.spark='M12 2l2.4 6.6L21 11l-6.6 2.4L12 20l-2.4-6.6L3 11l6.6-2.4z';
pageIcons.marketing='megaphone';
(()=>{const b=document.querySelector('nav [data-page="marketing"]');if(b){const label=b.querySelector('span').outerHTML;b.innerHTML=svg('megaphone')+label;}})();
titles.marketing=['Marketing','Campanhas premium com proteção anti-spam e entrega inteligente.'];

const proRisk={baixo:['positive','Risco baixo'],moderado:['attention','Risco moderado'],alto:['negative','Risco alto']};
const proLevel={excelente:'positive',bom:'positive','atenção':'attention','alto risco':'negative'};
const proMarketingBase=marketingPage;
marketingPage=async function(){
 await proMarketingBase();if(page!=='marketing'||marketingTab==='groups')return;
 let h;try{h=await api('/api/ui/marketing/health');}catch(e){return;}if(page!=='marketing')return;
 const intro=$('.ui-intro');if(intro)intro.outerHTML=`<section class="mk-hero"><div class="mk-hero-copy"><span class="ui-kicker">CENTRAL DE CAMPANHAS</span><h2>Marketing <b>inteligente</b>, entrega segura</h2><p>Envie só para quem autorizou, com ritmo humanizado, aquecimento de número e pausa automática quando o público reage mal.</p></div><div class="mk-hero-orb">${svg('megaphone')}</div><div class="mk-hero-kpis"><div><strong>${h.sent_today}</strong><span>Envios hoje</span></div><div><strong>${h.running}</strong><span>Campanhas ativas</span></div><div><strong>${h.optouts_7d}</strong><span>Descadastros 7 dias</span></div></div></section>`;
 const notice=$('.ui-marketing-notice');
 if(notice)notice.outerHTML=`<section class="mk-shield"><div class="mk-shield-head">${svg('shield')}<div><span class="ui-kicker">ESCUDO ANTI-SPAM</span><h3>Proteções ativas em cada envio</h3></div><button data-go="services">Bots e serviços</button></div><div class="mk-shield-grid">${[
  ['Consentimento revalidado','Cada mensagem confere a autorização antes de sair.'],
  ['Ritmo humanizado','Intervalos variáveis, nunca robóticos.'],
  ['Aquecimento de número','Começa com 20/dia e sobe 15 por dia.'],
  ['Mensagens únicas','{Oi|Olá} e {primeiro_nome} geram textos diferentes.'],
  ['Descadastro com SAIR','Rodapé automático e supressão imediata.'],
  ['Pausa automática','Falhas ou descadastros acima de 5% param a campanha.']
 ].map(([t,d])=>`<div class="mk-shield-item"><i></i><strong>${t}</strong><small>${d}</small></div>`).join('')}</div>${h.accounts.length?`<div class="mk-accounts">${h.accounts.map(a=>{const r=proRisk[a.risk];const cap=a.limit?Math.min(a.limit,a.warmup_limit):a.warmup_limit;const pct=Math.min(100,Math.round(a.sent_today*100/Math.max(1,cap)));return `<div class="mk-account"><div class="ui-section-head"><strong>${esc(a.name)} <small>${a.channel==='whatsapp'?'WhatsApp':'Telegram'}</small></strong><span class="ui-chip ${r[0]}">${r[1]}</span></div><div class="mk-meter" style="--w:${pct}%"></div><small>${a.sent_today} de ${cap} hoje · descadastros ${a.optout_rate}% · falhas 7d ${a.failures_7d} · ${a.marketing?'Marketing ativo':'Marketing pausado'}</small></div>`;}).join('')}</div>`:`<p class="ui-footnote">Crie uma conexão exclusiva de Marketing em Conexões. Nunca use o número do atendimento para campanhas.</p>`}</section>`;
};

const proEditorBase=campaignEditor;
campaignEditor=function(id){
 proEditorBase(id);const f=$('#campaign-form');if(!f)return;const ta=f.elements.content;
 ta.insertAdjacentHTML('afterend',`<div class="mk-tokens"><span>Inserir:</span><button type="button" data-mk-token="{primeiro_nome}">Primeiro nome</button><button type="button" data-mk-token="{nome}">Nome completo</button><button type="button" data-mk-token="{Oi|Olá|E aí}">Saudação variável</button><button type="button" data-mk-token="{Tudo bem?|Como vai?}">Pergunta variável</button></div><div class="mk-score" id="mk-score"><div class="mk-score-ring"><strong>–</strong><small>score</small></div><div><b>Score de entrega</b><ul id="mk-tips"><li>Escreva a mensagem para avaliar.</li></ul></div></div><div class="mk-sample"><b>Exemplo de como chega</b><p id="mk-sample">…</p><button type="button" id="mk-resample">Gerar outra variação</button></div>`);
 f.querySelectorAll('[data-mk-token]').forEach(b=>b.onclick=()=>{const t=b.dataset.mkToken,s=ta.selectionStart??ta.value.length;ta.value=ta.value.slice(0,s)+t+ta.value.slice(ta.selectionEnd??s);ta.focus();update();});
 const sample=()=>{let t=ta.value.replace(/\{primeiro_nome\}/g,'Maria').replace(/\{nome\}/g,'Maria Souza');for(let i=0;i<20;i++){const n=t.replace(/\{([^{}]*\|[^{}]*)\}/g,(_,g)=>{const o=g.split('|');return o[Math.floor(Math.random()*o.length)];});if(n===t)break;t=n;}$('#mk-sample').textContent=(t||'…')+(t?'\n\nShelby Systems · Para deixar de receber promoções, envie SAIR.':'');};
 let timer;const update=()=>{sample();clearTimeout(timer);timer=setTimeout(async()=>{try{const r=await api('/api/ui/marketing/score','POST',{content:ta.value});const box=$('#mk-score');if(!box)return;box.className='mk-score '+(proLevel[r.level]||'');box.querySelector('strong').textContent=r.score;box.querySelector('.mk-score-ring').style.setProperty('--p',r.score);$('#mk-tips').innerHTML=`<li class="mk-level">${esc(r.level)}</li>`+r.tips.map(t=>`<li>${esc(t)}</li>`).join('');}catch(e){}},300);};
 ta.addEventListener('input',update);$('#mk-resample').onclick=sample;update();
};

const proApi=api;
api=async function(path,method='GET',body){
 if(method==='POST'&&/\/api\/ui\/marketing\/campaigns\/\d+\/(schedule|audience)$/.test(path)&&body){const f=$('#campaign-schedule');if(f){body={...body,humanize:!!f.elements.humanize?.checked,warmup:!!f.elements.warmup?.checked,optout_guard:!!f.elements.optout_guard?.checked};}}
 return proApi(path,method,body);
};
const proScheduleBase=campaignSchedule;
campaignSchedule=async function(id){
 await proScheduleBase(id);const f=$('#campaign-schedule');if(!f)return;
 if(f.elements.interval_minutes)f.elements.interval_minutes.value=1.5;f.elements.daily_limit.value=80;f.elements.hour_start.value=9;
 const days=f.querySelector('.ui-weekdays');
 days.insertAdjacentHTML('afterend',`<fieldset class="mk-protect"><legend>${svg('shield')} Proteção inteligente</legend><label class="mk-switch"><input type="checkbox" name="humanize" checked><span><b>Ritmo humanizado</b><small>Varia o intervalo em até +60% para não parecer robô.</small></span></label><label class="mk-switch"><input type="checkbox" name="warmup" checked><span><b>Aquecimento de número</b><small>Número novo começa com 20 envios/dia e sobe 15 por dia.</small></span></label><label class="mk-switch"><input type="checkbox" name="optout_guard" checked><span><b>Pausa por descadastros</b><small>Pausa sozinha se 5% (mín. 3) pedirem SAIR.</small></span></label><p class="ui-footnote">Recomendado: intervalo de 1,5 min ou mais entre contatos, até 80/dia e horário comercial. Com grupos no destino, ritmo humanizado, aquecimento e pausa por descadastros são obrigatórios, com no mínimo 5 min entre grupos/canais e no máximo 10 por dia, no WhatsApp e no Telegram. Nenhuma proteção garante zero bloqueio, mas reduz muito o risco.</p></fieldset>`);
};

const proReportBase=campaignReport;
campaignReport=async function(id){await proReportBase(id);const p=$('#ui-drawer-content > p');if(!p)return;try{const d=await api('/api/ui/marketing/campaigns/'+id+'/report');const r=d.run;if(r)p.insertAdjacentHTML('afterend',`<div class="mk-tokens">${r.humanize?'<span class="ui-chip positive">Ritmo humanizado</span>':''}${r.warmup?'<span class="ui-chip positive">Aquecimento</span>':''}${r.optout_guard?'<span class="ui-chip positive">Pausa por descadastros</span>':''}</div>`);}catch(e){}};
