/* Shelby Systems 2.5.0 · Estúdio do Bot + Área do Cliente (administração). */
icons.studio='M4 20h4L19 9l-4-4L4 16z M14 6l4 4 M3 3l2 2 M21 3l-2 2';
icons.portal='M4 4h16v12H4z M8 20h8 M12 16v4 M9 9a3 3 0 1 0 6 0 3 3 0 0 0-6 0';
pageIcons.studio='studio';pageIcons.portal='portal';
titles.studio=['Estúdio do Bot','Edite textos e botões por etapa e por público, com publicação segura e histórico.'];
titles.portal=['Portal de autoatendimento','Portal com login por código, renovação via Pix e chamados de suporte.'];
(()=>{const mk=document.querySelector('nav [data-page="marketing"]');if(!mk)return;
 const add=(id,label)=>{const b=document.createElement('button');b.dataset.page=id;b.innerHTML=svg(pageIcons[id])+`<span>${label}</span>`;return b;};
 mk.after(add('studio','Estúdio do Bot'));})();

const SB={data:null,cfg:{steps:{}},step:'welcome',scope:'todos',dirty:false,sim:null,simDraft:true};
const SB_SCOPE_LABEL={todos:'Todos',novo:'Novo',ativo:'Ativo',vencido:'Vencido',teste:'Teste',whatsapp:'WhatsApp',telegram:'Telegram'};
const SB_SAMPLE={nome:'Maria Silva',primeiro_nome:'Maria',plano:'Premium',vencimento:'15/11/2026',valor:'R$ 35,00',link_area_cliente:location.origin+'/cliente',saudacao:'Boa noite',pedido:'1024',detalhes:'📺 Premium · 2 dispositivos · 30 dias',horario:'Nossa equipe atende agora.',aviso_master:'',chave_pix:'pix@shelbyplay.com',favorecido:'Shelby Systems',instituicao:'Banco',situacao:'Ativo',dispositivos:'2'};
const sbFmt=t=>esc(t).replace(/\*([^*\n]+)\*/g,'<b>$1</b>').replace(/_([^_\n]+)_/g,'<i>$1</i>').replace(/\n/g,'<br>');
const sbRender=t=>String(t).replace(/\{([a-z_]+)\}/g,(m,k)=>k in SB_SAMPLE?SB_SAMPLE[k]:m);
function sbScopeData(step=SB.step,scope=SB.scope){return ((SB.cfg.steps[step]||{})[scope])||{text:null,buttons:{}};}
function sbSetScope(patch){const steps=SB.cfg.steps;steps[SB.step]=steps[SB.step]||{};const cur=sbScopeData();const next={...cur,...patch};const empty=!next.text&&!Object.keys(next.buttons||{}).length;if(empty)delete steps[SB.step][SB.scope];else steps[SB.step][SB.scope]=next;if(!Object.keys(steps[SB.step]).length)delete steps[SB.step];SB.dirty=true;sbMarkDirty();}
function sbResolved(){const def=SB.data.steps[SB.step];let text=def.text;const btn={};for(const s of ['todos',SB.scope==='todos'?null:SB.scope].filter(Boolean)){const d=sbScopeData(SB.step,s);if(d.text)text=d.text;for(const [k,v] of Object.entries(d.buttons||{}))btn[k]={...(btn[k]||{}),...Object.fromEntries(Object.entries(v).filter(([,x])=>x))};}
 return {text,buttons:def.buttons.filter(([id])=>!(btn[id]||{}).hidden).map(([id,l])=>[id,(btn[id]||{}).label||l])};}
function sbBubble(text,buttons,channel='whatsapp'){return `<div class="sb-bubble sb-in"><div>${sbFmt(text)}</div><time>23:41</time></div>${buttons.length?`<div class="sb-btns ${channel}">${buttons.map(([,l],i)=>`<span>${channel==='whatsapp'&&buttons.length>3?(i+1)+'. ':''}${esc(l)}</span>`).join('')}</div>`:''}`;}
function sbMarkDirty(){const b=$('#sb-dirty');if(b)b.hidden=!SB.dirty;}
function sbStatus(){const p=SB.data.published,d=SB.data.draft;return `<span class="sb-pill ${p?'live':'default'}">${p?'Versão #'+p.id+' publicada':'Fluxo padrão ativo'}</span>${d?`<span class="sb-pill draft">Rascunho salvo ${new Date(d.created*1000).toLocaleString('pt-BR')}</span>`:''}<span class="sb-pill warn" id="sb-dirty" ${SB.dirty?'':'hidden'}>Alterações não salvas</span>`;}

