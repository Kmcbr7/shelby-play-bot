/* Shelby Systems · Área do Cliente 2.8.0 */
(()=>{
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>'R$ '+(v/100).toFixed(2).replace('.',',');
const app=$('#cl-app');
if(!app||app.dataset.enabled!=='true')return;
let me=null,countdown=null,poll=null,phone='',rememberPhone=true,knownEmail='',publicPlans=[],checkoutPlan=null,resetToken=new URLSearchParams(location.search).get('reset')||'';

function toast(t){const el=$('#cl-toast');el.textContent=t;el.hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>el.hidden=true,4200);}
async function api(path,method='GET',body,raw){
 const opt={method,credentials:'same-origin',headers:{}};
 if(body!==undefined){if(raw){opt.body=body;}else{opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body);}}
 const r=await fetch(path,opt);let j={};try{j=await r.json();}catch(e){}
 if(r.status===401&&path!=='/api/cliente/me'){showLogin();throw Error('Sua sessão expirou. Entre novamente.');}
 if(!r.ok){const e=Error(typeof j.detail==='string'?j.detail:'Não foi possível concluir. Tente novamente.');e.status=r.status;throw e;}
 return j;}
const fmtPhone=v=>{const d=v.replace(/\D/g,'').slice(0,13);if(d.length<=2)return d;if(d.length<=7)return `(${d.slice(0,2)}) ${d.slice(2)}`;if(d.length<=11)return `(${d.slice(0,2)}) ${d.slice(2,d.length-4)}-${d.slice(-4)}`;return '+'+d;};

