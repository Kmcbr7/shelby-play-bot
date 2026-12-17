/* Perfil pessoal e contatos Master, separados da gestão de clientes. */
const avatarOptions=[['homem1','Homem 1'],['mulher1','Mulher 1'],['mulher2','Mulher 2'],['homem2','Homem 2']];
function normalizeAvatar(kind){return {'robot':'homem1','man':'homem1','woman':'mulher1'}[kind]||(avatarOptions.some(([v])=>v===kind)?kind:'homem1');}
function avatarMarkup(kind){const v=normalizeAvatar(kind),label=avatarOptions.find(([x])=>x===v)[1];return `<img class="avatar-photo" src="/static/shelby-play/avatar-${v}.webp?v=3.2.0" alt="${label}" draggable="false">`;}
function applyAvatar(kind){
 const v=normalizeAvatar(kind);
 document.querySelectorAll('.header-user-icon,.sidebar-foot .avatar').forEach(el=>{el.dataset.avatar=v;el.innerHTML=avatarMarkup(v);});
}
async function refreshProfile(){
 const p=await api('/api/profile');
 document.querySelector('.header-account strong').textContent=p.name;
 document.querySelector('.header-account small').textContent='MASTER · SHELBY SYSTEMS';
 document.querySelector('.account-dropdown-heading strong').textContent=p.name;
 document.querySelector('.account-dropdown-heading small').textContent='Conta Master · Acesso administrativo';
 applyAvatar(p.avatar);
 const foot=document.querySelector('.sidebar-foot>div');if(foot?.firstChild)foot.firstChild.textContent=p.name;
 return p;
}
async function profileDrawer(){
 const p=await refreshProfile();
 openDrawer('Meu perfil',`<div class="ui-profile"><span class="ui-avatar large profile-avatar-large" data-avatar="${normalizeAvatar(p.avatar)}">${avatarMarkup(p.avatar)}</span><div><h3>${esc(p.name)}</h3><span class="ui-chip positive">Master</span></div></div><form id="own-profile-form" class="ui-admin-form"><label>Seu nome<input name="name" value="${esc(p.name)}" minlength="2" maxlength="80" required autocomplete="name"></label><label>E-mail de acesso<input name="email" type="email" value="${esc(p.email)}" maxlength="254" required autocomplete="username"></label><fieldset class="avatar-picker"><legend>Foto do perfil</legend><div class="avatar-options">${avatarOptions.map(([v,l])=>`<label class="avatar-option"><input type="radio" name="avatar" value="${v}" ${normalizeAvatar(p.avatar)===v?'checked':''}><span class="avatar-choice" data-avatar="${v}">${avatarMarkup(v)}</span><small>${l}</small></label>`).join('')}</div></fieldset><label>Senha atual · necessária ao alterar o e-mail<input name="current_password" type="password" autocomplete="current-password"></label><p id="own-profile-error" role="alert"></p><button type="submit" class="gold">Salvar perfil</button></form><div class="ui-heading-actions"><button data-profile-action="master">Contatos Master do bot</button><button data-profile-action="security">Segurança da conta</button></div>`);
 $('#own-profile-form').onsubmit=async e=>{e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;try{await api('/api/profile','PUT',Object.fromEntries(new FormData(e.target)));await refreshProfile();await profileDrawer();toast('Perfil atualizado.');}catch(err){$('#own-profile-error').textContent=err.message;}finally{if(btn.isConnected)btn.disabled=false;}};
}
function normalizeMasterContacts(value,channel){
 const label=channel==='whatsapp'?'WhatsApp':'Telegram',items=[];
 const clean=String(value||'').normalize('NFKC').replace(/[\u200b-\u200d\ufeff]/g,'');
 clean.split(/[,;\r\n]+/).forEach((raw,index)=>{
  const entry=raw.trim();if(!entry)return;
  let normalized,valid,hint;
  if(channel==='whatsapp'){
   normalized=entry.replace(/^\+/,'').replace(/[\s().\-\/]/g,'');
   valid=/^[1-9]\d{9,14}$/.test(normalized)&&(!normalized.startsWith('55')||[12,13].includes(normalized.length));
   hint='use DDI + DDD + número, com ou sem +, espaços e pontuação, um por linha';
  }else{
   normalized=entry.replace(/^\+/,'').replace(/[\s().]/g,'');
   valid=/^[1-9]\d{4,19}$/.test(normalized);
   hint='use somente o ID numérico pessoal positivo, sem @ e sem sinal de menos, um por linha';
  }
  if(!valid)throw new Error(`${label}, linha ${index+1}: ${hint}`);
  if(!items.includes(normalized))items.push(normalized);
 });
 if(items.length>20)throw new Error(`${label}: cadastre até 20 identidades Master`);
 return items.join('\n');
}
async function masterContactsDrawer(){
 const s=await api('/api/config/settings');
 openDrawer('Contatos Master do bot',`<div class="ui-context"><strong>Seu contato, suas validações</strong><p>WhatsApp: número verificado pelo canal. Telegram: ID numérico pessoal. A regra de um teste por cliente continua ativa.</p></div><form id="own-master-form" class="ui-admin-form"><label class="ui-check-label"><input name="master_enabled" type="checkbox" ${s.master_enabled==='true'?'checked':''}> Habilitar Área Master nos contatos cadastrados</label><label>WhatsApp com DDI e DDD<textarea name="master_whatsapp_phones" placeholder="5511999999999 · um por linha">${esc(s.master_whatsapp_phones||'')}</textarea></label><label>ID numérico pessoal do Telegram<textarea name="master_telegram_ids" placeholder="Envie /me ao bot · um ID por linha">${esc(s.master_telegram_ids||'')}</textarea></label><p class="ui-footnote">Depois de salvar, envie /master ou Menu ao bot. As validações Master não têm limite de quantidade no sistema e ficam em histórico próprio. Cada geração usa seu fornecedor real.</p><p id="own-master-error" role="alert"></p><button class="gold" type="submit">Salvar contatos Master</button></form><div class="ui-heading-actions"><button data-master-history="true">Histórico Master</button><button data-profile-action="profile">Voltar ao perfil</button></div>`);
 $('#own-master-form').onsubmit=async e=>{e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;try{const b=Object.fromEntries(new FormData(e.target));b.master_enabled=String(e.target.elements.master_enabled.checked);try{b.master_whatsapp_phones=normalizeMasterContacts(b.master_whatsapp_phones,'whatsapp');}catch(err){e.target.elements.master_whatsapp_phones.focus();throw err;}try{b.master_telegram_ids=normalizeMasterContacts(b.master_telegram_ids,'telegram');}catch(err){e.target.elements.master_telegram_ids.focus();throw err;}e.target.elements.master_whatsapp_phones.value=b.master_whatsapp_phones;e.target.elements.master_telegram_ids.value=b.master_telegram_ids;await api('/api/config/settings','PUT',b);toast('Contatos Master salvos. Envie /master ao bot.');}catch(err){$('#own-master-error').textContent=err.message;}finally{btn.disabled=false;}};
}
async function securityDrawer(){
 const p=await refreshProfile();
 openDrawer('Segurança da conta',`<div class="ui-context"><strong>Verificação em duas etapas</strong><p>${p.two_factor_enabled?'Ativada na sua conta.':'Ainda não configurada. Consulte o guia de instalação para ativar.'}</p></div><h3>Alterar senha</h3><form id="own-password-form" class="ui-admin-form"><label>Senha atual<input type="password" name="current_password" required autocomplete="current-password"></label><label>Nova senha · mínimo 12 caracteres<input type="password" name="new_password" required minlength="12" maxlength="256" autocomplete="new-password"></label><label>Confirme a nova senha<input type="password" name="confirm_password" required minlength="12" maxlength="256" autocomplete="new-password"></label><p id="own-password-error" role="alert"></p><button type="submit" class="gold">Atualizar senha</button><p class="ui-footnote">A atualização encerra as outras sessões do seu usuário e mantém esta sessão.</p></form><button data-profile-action="profile">Voltar ao perfil</button>`);
 $('#own-password-form').onsubmit=async e=>{e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;try{await api('/api/profile/password','PUT',Object.fromEntries(new FormData(e.target)));e.target.reset();toast('Senha atualizada. Outras sessões encerradas.');}catch(err){$('#own-password-error').textContent=err.message;}finally{btn.disabled=false;}};
}
document.addEventListener('click',async e=>{const b=e.target.closest('[data-profile-action]');if(!b)return;setAccountMenu(false);try{if(b.dataset.profileAction==='profile')await profileDrawer();if(b.dataset.profileAction==='master')await masterContactsDrawer();if(b.dataset.profileAction==='security')await securityDrawer();}catch(err){toast(err.message);}});
refreshProfile().catch(()=>{});