async function studioPage(){
 SB.data=await api('/api/studio');
 if(!SB.dirty)SB.cfg=JSON.parse(JSON.stringify((SB.data.draft||SB.data.published||{config:{steps:{}}}).config));
 $('#content').innerHTML=`<section class="sb-hero"><div><span class="ui-kicker">ESTÚDIO DO BOT</span><h3>Fale com cada cliente <b>do jeito certo</b></h3><p>Personalize mensagens e botões por etapa, público e canal. Nada muda para os clientes até você publicar; o histórico permite voltar a qualquer versão.</p><div class="sb-status" id="sb-status">${sbStatus()}</div></div>
 <div class="sb-actions"><button class="ghost" id="sb-save">Salvar rascunho</button><button class="ghost" id="sb-sim-open">${svg('chat')} Simular conversa</button><button class="primary" id="sb-publish">Publicar</button></div></section>
 <div class="sb-grid"><div class="sb-steps" role="navigation" aria-label="Etapas">${Object.entries(SB.data.steps).map(([k,s])=>`<button data-sb-step="${k}" class="${k===SB.step?'active':''}"><span>${esc(s.label)}</span>${SB.cfg.steps[k]?'<i title="Personalizada"></i>':''}</button>`).join('')}</div>
 <div class="sb-editor" id="sb-editor"></div>
 <div class="sb-preview"><div class="sb-phone"><header><span class="sb-avatar">S</span><div><strong>Shelby Systems</strong><small>online</small></div></header><div class="sb-chat" id="sb-preview"></div></div><p class="sb-note">Prévia com dados de exemplo. Botões acima de 24 caracteres podem ser cortados nas listas do WhatsApp.</p></div></div>
 <section class="ui-surface sb-history"><div class="ui-section-head"><div><span class="ui-eyebrow">VERSÕES</span><h3>Histórico de publicações</h3></div>${SB.data.published?'<button class="ghost danger" id="sb-unpublish">Voltar ao fluxo padrão</button>':''}</div>
 ${SB.data.history.length?`<div class="sb-versions">${SB.data.history.map(v=>`<div class="sb-version"><span class="sb-pill ${v.status==='published'?'live':'default'}">#${v.id} · ${v.status==='published'?'Publicada':'Arquivada'}</span><span>${new Date((v.published||v.created)*1000).toLocaleString('pt-BR')}</span><small>${esc(v.note||'Sem observação')} · ${Object.keys(v.config.steps||{}).length} etapa(s)</small>${v.status!=='published'?`<button class="ghost" data-sb-rollback="${v.id}">Restaurar</button>`:''}</div>`).join('')}</div>`:'<p class="ui-muted">Nenhuma versão publicada ainda. Enquanto isso, o bot usa o fluxo padrão.</p>'}</section>
 <dialog id="sb-sim" class="sb-sim"><div class="sb-sim-head"><div><span class="ui-kicker">SIMULADOR</span><h3>Converse com o bot em ambiente isolado</h3><p>Banco de testes separado. Nenhuma mensagem é enviada a clientes, nenhum Pix real é gerado.</p></div><button class="ghost" id="sb-sim-close" aria-label="Fechar">✕</button></div>
 <div class="sb-sim-controls"><label>Público<select id="sb-sim-seg">${SB.data.segments.map(s=>`<option value="${s}">${SB_SCOPE_LABEL[s]}</option>`).join('')}</select></label><label>Canal<select id="sb-sim-ch"><option value="whatsapp">WhatsApp</option><option value="telegram">Telegram</option></select></label><label class="sb-check"><input type="checkbox" id="sb-sim-draft" checked> Usar alterações do editor</label><button class="primary" id="sb-sim-start">Reiniciar</button></div>
 <div class="sb-phone sb-sim-phone"><header><span class="sb-avatar">S</span><div><strong>Shelby Systems</strong><small id="sb-sim-info">simulação</small></div></header><div class="sb-chat" id="sb-sim-chat"></div><form id="sb-sim-form" class="sb-sim-input"><input id="sb-sim-text" placeholder="Digite como cliente…" autocomplete="off" maxlength="500"><button class="primary" aria-label="Enviar">➤</button></form></div></dialog>`;
 sbEditor();
}
function sbEditor(){
 const def=SB.data.steps[SB.step],cur=sbScopeData();
 $('#sb-editor').innerHTML=`<div class="sb-ed-head"><div><span class="ui-eyebrow">ETAPA</span><h3>${esc(def.label)}</h3></div></div>
 <div class="sb-scopes" role="tablist">${SB.data.scopes.map(s=>`<button role="tab" data-sb-scope="${s}" aria-selected="${s===SB.scope}" class="${s===SB.scope?'active':''}">${SB_SCOPE_LABEL[s]}${(SB.cfg.steps[SB.step]||{})[s]?' •':''}</button>`).join('')}</div>
 <p class="sb-help">${SB.scope==='todos'?'Vale para todos os clientes, salvo personalização mais específica.':['whatsapp','telegram'].includes(SB.scope)?'Somente neste canal. Prioridade: público › canal › todos.':'Somente para clientes do público “'+SB_SCOPE_LABEL[SB.scope]+'”. Tem prioridade sobre canal e todos.'}</p>
 <label class="sb-field"><span>Mensagem <small>${cur.text?'Personalizada':'Usando o texto padrão'}</small></span><textarea id="sb-text" rows="9" maxlength="4000" placeholder="${esc(def.text)}">${esc(cur.text||'')}</textarea></label>
 <div class="sb-vars">${Object.entries(SB.data.variables).map(([k,d])=>`<button type="button" data-sb-var="${k}" title="${esc(d)}">{${k}}</button>`).join('')}</div>
 <div class="sb-row"><button class="ghost" id="sb-copy-default" type="button">Copiar texto padrão</button>${cur.text?'<button class="ghost" id="sb-clear" type="button">Limpar personalização</button>':''}</div>
 ${def.buttons.length?`<div class="sb-buttons"><span class="ui-eyebrow">BOTÕES</span>${def.buttons.map(([id,label])=>{const b=(cur.buttons||{})[id]||{};return `<div class="sb-btn-row"><code>${esc(id)}</code><input data-sb-btn="${esc(id)}" maxlength="60" placeholder="${esc(label)}" value="${esc(b.label||'')}"><small class="sb-count" data-sb-count="${esc(id)}"></small>${def.hideable?`<label class="sb-check"><input type="checkbox" data-sb-hide="${esc(id)}" ${b.hidden?'checked':''}> Ocultar</label>`:''}</div>`;}).join('')}</div>`:''}`;
 sbCounts();sbPreview();
}
function sbCounts(){document.querySelectorAll('[data-sb-btn]').forEach(i=>{const n=(i.value||i.placeholder).length;const el=document.querySelector(`[data-sb-count="${CSS.escape(i.dataset.sbBtn)}"]`);if(el){el.textContent=n+'/24';el.classList.toggle('over',n>24);}});}
function sbPreview(){const r=sbResolved();$('#sb-preview').innerHTML=sbBubble(sbRender(r.text),r.buttons,SB.scope==='telegram'?'telegram':'whatsapp');}
function sbCollectButtons(){const out={};document.querySelectorAll('[data-sb-btn]').forEach(i=>{const id=i.dataset.sbBtn;const hide=document.querySelector(`[data-sb-hide="${CSS.escape(id)}"]`);const label=i.value.trim();const hidden=!!(hide&&hide.checked);if(label||hidden)out[id]={label,hidden};});return out;}
async function sbSave(silent){await api('/api/studio/draft','PUT',{config:SB.cfg});SB.dirty=false;if(!silent)toast('Rascunho salvo. Os clientes ainda veem a versão publicada.');}