/* ------------------------------------------------ login */
function showLogin(step='email'){
 clearInterval(countdown);clearInterval(poll);$('#cl-logout').hidden=true;document.body.classList.add('cl-login-mode');
 const brand=`<div class="cl-login-brand"><img src="/static/shelby-play/login-robo.webp" alt="">
 <div class="cl-login-name"><b>SHELBY</b><span>SYSTEMS</span></div></div>`;
 const plans=`<div class="cl-divider"><span>ou</span></div>
  <p class="cl-new-client">Ainda não é cliente?</p>
  <button class="cl-ghost cl-plans-btn" id="cl-plans" type="button">Conhecer planos e assinar</button><div id="cl-plans-box"></div>`;
 let body='';
 if(step==='email')body=`<h2>Bem-vindo de volta</h2><p class="cl-muted">Entre para cuidar do seu robô.</p>
  <form id="cl-email-form" novalidate><label for="cl-email">E-mail</label>
  <input id="cl-email" type="email" autocomplete="email" placeholder="seu@email.com" value="${esc(knownEmail)}" required>
  <label for="cl-password">Senha</label><div class="cl-password-wrap"><input id="cl-password" type="password" autocomplete="current-password" placeholder="Sua senha" required>
  <button class="cl-eye" type="button" data-eye="cl-password" aria-label="Mostrar senha">👁</button></div>
  <div class="cl-row cl-login-options"><label class="cl-check"><input type="checkbox" id="cl-remember" checked> Lembrar de mim</label>
  <button class="cl-link" id="cl-forgot" type="button">Esqueci minha senha</button></div>
  <button class="cl-primary" type="submit">Entrar</button></form>
  <button class="cl-ghost cl-alt-login" id="cl-use-phone" type="button">Entrar com telefone e código</button>`;
 else if(step==='phone')body=`<h2>Bem-vindo de volta</h2><p class="cl-muted">Entre para cuidar do seu robô.</p>
  <form id="cl-phone-form" novalidate><label for="cl-phone">Telefone com DDD</label><input id="cl-phone" inputmode="tel" autocomplete="tel" placeholder="(62) 99999-9999" value="${esc(fmtPhone(phone))}" required>
  <label class="cl-check cl-check-alone"><input type="checkbox" id="cl-remember-phone" checked> Lembrar de mim</label>
  <button class="cl-primary" type="submit">Receber código</button></form>
  <button class="cl-ghost cl-alt-login" id="cl-use-email" type="button">Entrar com e-mail e senha</button>`;
 else if(step==='code')body=`<h2>Digite o código</h2><p class="cl-muted">Enviado para <b>${esc(fmtPhone(phone))}</b>. Confira a conversa com o bot da Shelby Systems. Válido por 5 minutos.</p>
  <form id="cl-code-form" novalidate><label for="cl-code">Código de 6 dígitos</label><input id="cl-code" class="cl-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="\\d{6}" placeholder="••••••" required>
  <button class="cl-primary" type="submit">Entrar</button></form>
  <div class="cl-row"><button class="cl-link" id="cl-change">Trocar número</button><button class="cl-link" id="cl-resend" disabled>Reenviar em <span>60</span>s</button></div>`;
 else if(step==='forgot')body=`<h2>Esqueci minha senha</h2><p class="cl-muted">Informe seu e-mail. Se ele estiver cadastrado, enviaremos um link seguro para definir uma nova senha.</p>
  <form id="cl-forgot-form" novalidate><label for="cl-forgot-email">E-mail</label>
  <input id="cl-forgot-email" type="email" autocomplete="email" placeholder="seu@email.com" value="${esc(knownEmail)}" required>
  <button class="cl-primary" type="submit">Enviar link</button></form>
  <button class="cl-ghost cl-alt-login" id="cl-use-email" type="button">Voltar para entrar</button>`;
 else if(step==='reset')body=`<h2>Defina sua senha</h2><p class="cl-muted">Crie uma senha com pelo menos 8 caracteres para entrar com seu e-mail.</p>
  <form id="cl-reset-form" novalidate><label for="cl-new-password">Nova senha</label>
  <div class="cl-password-wrap"><input id="cl-new-password" type="password" autocomplete="new-password" required>
  <button class="cl-eye" type="button" data-eye="cl-new-password" aria-label="Mostrar senha">👁</button></div>
  <label for="cl-confirm-password">Confirmar senha</label>
  <input id="cl-confirm-password" type="password" autocomplete="new-password" required>
  <button class="cl-primary" type="submit">Entrar na Área do cliente</button></form>`;
 else body=`<h2>Defina sua senha</h2><p class="cl-muted">Primeiro acesso: crie sua senha para entrar depois com e-mail, de forma rápida e profissional.</p>
  <form id="cl-set-password-form" novalidate><label for="cl-set-email">E-mail</label>
  <input id="cl-set-email" type="email" autocomplete="email" placeholder="seu@email.com" value="${esc(knownEmail)}" required>
  <label for="cl-set-password">Senha</label><div class="cl-password-wrap"><input id="cl-set-password" type="password" autocomplete="new-password" placeholder="Mínimo 8 caracteres" required>
  <button class="cl-eye" type="button" data-eye="cl-set-password" aria-label="Mostrar senha">👁</button></div>
  <label for="cl-set-confirm">Confirmar senha</label><input id="cl-set-confirm" type="password" autocomplete="new-password" required>
  <button class="cl-primary" type="submit">Salvar e continuar</button></form>
  <button class="cl-ghost cl-alt-login" id="cl-skip-password" type="button">Agora não</button>`;
 app.innerHTML=`<section class="cl-login">${brand}
 <div class="cl-card cl-login-card">${body}${plans}</div>
 <p class="cl-secure">Acesso seguro · Área do cliente</p></section>`;
 const focus={email:'#cl-email',phone:'#cl-phone',code:'#cl-code',forgot:'#cl-forgot-email',reset:'#cl-new-password','set-password':'#cl-set-email'}[step];
 if(step==='phone'){const i=$('#cl-phone');i.oninput=()=>{i.value=fmtPhone(i.value);};}
 if(step==='code'){$('#cl-code').oninput=e=>{e.target.value=e.target.value.replace(/\D/g,'').slice(0,6);if(e.target.value.length===6)$('#cl-code-form').requestSubmit();};startResend();}
 const f=$(focus);if(f)f.focus();
}
function startResend(){let n=60;const b=$('#cl-resend');if(!b)return;b.disabled=true;const t=setInterval(()=>{n--;if(!document.body.contains(b))return clearInterval(t);if(n<=0){clearInterval(t);b.disabled=false;b.textContent='Reenviar código';}else b.querySelector('span').textContent=n;},1000);}
async function requestCode(){const r=await api('/api/cliente/otp','POST',{phone});toast(r.message);showLogin('code');}

