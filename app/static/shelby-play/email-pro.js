/* E-mail do sistema 2.7.0 · Brevo (HTTPS) ou SMTP no Meu perfil: recibo de pagamento e
   recuperação de senha. Envolve profileDrawer() e adiciona a seção
   "E-mail do sistema" logo abaixo dos dados pessoais, junto do e-mail
   usado na recuperação. É o único lugar de configuração de e-mail.
   Os campos NÃO usam atributo name: assim o salvar do perfil
   (FormData do formulário) nunca mistura os dados de e-mail. */
icons.mail='M3 5h18v14H3z M3 7l9 6 9-6';

const emSecurityPorts={starttls:587,ssl:465,none:25};
const emEmailOk=v=>/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v||'');

function emField(label,key,opts={}){
 return `<label class="${opts.wide?'em-wide':''}"><span>${label}${opts.state!==undefined?` · <b class="${opts.state?'em-ok':'em-pending'}">${opts.state?'Configurada':'Pendente'}</b>`:''}</span>`+
 `<input data-em="${key}" type="${opts.type||'text'}" value="${opts.value!==undefined?esc(opts.value):''}"`+
 `${opts.ph?` placeholder="${esc(opts.ph)}"`:''}${opts.autocomplete?` autocomplete="${opts.autocomplete}"`:''}`+
 `${opts.inputmode?` inputmode="${opts.inputmode}"`:''}${opts.min?` min="${opts.min}" max="${opts.max}"`:''} spellcheck="false">`+
 `${opts.help?`<small class="em-help">${opts.help}</small>`:''}</label>`;
}
function emMsg(el,text,kind='info'){
 const box=el.querySelector('#em-msg');if(!box)return;
 box.textContent=text;box.className='em-msg '+kind;box.hidden=!text;
}
function emCollect(el){
 const get=k=>el.querySelector(`[data-em="${k}"]`);
 const body={
  smtp_enabled:get('smtp_enabled').checked,
  email_method:el.querySelector('[data-em="email_method"]:checked')?.value||'brevo',
  brevo_api_key:get('brevo_api_key').value.trim(),
  brevo_from_name:get('brevo_from_name').value.trim(),
  brevo_from_email:get('brevo_from_email').value.trim().toLowerCase(),
  clear_brevo_key:!!el.querySelector('[data-em="clear_brevo_key"]')?.checked,
  smtp_host:get('smtp_host').value.trim(),
  smtp_port:Number(get('smtp_port').value),
  smtp_security:get('smtp_security').value,
  smtp_username:get('smtp_username').value.trim(),
  smtp_password:get('smtp_password').value.replace(/\s+/g,''),
  smtp_from_name:get('smtp_from_name').value.trim(),
  smtp_from_email:get('smtp_from_email').value.trim(),
  email_receipt_enabled:get('email_receipt_enabled').checked,
  email_recovery_enabled:get('email_recovery_enabled').checked,
  clear_password:!!el.querySelector('[data-em="clear_password"]')?.checked
 };
 if(body.clear_password)body.smtp_password='';
 const fail=(key,text)=>{emMsg(el,'⚠️ '+text,'err');get(key)?.focus();return null;};
 body.smtp_host=body.smtp_host.toLowerCase();
 body.smtp_username=body.smtp_username.toLowerCase();
 body.smtp_from_email=body.smtp_from_email.toLowerCase();
 if(body.smtp_host==='smtp.gmail.com'){
  if(!body.smtp_username&&emEmailOk(body.smtp_from_email))body.smtp_username=body.smtp_from_email;
  if(!body.smtp_from_email&&emEmailOk(body.smtp_username))body.smtp_from_email=body.smtp_username;
  if(body.smtp_username&&!emEmailOk(body.smtp_username))
   return fail('smtp_username','No Gmail, o usuário é o seu e-mail completo, não o nome do aplicativo. Corrija o campo Usuário.');
  if(body.smtp_username&&body.smtp_from_email&&body.smtp_username!==body.smtp_from_email)
   return fail('smtp_from_email','No Gmail, usuário e e-mail do remetente precisam ser o mesmo e-mail. Deixe os dois iguais e teste de novo.');
  if(body.smtp_port===587&&body.smtp_security!=='starttls')
   return fail('smtp_security','No Gmail, a porta 587 usa segurança TLS. Troque para TLS ou use porta 465 com SSL.');
  if(body.smtp_port===465&&body.smtp_security!=='ssl')
   return fail('smtp_security','No Gmail, a porta 465 usa segurança SSL. Troque para SSL ou use porta 587 com TLS.');
 }
 if(!Number.isInteger(body.smtp_port)||body.smtp_port<1||body.smtp_port>65535)
  return fail('smtp_port','Porta inválida. Use um número de 1 a 65535 (geralmente 587 com TLS ou 465 com SSL).');
 if(body.smtp_host&&(/[\s/]/.test(body.smtp_host)||body.smtp_host.includes('://')))
  return fail('smtp_host','Servidor inválido. Use só o endereço, sem https:// — ex.: smtp.seuprovedor.com');
 if(body.smtp_from_email&&!emEmailOk(body.smtp_from_email))
  return fail('smtp_from_email','E-mail do remetente inválido. Confira o endereço que os clientes vão ver.');
 if(body.brevo_from_email&&!emEmailOk(body.brevo_from_email))
  return fail('brevo_from_email','E-mail do remetente do Brevo inválido. Use o endereço que você verificou no Brevo.');
 if(body.email_method==='brevo'){
  if(body.smtp_enabled&&!body.brevo_from_email)
   return fail('brevo_from_email','Para ligar pelo Brevo, preencha o e-mail do remetente verificado.');
 }else{
  if(body.smtp_enabled&&!body.smtp_host)
   return fail('smtp_host','Para ligar o e-mail, preencha o servidor SMTP do seu provedor.');
  if(body.smtp_enabled&&!body.smtp_from_email)
   return fail('smtp_from_email','Para ligar o e-mail, preencha o e-mail do remetente.');
 }
 return body;
}
async function emailSection(){
 let cfg;
 try{cfg=await api('/api/email/config');}
 catch(e){
  const err=document.createElement('section');err.className='card full em-section';err.id='email-pro';
  err.innerHTML=`<div class="em-hero"><div><span class="ui-kicker">E-MAIL DO SISTEMA</span><h3>Não foi possível carregar o <b>e-mail</b></h3><p>${esc(e.message)}</p></div></div><div class="em-actions"><button type="button" class="em-btn" data-em-retry>Tentar novamente</button></div>`;
  err.querySelector('[data-em-retry]').onclick=async()=>{const fresh=await emailSection();fresh.hidden=err.hidden;err.replaceWith(fresh);};
  return err;
 }
 const queue=cfg.queue||{};
 const pending=queue.pending||0,failed=queue.failed||0,sent=queue.sent||0;
 const status=!cfg.smtp_enabled?'Desligado':(cfg.configured?'Ligado e pronto':'Ligado, falta configurar');
 const el=document.createElement('section');el.className='card full em-section';el.id='email-pro';
 el.innerHTML=`
 <div class="em-hero"><div><span class="ui-kicker">E-MAIL DO SISTEMA</span><h3>Recibos e recuperação de senha <b>no automático</b></h3>
 <p>Use o <b>Brevo grátis</b> e a Shelby envia o recibo quando o Pix é confirmado e o link de recuperação quando você esquecer a senha do painel — pela internet, sem depender das portas que a hospedagem bloqueia. A chave fica guardada com criptografia e nunca aparece na tela.</p></div>
 <div class="em-kpis"><div><strong>${esc(status)}</strong><span>Situação do e-mail</span></div>
 <div><strong>${esc((cfg.email_method==='smtp'?cfg.smtp_from_email:cfg.brevo_from_email)||'Pendente')}</strong><span>Remetente · ${cfg.email_method==='smtp'?'Gmail/SMTP':'Brevo'}</span></div>
 <div><strong>${pending} na fila</strong><span>${failed?failed+' com falha · ':''}${sent} já enviado(s)</span></div></div></div>

 <div class="em-panel em-master"><label class="em-switch"><input type="checkbox" data-em="smtp_enabled" ${cfg.smtp_enabled?'checked':''}><i></i>
 <span><b data-em-enabled-label>${cfg.smtp_enabled?'E-mail ligado':'E-mail desligado'}</b><small>Você pode preencher tudo desligado, salvar, enviar um teste e só depois ligar.</small></span></label>
 <p class="em-help" data-em-enabled-hint hidden>Para ligar, complete o método escolhido aqui embaixo e clique em Salvar e-mail.</p></div>

 <div class="em-panel"><h4>${svg('mail')} Como a Shelby envia</h4>
 <div class="em-methods">
 <label class="em-method"><input type="radio" name="em-method" data-em="email_method" value="brevo" ${cfg.email_method!=='smtp'?'checked':''}>
 <span><b>Brevo (recomendado, grátis)</b><small>300 e-mails por dia, sem cartão. Funciona mesmo com as portas bloqueadas pela hospedagem.</small></span></label>
 <label class="em-method"><input type="radio" name="em-method" data-em="email_method" value="smtp" ${cfg.email_method==='smtp'?'checked':''}>
 <span><b>Gmail / SMTP (avançado)</b><small>Só funciona se a hospedagem liberar a saída nas portas 587/465.</small></span></label>
 </div></div>

 <div class="em-panel" data-em-panel="brevo"><h4>Brevo em 4 passos</h4>
 <ol class="em-steps">
 <li>Crie a conta grátis em <a href="https://www.brevo.com/pt/" target="_blank" rel="noopener">brevo.com</a> (sem cartão).</li>
 <li>No Brevo: <b>Configurações → Remetentes, domínios e IPs → Remetentes → Adicionar remetente</b>, com nome <b>Shelby Systems</b> e o seu e-mail. Digite o código de 6 dígitos que chegar nesse e-mail para verificar.</li>
 <li>Depois: <b>Configurações → SMTP e API → Chaves de API → Gerar uma nova chave</b>, nomeie “Shelby Systems” e copie a chave (começa com xkeysib-).</li>
 <li>Cole a chave aqui embaixo, confira o remetente, salve e envie o teste.</li>
 </ol>
 <div class="em-grid">
 ${emField('Chave do Brevo','brevo_api_key',{type:'password',state:cfg.brevo_key_configured,autocomplete:'new-password',wide:true,
   ph:cfg.brevo_key_configured?'Vazio preserva a chave salva':'Cole aqui a chave que começa com xkeysib-',
   help:'Guardada com criptografia e nunca mostrada de volta. Vazio preserva a chave já salva.'})}
 ${cfg.brevo_key_configured?`<label class="em-check em-wide"><input type="checkbox" data-em="clear_brevo_key"> Remover a chave salva ao clicar em Salvar e-mail</label>`:''}
 ${emField('Nome do remetente','brevo_from_name',{value:cfg.brevo_from_name||'Shelby Systems',ph:'Shelby Systems',help:'Nome que o cliente vê na caixa de entrada.'})}
 ${emField('E-mail do remetente verificado','brevo_from_email',{type:'email',value:cfg.brevo_from_email,ph:'seuemail@gmail.com',autocomplete:'off',help:'O mesmo e-mail que você verificou no Brevo com o código de 6 dígitos.'})}
 </div></div>

 <details class="em-advanced" data-em-panel="smtp" ${cfg.email_method==='smtp'?'open':''}><summary>Gmail / SMTP (avançado) — só se a hospedagem liberar as portas</summary>
 <div class="em-panel"><h4>${svg('mail')} Servidor de envio (SMTP)</h4>
 <p class="em-muted">Usa Gmail? Toque no botão abaixo que eu preencho servidor, porta e segurança certos. Aí é só colocar seu e-mail completo e a senha de aplicativo do Google.</p>
 <div class="em-actions"><button type="button" class="em-btn" data-em-gmail>Usar Gmail</button><span class="em-muted">Preenche smtp.gmail.com · porta 587 · TLS e iguala usuário e remetente.</span></div>
 <div class="em-grid">
 ${emField('Servidor SMTP','smtp_host',{value:cfg.smtp_host,ph:'smtp.seuprovedor.com',help:'Só o endereço, sem https:// no começo.'})}
 ${emField('Porta','smtp_port',{type:'number',value:cfg.smtp_port||587,min:1,max:65535,inputmode:'numeric',help:'587 com TLS · 465 com SSL.'})}
 <label><span>Segurança da conexão</span><select data-em="smtp_security">
  <option value="starttls" ${cfg.smtp_security==='starttls'?'selected':''}>TLS (recomendado)</option>
  <option value="ssl" ${cfg.smtp_security==='ssl'?'selected':''}>SSL</option>
  <option value="none" ${cfg.smtp_security==='none'?'selected':''}>Nenhuma (sem criptografia)</option></select>
  <small class="em-help">Use a opção indicada pelo seu provedor.</small></label>
 ${emField('Usuário','smtp_username',{value:cfg.smtp_username,ph:'seuemail@gmail.com',autocomplete:'off',help:'É o seu e-mail completo. No Gmail, não é o nome do aplicativo.'})}
 ${emField('Senha do e-mail','smtp_password',{type:'password',state:cfg.password_configured,autocomplete:'new-password',
   ph:cfg.password_configured?'Vazio preserva a senha salva':'Digite a senha do e-mail',
   help:'No Gmail, cole a senha de aplicativo de 16 caracteres. Os espaços são removidos automaticamente. Vazio preserva a senha já salva.'})}
 ${cfg.password_configured?`<label class="em-check em-wide"><input type="checkbox" data-em="clear_password"> Remover a senha salva ao clicar em Salvar e-mail</label>`:''}
 </div>
 <p class="em-warn" data-em-none-warn ${cfg.smtp_security==='none'?'':'hidden'}>⚠️ <b>Sem criptografia:</b> a senha e o conteúdo dos e-mails podem ser lidos no caminho. Use “Nenhuma” só em servidor interno ou teste — para valer, escolha TLS ou SSL.</p>
 </div>

 <div class="em-panel"><h4>Quem aparece como remetente</h4><div class="em-grid">
 ${emField('Nome do remetente','smtp_from_name',{value:cfg.smtp_from_name,ph:'Shelby Systems',help:'Nome que o cliente vê na caixa de entrada.'})}
 ${emField('E-mail do remetente','smtp_from_email',{type:'email',value:cfg.smtp_from_email,ph:'seuemail@gmail.com',autocomplete:'off',help:'No Gmail, repita aqui o mesmo e-mail do campo Usuário.'})}
 </div></div>
 </details>

 <div class="em-essentials">
 <div class="em-ess"><span aria-hidden="true">🧾</span><div><h4>Recibo por e-mail</h4>
 <p>Quando um pagamento é confirmado, o cliente com e-mail cadastrado recebe o recibo automaticamente, sem você precisar enviar nada.</p>
 <label class="em-switch"><input type="checkbox" data-em="email_receipt_enabled" ${cfg.email_receipt_enabled?'checked':''}><i></i> Enviar recibo ao confirmar pagamento</label></div></div>
 <div class="em-ess"><span aria-hidden="true">🔑</span><div><h4>Recuperação de senha</h4>
 <p>Se você esquecer a senha do painel, recebe um link seguro e temporário para criar outra. ${cfg.admin_email?`O link vai para <b>${esc(cfg.admin_email)}</b>.`:'<b>Atenção:</b> ainda não há e-mail de administrador cadastrado, então a recuperação não terá para onde enviar.'}</p>
 <label class="em-switch"><input type="checkbox" data-em="email_recovery_enabled" ${cfg.email_recovery_enabled?'checked':''}><i></i> Permitir recuperação de senha por e-mail</label></div></div>
 </div>

 <div class="em-actions"><button type="button" class="gold" data-em-save>Salvar e-mail</button>
 <span class="em-muted">Este botão salva só o e-mail do sistema. Nome e e-mail de acesso continuam no botão Salvar perfil, aqui em cima.</span></div>

 <div class="em-panel"><h4>Enviar e-mail de teste</h4>
 <p class="em-muted">Confira se está tudo certo antes de ligar para os clientes. O teste salva a configuração desta tela e envia uma mensagem de verdade${cfg.admin_email?` — vazio vai para o seu e-mail de administrador (<b>${esc(cfg.admin_email)}</b>)`:''}.</p>
 <div class="em-test-row"><input data-em="test_recipient" type="email" autocomplete="off" spellcheck="false" placeholder="${cfg.admin_email?esc(cfg.admin_email):'seu@email.com'}" aria-label="E-mail de destino do teste">
 <button type="button" class="em-btn" data-em-test>Enviar e-mail de teste</button></div></div>
 <p id="em-msg" class="em-msg" role="status" aria-live="polite" hidden></p>`;

 const get=k=>el.querySelector(`[data-em="${k}"]`);
 let prevSecurity=get('smtp_security').value;
 const methodPanels=()=>{const m=el.querySelector('[data-em="email_method"]:checked')?.value||'brevo';
  el.querySelector('[data-em-panel="brevo"]').hidden=m!=='brevo';
  const adv=el.querySelector('[data-em-panel="smtp"]');adv.hidden=m!=='smtp';if(m==='smtp')adv.open=true;};
 el.querySelectorAll('[data-em="email_method"]').forEach(r=>r.onchange=methodPanels);methodPanels();
 const clearBrevo=get('clear_brevo_key');
 if(clearBrevo)clearBrevo.onchange=()=>{const k=get('brevo_api_key');k.disabled=clearBrevo.checked;if(clearBrevo.checked)k.value='';};
 get('brevo_api_key').addEventListener('input',()=>{if(clearBrevo&&clearBrevo.checked){clearBrevo.checked=false;get('brevo_api_key').disabled=false;}});
 const gmailBtn=el.querySelector('[data-em-gmail]');
 if(gmailBtn)gmailBtn.onclick=()=>{
  get('smtp_host').value='smtp.gmail.com';
  get('smtp_port').value=587;
  get('smtp_security').value='starttls';prevSecurity='starttls';
  el.querySelector('[data-em-none-warn]').hidden=true;
  const user=get('smtp_username'),from=get('smtp_from_email');
  if(emEmailOk(user.value.trim()))from.value=user.value.trim().toLowerCase();
  else if(emEmailOk(from.value.trim()))user.value=from.value.trim().toLowerCase();
  emMsg(el,'✅ Gmail preenchido: servidor, porta 587 e TLS. Agora confira seu e-mail completo em Usuário e Remetente e cole a senha de aplicativo.','ok');
  (emEmailOk(user.value.trim())?get('smtp_password'):user).focus();
 };
 /* Enter dentro da seção não pode enviar o formulário do perfil. */
 el.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('input,select'))e.preventDefault();});
 get('smtp_enabled').onchange=e=>{
  el.querySelector('[data-em-enabled-label]').textContent=e.target.checked?'E-mail ligado':'E-mail desligado';
  el.querySelector('[data-em-enabled-hint]').hidden=!e.target.checked;
 };
 get('smtp_security').onchange=e=>{
  el.querySelector('[data-em-none-warn]').hidden=e.target.value!=='none';
  const port=get('smtp_port');
  if(Number(port.value)===emSecurityPorts[prevSecurity])port.value=emSecurityPorts[e.target.value];
  prevSecurity=e.target.value;
 };
 const clearBox=get('clear_password');
 if(clearBox)clearBox.onchange=()=>{const pw=get('smtp_password');pw.disabled=clearBox.checked;if(clearBox.checked)pw.value='';};
 get('smtp_password').addEventListener('input',()=>{if(clearBox&&clearBox.checked){clearBox.checked=false;get('smtp_password').disabled=false;}});

 const rerender=async opts=>{
  const fresh=await emailSection();fresh.hidden=el.hidden;el.replaceWith(fresh);
  if(opts.recipient)fresh.querySelector('[data-em="test_recipient"]').value=opts.recipient;
  if(opts.msg)emMsg(fresh,opts.msg,opts.kind||'ok');
  if(opts.focus)fresh.querySelector(`[data-em-${opts.focus}]`)?.focus();
 };
 const busy=(btn,on)=>{el.querySelectorAll('[data-em-save],[data-em-test]').forEach(b=>b.disabled=on);if(btn)btn.textContent=on?btn.dataset.busy:btn.dataset.label;};
 const saveBtn=el.querySelector('[data-em-save]'),testBtn=el.querySelector('[data-em-test]');
 saveBtn.dataset.label=saveBtn.textContent;saveBtn.dataset.busy='Salvando…';
 testBtn.dataset.label=testBtn.textContent;testBtn.dataset.busy='Enviando teste…';

 saveBtn.onclick=async()=>{
  const body=emCollect(el);if(!body)return;
  busy(saveBtn,true);emMsg(el,'Salvando a configuração de e-mail…');
  try{
   await api('/api/email/config','PUT',body);
   toast('E-mail salvo.');
   await rerender({focus:'save',msg:body.smtp_enabled?'✅ E-mail salvo e ligado. Envie um teste aqui embaixo para confirmar que chega.':'✅ E-mail salvo (ainda desligado). Envie um teste e ligue quando estiver tudo certo.'});
  }catch(err){emMsg(el,'⚠️ Não foi possível salvar: '+err.message,'err');busy(saveBtn,false);}
 };
 testBtn.onclick=async()=>{
  const recipient=get('test_recipient').value.trim();
  if(recipient&&!emEmailOk(recipient)){emMsg(el,'⚠️ E-mail de destino do teste inválido. Confira o endereço ou deixe vazio para usar o e-mail do administrador.','err');get('test_recipient').focus();return;}
  const body=emCollect(el);if(!body)return;
  busy(testBtn,true);emMsg(el,'Salvando a configuração e enviando o e-mail de teste…');
  try{await api('/api/email/config','PUT',body);}
  catch(err){emMsg(el,'⚠️ Não foi possível salvar antes do teste: '+err.message,'err');busy(testBtn,false);return;}
  try{
   const r=await api('/api/email/test','POST',{recipient});
   toast('E-mail de teste enviado.');
   await rerender({focus:'test',recipient,msg:'✅ '+(r.message||'E-mail de teste enviado. Confira a caixa de entrada e o spam.')});
  }catch(err){
   await rerender({focus:'test',recipient,kind:'err',
    msg:'⚠️ A configuração foi salva, mas o teste falhou: '+err.message});
  }
 };
 return el;
}

const emProfileBase=profileDrawer;
profileDrawer=async function(){
 await emProfileBase();
 const content=$('#ui-drawer-content');
 if(!content||content.querySelector('#email-pro'))return;
 const section=await emailSection();
 /* Se o usuário trocou de tela enquanto a configuração carregava, não injeta
    a seção em outra gaveta. */
 if(!content.isConnected||!content.querySelector('#own-profile-form')||content.querySelector('#email-pro'))return;
 const actions=content.querySelector(':scope > .ui-heading-actions');
 actions?content.insertBefore(section,actions):content.append(section);
};