/* ---------- simulador */
function sbSimAppend(msgs,mine){const box=$('#sb-sim-chat');if(!box)return;
 if(mine)box.insertAdjacentHTML('beforeend',`<div class="sb-bubble sb-out"><div>${esc(mine)}</div></div>`);
 for(const m of msgs){const opts=(m.options||[]);box.insertAdjacentHTML('beforeend',`<div class="sb-bubble sb-in"><div>${sbFmt(m.text||'')}</div></div>${opts.length?`<div class="sb-btns live">${opts.map(([id,l])=>id.startsWith('https://')?`<a href="${esc(id)}" target="_blank" rel="noopener">${esc(l)}</a>`:`<button type="button" data-sim-action="${esc(id)}" data-sim-label="${esc(l)}">${esc(l)}</button>`).join('')}</div>`:''}`);}
 box.scrollTop=box.scrollHeight;}
async function sbSimStart(){const ch=$('#sb-sim-ch').value,seg=$('#sb-sim-seg').value;SB.simDraft=$('#sb-sim-draft').checked;
 if(SB.sim)api('/api/studio/sim/'+SB.sim+'/end','POST',{}).catch(()=>{});
 $('#sb-sim-chat').innerHTML='<p class="sb-sim-sys">Iniciando conversa de teste…</p>';
 const r=await api('/api/studio/sim/start','POST',{segment:seg,channel:ch,config:SB.simDraft?SB.cfg:null});SB.sim=r.session;
 $('#sb-sim-info').textContent=`simulação · ${SB_SCOPE_LABEL[seg]} · ${ch==='whatsapp'?'WhatsApp':'Telegram'}`;
 $('#sb-sim-chat').innerHTML=`<p class="sb-sim-sys">Cliente fictício “Cliente Teste” enviou “oi”. ${SB.simDraft?'Usando o editor (não publicado).':'Usando a versão publicada.'}</p>`;sbSimAppend(r.messages,'oi');}