/* ------------------------------------------------ painel */
const STATUS={ativo:['Ativo','ok'],vencido:['Vencido','bad'],teste:['Teste','info'],sem_plano:['Sem plano','muted'],a_confirmar:['A confirmar','muted']};
function remaining(ts){const s=Math.max(0,Math.floor(ts-Date.now()/1000));return {d:Math.floor(s/86400),h:Math.floor(s%86400/3600),m:Math.floor(s%3600/60),s:s%60,total:s};}
function tick(){const el=$('#cl-countdown');if(!el||!me.customer.expires_ts)return;const r=remaining(me.customer.expires_ts);
 el.innerHTML=r.total?[['d','dias'],['h','horas'],['m','min'],['s','seg']].map(([k,l])=>`<div><strong>${String(r[k]).padStart(2,'0')}</strong><small>${l}</small></div>`).join(''):'<p class="cl-expired">Seu acesso venceu. Renove para continuar assistindo.</p>';}
async function loadDashboard(){
 try{me=await api('/api/cliente/me');}catch(e){if(e.status===401)return showLogin();app.innerHTML=`<section class="cl-card cl-center"><h1>Ops</h1><p>${esc(e.message)}</p></section>`;return;}
 document.body.classList.remove('cl-login-mode');$('#cl-logout').hidden=false;renderDashboard();}