async function sbSimSend(text,action,label){if(!SB.sim)return sbSimStart();const r=await api('/api/studio/sim/'+SB.sim+'/send','POST',{text,action,config:SB.simDraft?SB.cfg:null});sbSimAppend(r.messages,label||text);if(r.paused)$('#sb-sim-chat').insertAdjacentHTML('beforeend','<p class="sb-sim-sys">Conversa transferida para atendente (bot pausado). Reinicie para testar de novo.</p>');}

/* ---------- Área do Cliente (admin) */
let portalHost=null;
async function portalPage(host){
 portalHost=host||portalHost;
 const d=await api('/api/client-area/tickets');const link=location.origin+'/cliente';
 const open=d.tickets.filter(t=>t.status==='open').length;
 (portalHost&&document.contains(portalHost)?portalHost:$('#content')).innerHTML=`<section class="sb-hero portal"><div><span class="ui-kicker">PORTAL DE AUTOATENDIMENTO</span><h3>Autoatendimento <b>24 horas</b></h3><p>O cliente entra com o telefone e um código de 6 dígitos enviado pelo bot (WhatsApp, ou Telegram como alternativa), acompanha plano e vencimento, renova pelo Pix e abre chamados.</p>
 <div class="sb-status"><span class="sb-pill ${d.enabled?'live':'default'}">${d.enabled?'Portal ativo':'Portal desativado'}</span><span class="sb-pill draft">${open} chamado(s) aberto(s)</span></div>
 <div class="pa-link"><code>${esc(link)}</code><button class="ghost" data-pa-copy="${esc(link)}">Copiar link</button></div><p class="sb-note">No Estúdio do Bot, use a variável {link_area_cliente} para divulgar o portal nas mensagens.</p></div>
 <div class="sb-actions"><button class="${d.enabled?'ghost danger':'primary'}" id="pa-toggle" data-on="${d.enabled?'false':'true'}">${d.enabled?'Desativar portal':'Ativar portal'}</button>${d.enabled?`<a class="ghost pa-open" href="/cliente" target="_blank" rel="noopener">Abrir portal ↗</a>`:''}</div></section>
 <section class="ui-surface"><div class="ui-section-head"><div><span class="ui-eyebrow">SUPORTE</span><h3>Chamados do portal</h3></div></div>
 ${d.tickets.length?`<div class="pa-tickets">${d.tickets.map(t=>`<article class="pa-ticket ${t.status}"><header><div><strong>#${t.id} · ${esc(t.subject||t.category)}</strong><small>${esc(t.name||'Cliente')} · ${esc(t.phone||'')} · ${new Date(t.created*1000).toLocaleString('pt-BR')}</small></div><span class="sb-pill ${t.status==='open'?'warn':'default'}">${t.status==='open'?'Aberto':'Encerrado'}</span></header>
 <div class="pa-thread">${t.messages.map(m=>`<div class="sb-bubble ${m.direction==='outgoing'?'sb-out':'sb-in'}"><div>${sbFmt(m.text)}</div><time>${new Date(m.created*1000).toLocaleString('pt-BR')}</time></div>`).join('')}</div>
 ${t.status==='open'?`<form class="pa-reply" data-pa-ticket="${t.id}"><textarea name="text" rows="2" maxlength="4000" placeholder="Responder ao cliente…" required></textarea><div><button class="primary">Responder</button><button type="button" class="ghost" data-pa-close="${t.id}">Encerrar</button></div></form>`:''}</article>`).join('')}</div>`:'<p class="ui-muted">Nenhum chamado aberto pelo portal ainda.</p>'}</section>`;
}

window.shelbyPortalPage=portalPage;
const sbBaseTable=tablePage;
tablePage=async function(){if(page==='studio'){await studioPage();return;}if(page==='portal'){await portalPage();return;}return sbBaseTable();};