function renderDashboard(){
 const c=me.customer,[st,cls]=STATUS[c.status]||[c.status,'muted'];const first=(c.name||'Cliente').split(' ')[0];
 const pct=c.expires_ts?Math.max(0,Math.min(100,(c.expires_ts-Date.now()/1000)/(30*86400)*100)):0;
 app.innerHTML=`<section class="cl-hello"><div><span class="cl-kicker">OLÁ, ${esc(first.toUpperCase())}</span><h1>Seu acesso Shelby Systems</h1></div><nav class="cl-tabs" role="tablist"><button data-tab="inicio" class="active">Início</button><button data-tab="renovar">Renovar</button><button data-tab="suporte">Suporte</button></nav></section>
 <div id="cl-view"></div>`;
 view('inicio');
}
function view(tab){
 document.querySelectorAll('.cl-tabs button').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
 clearInterval(countdown);clearInterval(poll);
 const c=me.customer,[st,cls]=STATUS[c.status]||[c.status,'muted'];const v=$('#cl-view');
 if(tab==='inicio'){
  v.innerHTML=`${me.customer.has_password?'':`<section class="cl-card cl-password-banner"><div><h3>Defina sua senha</h3><p class="cl-muted">Entre depois com e-mail e senha, sem esperar código.</p></div><button class="cl-primary" id="cl-define-password">Definir senha</button></section>`}<div class="cl-grid"><section class="cl-card cl-plan"><div class="cl-plan-head"><div><span class="cl-label">PLANO</span><h2>${esc(c.plan||(c.status==='teste'?'Teste gratuito':'—'))}</h2><p class="cl-muted">📱 ${esc(c.devices||1)} dispositivo(s)</p></div><span class="cl-badge ${cls}">${st}</span></div>
  <span class="cl-label">${c.expires_ts&&c.expires_ts<Date.now()/1000?'VENCEU EM':'VENCE EM'}</span><p class="cl-exp">${esc(c.expires||'A confirmar com a equipe')}</p>
  ${c.expires_ts?'<div class="cl-countdown" id="cl-countdown"></div>':''}
  <div class="cl-actions">${me.renew_plans.length?'<button class="cl-primary" data-tab-go="renovar">⚡ Renovar agora</button>':''}<button class="cl-ghost" data-tab-go="suporte">🛟 Preciso de ajuda</button>${me.support_group_url?`<a class="cl-ghost" href="${esc(me.support_group_url)}" target="_blank" rel="noopener">🤝 Grupo de suporte</a>`:''}</div></section>
  ${(me.deliveries&&me.deliveries.length)?`<section class="cl-card"><h3>🔐 Cofre de entregas</h3><p class="cl-muted">Tudo que foi liberado para você fica salvo aqui.</p><ul class="cl-list">${me.deliveries.map(d=>`<li><div><strong>${esc(d.title||'Entrega Shelby Systems')}</strong><small>Pedido #${d.order_id} · ${esc(d.status_label)}</small>${d.content?`<details><summary>Ver conteúdo da entrega</summary><pre class="cl-delivery">${esc(d.content)}</pre></details>`:''}</div></li>`).join('')}</ul></section>`:''}
  <section class="cl-card"><h3>Histórico de pedidos</h3>${me.orders.length?`<ul class="cl-list">${me.orders.map(o=>`<li><div><strong>Pedido #${o.id}</strong><small>${esc(o.service||'Shelby Systems')}${o.days?' · '+o.days+' dias':''} · ${new Date(o.created*1000).toLocaleDateString('pt-BR')}</small></div><div class="cl-right"><b>${money(o.amount)}</b><span class="cl-badge ${o.status==='paid'||o.status==='fulfilled'?'ok':o.status==='cancelled'?'muted':'info'}">${esc(o.status_label)}</span></div></li>`).join('')}</ul>`:'<p class="cl-muted">Nenhum pedido ainda.</p>'}</section></div>`;
  tick();countdown=setInterval(tick,1000);
 }else if(tab==='renovar'){
  v.innerHTML=me.renew_plans.length&&me.payment_mode!=='off'?`<section class="cl-card"><h3>Renovar ${esc(c.plan||'meu plano')} · ${esc(c.devices||1)} dispositivo(s)</h3><p class="cl-muted">Escolha o período. ${me.payment_mode==='auto'?'O pagamento é confirmado automaticamente pelo banco.':'Após pagar, envie o comprovante para conferência.'}</p>
  <div class="cl-periods">${me.renew_plans.map(p=>`<button class="cl-period" data-plan="${p.id}"><span>${p.days>=365?'12 meses':p.days>=180?'6 meses':p.days>=90?'3 meses':'30 dias'}</span><strong>${money(p.price)}</strong><small>${p.days>30?money(Math.round(p.price/(p.days/30)))+'/mês':'mensal'}</small></button>`).join('')}</div></section><div id="cl-pay"></div>`
  :`<section class="cl-card cl-center"><h3>Renovação pelo portal indisponível</h3><p class="cl-muted">${c.status==='teste'||c.status==='sem_plano'?'Contrate seu primeiro plano pelo nosso bot no WhatsApp ou Telegram.':'Abra um chamado em Suporte e nossa equipe ajuda você a renovar.'}</p><button class="cl-primary" data-tab-go="suporte">Abrir chamado</button></section>`;
 }else{
  v.innerHTML=`<div class="cl-grid"><section class="cl-card"><h3>Suporte Shelby</h3><p class="cl-muted">Descreva o problema: nossa IA tenta resolver primeiro e, se não resolver, a equipe recebe o chamado com o resumo.</p><form id="cl-ticket-form"><label for="cl-subject">Assunto</label><input id="cl-subject" name="subject" maxlength="120" placeholder="Ex.: Canal travando na TV" required><label for="cl-text">Descreva o problema</label><textarea id="cl-text" name="text" rows="5" maxlength="4000" placeholder="Aparelho, aplicativo e mensagem de erro. Nunca envie senhas." required></textarea><button class="cl-primary">Enviar chamado</button></form></section>
  <section class="cl-card"><h3>Meus chamados</h3>${me.tickets.length?me.tickets.map(t=>`<details class="cl-ticket" ${t.status==='open'?'open':''}><summary><span>#${t.id} · ${esc(t.subject||t.category||'Atendimento')}</span><span class="cl-badge ${t.status==='open'?'info':'muted'}">${t.status==='open'?'Aberto':'Encerrado'}</span></summary>
  <div class="cl-thread">${(t.messages.length?t.messages:[{direction:'incoming',text:t.summary,created:t.created}]).map(m=>`<div class="cl-msg ${m.direction==='incoming'?'me':'team'}"><small>${m.direction==='outgoing'?'Equipe Shelby Systems':m.direction==='ai'?'Assistente IA Shelby':'Você'} · ${new Date(m.created*1000).toLocaleString('pt-BR')}</small><p>${esc(m.text)}</p></div>`).join('')}</div>
  ${t.status==='open'&&t.origin==='cliente'?`<form class="cl-reply" data-ticket="${t.id}"><input name="text" maxlength="4000" placeholder="Escreva uma mensagem…" required><button class="cl-primary">Enviar</button></form>`:''}</details>`).join(''):'<p class="cl-muted">Você ainda não abriu chamados.</p>'}</section></div>`;
 }
}
async function startRenew(planId,btn){
 document.querySelectorAll('.cl-period').forEach(b=>b.classList.toggle('selected',b===btn));
 const box=$('#cl-pay');box.innerHTML='<section class="cl-card cl-center"><span class="cl-spinner"></span><p>Gerando seu Pix…</p></section>';
 const r=await api('/api/cliente/renew','POST',{plan_id:planId});
 if(r.mode==='auto'){
  box.innerHTML=`<section class="cl-card cl-pix"><div class="cl-pix-qr">${r.qr_base64?`<img alt="QR Code Pix" src="data:image/png;base64,${esc(r.qr_base64)}">`:'<div class="cl-qr-empty">Use o código copia e cola</div>'}</div>
  <div class="cl-pix-info"><span class="cl-label">PEDIDO #${r.order}</span><h3>${money(r.amount)}</h3><p class="cl-muted">${esc(r.plan)} · válido por ${esc(r.minutes)} min</p>
  <label for="cl-copy-code">Pix copia e cola</label><textarea id="cl-copy-code" readonly rows="3">${esc(r.copy_paste)}</textarea><button class="cl-primary" id="cl-copy">Copiar código Pix</button>
  <p class="cl-wait" id="cl-pay-status"><span class="cl-dot"></span>Aguardando pagamento… a confirmação aparece aqui automaticamente.</p></div></section>`;
  poll=setInterval(()=>checkOrder(r.order),5000);
 }else{
  box.innerHTML=`<section class="cl-card cl-pix manual"><div class="cl-pix-info"><span class="cl-label">PEDIDO #${r.order}</span><h3>${money(r.amount)}</h3><p class="cl-muted">${esc(r.plan)}</p>
  <dl><dt>Chave Pix</dt><dd><code id="cl-key">${esc(r.pix_key)}</code> <button class="cl-link" id="cl-copy-key">Copiar</button></dd><dt>Favorecido</dt><dd>${esc(r.pix_name)}</dd><dt>Instituição</dt><dd>${esc(r.pix_bank)}</dd></dl>
  <p class="cl-muted">Confira o favorecido antes de pagar. Depois, envie o comprovante (imagem ou PDF até 5 MB).</p>
  <form id="cl-proof" data-order="${r.order}"><input type="file" name="file" accept="image/*,application/pdf" required><button class="cl-primary">Enviar comprovante</button></form></div></section>`;
 }
 box.scrollIntoView({behavior:'smooth',block:'start'});
}
async function checkOrder(id){try{const s=await api('/api/cliente/orders/'+id+'/status');const el=$('#cl-pay-status');if(!el)return clearInterval(poll);
 if(s.paid){clearInterval(poll);el.className='cl-wait ok';el.innerHTML='✅ Pagamento confirmado! Nossa equipe já está preparando sua renovação.';me=await api('/api/cliente/me');}
 else if(s.status==='cancelled'){clearInterval(poll);el.textContent='Pedido cancelado. Gere um novo Pix.';}}catch(e){}}