document.addEventListener('click',async e=>{const b=e.target.closest('button,[data-pa-copy]');if(!b||!$('#content').contains(b))return;try{
 if(b.dataset.sbStep){SB.step=b.dataset.sbStep;document.querySelectorAll('[data-sb-step]').forEach(x=>x.classList.toggle('active',x===b));sbEditor();}
 else if(b.dataset.sbScope){SB.scope=b.dataset.sbScope;sbEditor();}
 else if(b.dataset.sbVar){const ta=$('#sb-text');const v='{'+b.dataset.sbVar+'}';const s=ta.selectionStart??ta.value.length;ta.value=ta.value.slice(0,s)+v+ta.value.slice(ta.selectionEnd??s);ta.focus();ta.selectionStart=ta.selectionEnd=s+v.length;ta.dispatchEvent(new Event('input',{bubbles:true}));}
 else if(b.id==='sb-copy-default'){const ta=$('#sb-text');ta.value=SB.data.steps[SB.step].text;ta.dispatchEvent(new Event('input',{bubbles:true}));}
 else if(b.id==='sb-clear'){sbSetScope({text:null});sbEditor();}
 else if(b.id==='sb-save'){await sbSave();$('#sb-status').innerHTML=sbStatus();}
 else if(b.id==='sb-publish'){const note=prompt('Publicar para todos os clientes. Observação desta versão (opcional):','');if(note===null)return;await sbSave(true);await api('/api/studio/publish','POST',{note});toast('Publicado. O bot já usa a nova versão.');await studioPage();}
 else if(b.dataset.sbRollback){if(!confirm('Restaurar a versão #'+b.dataset.sbRollback+'? Ela será republicada como uma nova versão.'))return;await api('/api/studio/rollback/'+b.dataset.sbRollback,'POST',{});SB.dirty=false;toast('Versão restaurada e publicada.');await studioPage();}
 else if(b.id==='sb-unpublish'){if(!confirm('Voltar ao fluxo padrão? A versão atual fica no histórico.'))return;await api('/api/studio/unpublish','POST',{});toast('Fluxo padrão restaurado.');await studioPage();}
 else if(b.id==='sb-sim-open'){$('#sb-sim').showModal();await sbSimStart();}
 else if(b.id==='sb-sim-close'){$('#sb-sim').close();if(SB.sim){api('/api/studio/sim/'+SB.sim+'/end','POST',{}).catch(()=>{});SB.sim=null;}}
 else if(b.id==='sb-sim-start')await sbSimStart();
 else if(b.dataset.simAction)await sbSimSend('',b.dataset.simAction,b.dataset.simLabel);
 else if(b.dataset.paCopy){await navigator.clipboard.writeText(b.dataset.paCopy).catch(()=>{});toast('Link copiado.');}
 else if(b.id==='pa-toggle'){await api('/api/client-area/settings','PUT',{client_area_enabled:b.dataset.on});toast(b.dataset.on==='true'?'Portal de autoatendimento ativado.':'Portal de autoatendimento desativado.');await portalPage();}
 else if(b.dataset.paClose){if(!confirm('Encerrar o chamado #'+b.dataset.paClose+'?'))return;await api('/api/tickets/'+b.dataset.paClose+'/action','POST',{action:'close'});toast('Chamado encerrado.');await portalPage();}
}catch(err){toast(err.message);}});
document.addEventListener('input',e=>{const t=e.target;if(!$('#sb-editor')||!$('#sb-editor').contains(t))return;
 if(t.id==='sb-text')sbSetScope({text:t.value.trim()?t.value:null});
 else if(t.dataset.sbBtn!==undefined||t.dataset.sbHide!==undefined){sbSetScope({buttons:sbCollectButtons()});sbCounts();}
 sbPreview();});
document.addEventListener('change',e=>{if(e.target.dataset&&e.target.dataset.sbHide!==undefined){sbSetScope({buttons:sbCollectButtons()});sbPreview();}});
document.addEventListener('submit',async e=>{const f=e.target;try{
 if(f.id==='sb-sim-form'){e.preventDefault();const i=$('#sb-sim-text');const v=i.value.trim();if(!v)return;i.value='';await sbSimSend(v,'');}
 else if(f.dataset.paTicket){e.preventDefault();const text=f.elements.text.value.trim();if(!text)return;await api('/api/tickets/'+f.dataset.paTicket+'/action','POST',{action:'reply',text});toast('Resposta enviada ao portal do cliente.');await portalPage();}
}catch(err){toast(err.message);}});
window.addEventListener('beforeunload',e=>{if(SB.dirty&&page==='studio'){e.preventDefault();e.returnValue='';}});