/* ------------------------------------------------ eventos */
document.addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;try{
 if(b.dataset.tab)view(b.dataset.tab);
 else if(b.dataset.tabGo)view(b.dataset.tabGo);
 else if(b.dataset.plan){b.disabled=true;try{await startRenew(Number(b.dataset.plan),b);}finally{b.disabled=false;}}
 else if(b.id==='cl-copy'){const t=$('#cl-copy-code');t.select();await navigator.clipboard.writeText(t.value).catch(()=>document.execCommand('copy'));toast('Código Pix copiado. Cole no app do seu banco.');}
 else if(b.id==='cl-copy-key'){await navigator.clipboard.writeText($('#cl-key').textContent).catch(()=>{});toast('Chave Pix copiada.');}
 else if(b.id==='cl-plans'){const box=$('#cl-plans-box');box.innerHTML='<p class="cl-muted">Carregando planos…</p>';try{const r=await api('/api/cliente/planos-robos');publicPlans=r.plans;box.innerHTML=r.plans.map(p=>`<div class="cl-plan-mini"><div><b>Plano ${esc(p.name)}</b> · ${money(p.price_launch||p.price_base)}/mês<small>${p.max_robots} robô(s) · até ${p.max_groups} grupos${p.forwarding?' · encaminhamento incluso':''}</small></div><button class="cl-primary cl-subscribe" type="button" data-subscribe="${p.id}">Assinar</button></div>`).join('')+`<p class="cl-muted">Shelby Coins para extras: ${r.credit_packs.map(p=>p.coins+' por '+money(p.price)).join(' · ')}</p><p class="cl-fine">${esc(r.payment_note)}</p>`;}catch(e){box.innerHTML='<p class="cl-muted">Planos indisponíveis agora. Chame nosso bot no WhatsApp ou Telegram.</p>';}}
 else if(b.dataset.subscribe){checkoutPlan=publicPlans.find(p=>String(p.id)===b.dataset.subscribe);if(!checkoutPlan)throw Error('Plano indisponível.');const box=$('#cl-plans-box');box.innerHTML=`<form id="cl-checkout-form" class="cl-checkout" novalidate>
  <span class="cl-checkout-step">PASSO 1 DE 3 · ASSINAR</span><h3>Seus dados para o acesso</h3>
  <p class="cl-muted">Sem criar conta antes. A conta nasce após o pagamento.</p>
  <div class="cl-checkout-plan"><div><b>Plano ${esc(checkoutPlan.name)}</b><small>${checkoutPlan.max_robots} robô(s) · até ${checkoutPlan.max_groups} grupos</small></div><strong>${money(checkoutPlan.price_launch||checkoutPlan.price_base)}/mês</strong></div>
  <label for="cl-buyer-name">Nome completo</label><input id="cl-buyer-name" autocomplete="name" placeholder="Seu nome" required>
  <label for="cl-buyer-email">E-mail</label><input id="cl-buyer-email" type="email" autocomplete="email" placeholder="voce@email.com" value="${esc(knownEmail)}" required>
  <label for="cl-buyer-phone">Telefone / WhatsApp com DDD</label><input id="cl-buyer-phone" inputmode="tel" autocomplete="tel" placeholder="(62) 99999-9999" required>
  <input id="cl-buyer-website" class="cl-honeypot" tabindex="-1" autocomplete="off" aria-hidden="true">
  <p class="cl-checkout-note">É neste e-mail que o acesso chega.</p>
  <button class="cl-primary" type="submit">Continuar para o Pix</button>
  <button class="cl-ghost cl-alt-login" id="cl-checkout-back" type="button">Voltar aos planos</button>
  <p class="cl-fine">Nada de senha agora. Você define depois, pelo e-mail.</p></form>`;
  const phoneInput=$('#cl-buyer-phone');phoneInput.oninput=()=>{phoneInput.value=fmtPhone(phoneInput.value);};$('#cl-buyer-name').focus();}
 else if(b.id==='cl-checkout-back'){showLogin('email');setTimeout(()=>$('#cl-plans')?.click(),0);}
 else if(b.id==='cl-copy-checkout-pix'){await navigator.clipboard.writeText($('#cl-checkout-pix-key').textContent).catch(()=>{});toast('Chave Pix copiada.');}
 else if(b.dataset.eye){const i=document.getElementById(b.dataset.eye);i.type=i.type==='password'?'text':'password';i.focus();}
 else if(b.id==='cl-use-phone'){showLogin('phone');}
 else if(b.id==='cl-use-email'){showLogin('email');}
 else if(b.id==='cl-forgot'){knownEmail=$('#cl-email')?.value||knownEmail;showLogin('forgot');}
 else if(b.id==='cl-define-password'){knownEmail=me?.customer?.email||knownEmail;showLogin('set-password');}
 else if(b.id==='cl-skip-password'){await loadDashboard();}
 else if(b.id==='cl-change'){showLogin('phone');}
 else if(b.id==='cl-resend'){await requestCode();}
 else if(b.id==='cl-logout'){await api('/api/cliente/logout','POST',{});me=null;showLogin();}
}catch(err){toast(err.message);}});
document.addEventListener('submit',async e=>{const f=e.target;e.preventDefault();const btn=f.querySelector('button');if(btn)btn.disabled=true;try{
 if(f.id==='cl-email-form'){knownEmail=$('#cl-email').value.trim();const r=await api('/api/cliente/login','POST',{email:knownEmail,password:$('#cl-password').value,remember:$('#cl-remember').checked});knownEmail=r.email||knownEmail;await loadDashboard();toast('Bem-vindo(a)!');}
 else if(f.id==='cl-forgot-form'){knownEmail=$('#cl-forgot-email').value.trim();const r=await api('/api/cliente/password-reset/request','POST',{email:knownEmail});toast(r.message);showLogin('email');}
 else if(f.id==='cl-checkout-form'){if(!checkoutPlan)throw Error('Escolha um plano.');knownEmail=$('#cl-buyer-email').value.trim();const r=await api('/api/cliente/assinar','POST',{plan_id:checkoutPlan.id,name:$('#cl-buyer-name').value.trim(),email:knownEmail,phone:$('#cl-buyer-phone').value,website:$('#cl-buyer-website').value});const box=$('#cl-plans-box');box.innerHTML=`<section class="cl-checkout cl-checkout-done"><span class="cl-checkout-step">PASSO 2 DE 3 · PAGAMENTO</span><h3>Pague com Pix</h3><p class="cl-muted">Confirmou o pagamento, a conta é criada sozinha.</p><div class="cl-checkout-plan"><div><b>Plano ${esc(r.plan)}</b><small>Pedido #${r.request}</small></div><strong>${money(r.amount)}/mês</strong></div>${r.manual_pix?`<dl class="cl-checkout-pix"><dt>Chave Pix</dt><dd><code id="cl-checkout-pix-key">${esc(r.manual_pix.pix_key)}</code></dd><dt>Favorecido</dt><dd>${esc(r.manual_pix.pix_name)}</dd><dt>Instituição</dt><dd>${esc(r.manual_pix.pix_bank)}</dd></dl><button class="cl-primary" id="cl-copy-checkout-pix" type="button">Copiar chave Pix</button><p class="cl-fine">Confira o favorecido antes de pagar e envie o comprovante para a equipe no WhatsApp ou Telegram.</p>`:'<p class="cl-checkout-note">A equipe vai te enviar o Pix e conferir o pagamento. O Pix automático ainda não está ligado.</p>'}<ol class="cl-checkout-steps"><li>Pagamento confirmado</li><li>Conta criada automaticamente</li><li>E-mail de acesso enviado</li></ol><p class="cl-fine">${esc(r.message)} Sem botão de criar conta. Só quem comprou entra.</p></section>`;box.scrollIntoView({behavior:'smooth',block:'center'});}
 else if(f.id==='cl-reset-form'){const r=await api('/api/cliente/password-reset/confirm','POST',{token:resetToken,password:$('#cl-new-password').value,confirm_password:$('#cl-confirm-password').value});resetToken='';toast(r.message);await loadDashboard();}
 else if(f.id==='cl-set-password-form'){const r=await api('/api/cliente/password','POST',{email:$('#cl-set-email').value.trim(),password:$('#cl-set-password').value,confirm_password:$('#cl-set-confirm').value});knownEmail=r.email||knownEmail;toast('Senha definida. Agora você entra com e-mail e senha.');await loadDashboard();}
 else if(f.id==='cl-phone-form'){phone=$('#cl-phone').value.replace(/\D/g,'');rememberPhone=$('#cl-remember-phone').checked;if(phone.length<10)throw Error('Informe o telefone com DDD.');await requestCode();}
 else if(f.id==='cl-code-form'){const code=$('#cl-code').value;if(code.length!==6)throw Error('Digite os 6 dígitos.');const r=await api('/api/cliente/verify','POST',{phone,code,remember:rememberPhone});knownEmail=r.email||knownEmail;if(!r.has_password){showLogin('set-password');toast('Bem-vindo(a)! Defina sua senha para o próximo acesso.');}else{await loadDashboard();toast('Bem-vindo(a)!');}}
 else if(f.id==='cl-ticket-form'){const r=await api('/api/cliente/tickets','POST',{subject:f.elements.subject.value,text:f.elements.text.value});toast('Chamado #'+r.id+' aberto. Responderemos por aqui.');me=await api('/api/cliente/me');view('suporte');}
 else if(f.dataset.ticket){await api('/api/cliente/tickets/'+f.dataset.ticket+'/messages','POST',{text:f.elements.text.value});me=await api('/api/cliente/me');view('suporte');}
 else if(f.id==='cl-proof'){const fd=new FormData(f);await api('/api/cliente/orders/'+f.dataset.order+'/proof','POST',fd,true);f.outerHTML='<p class="cl-wait ok">✅ Comprovante recebido. Avisaremos após a conferência.</p>';}
}catch(err){toast(err.message);}finally{if(btn&&document.body.contains(btn))btn.disabled=false;}});
if(resetToken){history.replaceState(null,'',location.pathname);showLogin('reset');}else loadDashboard();
})();
