/* Marketing simples 1.7.0 · Nova campanha limpa no celular.
   Contatos, Grupos ou Ambos mostram as listas na mesma tela, com busca
   e caixinhas para marcar só quem quer. Contatos têm filtro de
   reativação (sem conversa há 30/90/180 dias). Nada vem marcado
   sozinho numa campanha nova e só contato autorizado pode ser marcado.
   A conexão e as marcações já vão para Agendar envio, onde o servidor
   revalida consentimento, SAIR e as proteções anti-spam. Com duas
   conexões, cada uma aparece rotulada: Marketing exclusivo ou
   Atendimento + Marketing em modo moderado (ritmo mais lento, travado
   no servidor, para proteger o número principal). Sem escolha salva,
   a exclusiva vem selecionada para poupar o número que atende. */
(function(){
 const KEY='shelby-campaign-target:';
 const SEL='shelby-campaign-groups:';
 const PEOPLE_SEL='shelby-campaign-contacts:';
 const store={
  get(id){try{return localStorage.getItem(KEY+(id||'new'))||localStorage.getItem(KEY+'last')||'people';}catch(e){return 'people';}},
  set(id,v){try{localStorage.setItem(KEY+(id||'new'),v);localStorage.setItem(KEY+'last',v);}catch(e){}},
  getSelection(id){
   try{
    const raw=localStorage.getItem(SEL+(id||'new'))||localStorage.getItem(SEL+'last');
    const data=raw?JSON.parse(raw):null;
    return data&&Array.isArray(data.groups)?data:null;
   }catch(e){return null;}
  },
  setSelection(id,data){
   try{
    const raw=JSON.stringify(data);
    localStorage.setItem(SEL+(id||'new'),raw);localStorage.setItem(SEL+'last',raw);
   }catch(e){}
  },
  getPeopleSelection(id){
   try{
    const raw=localStorage.getItem(PEOPLE_SEL+(id||'new'))||localStorage.getItem(PEOPLE_SEL+'last');
    const data=raw?JSON.parse(raw):null;
    return data&&Array.isArray(data.contacts)?data:null;
   }catch(e){return null;}
  },
  setPeopleSelection(id,data){
   try{
    const raw=JSON.stringify(data);
    localStorage.setItem(PEOPLE_SEL+(id||'new'),raw);localStorage.setItem(PEOPLE_SEL+'last',raw);
   }catch(e){}
  }
 };
 const escHtml=value=>{
  if(typeof esc==='function')return esc(value);
  return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 };
 const normalize=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 const groupOf=label=>{
  const t=(label||'').trim();
  if(/^interesse:/i.test(t))return 'Interesses';
  if(/^não quer ofertas/i.test(t))return 'Não quer ofertas';
  return 'Situação do cliente';
 };
 function groupTags(box){
  const opts=box.querySelector('.seg-tag-options');
  if(!opts||opts.dataset.grouped||!opts.querySelector('[data-seg-campaign-tag]'))return;
  opts.dataset.grouped='1';
  const groups={};
  [...opts.querySelectorAll('.seg-tag-option')].forEach(el=>{
   const name=groupOf(el.textContent);
   (groups[name]=groups[name]||[]).push(el);
  });
  opts.innerHTML='';
  ['Situação do cliente','Interesses','Não quer ofertas'].forEach(name=>{
   if(!groups[name])return;
   const sec=document.createElement('div');sec.className='mk-tag-group';
   sec.innerHTML='<h4>'+name+'</h4>';
   const row=document.createElement('div');row.className='mk-tag-row';
   groups[name].forEach(el=>{
    const span=el.querySelector('span');
    if(span)span.textContent=span.textContent.replace(/^Interesse:\s*/i,'').replace(/^Não quer ofertas\s*·\s*/i,'');
    row.append(el);
   });
   sec.append(row);opts.append(sec);
  });
 }
 function collapseTags(f){
  const box=f.querySelector('.seg-campaign');
  if(!box||box.dataset.simple)return;
  box.dataset.simple='1';
  const details=document.createElement('details');details.className='mk-tags';
  const summary=document.createElement('summary');
  const count=()=>box.querySelectorAll('[data-seg-campaign-tag]:checked').length;
  /* Só reescreve se mudou: reescrever sempre dentro do MutationObserver
     abaixo gerava mutação nova a cada pintura e congelava a tela
     (botões de canal/destino paravam de responder) assim que as
     etiquetas terminavam de carregar em produção. */
  const paint=()=>{const n=count();const html='🏷️ Etiquetas do público <small>opcional'+(n?' · '+n+' selecionada(s)':' · sem filtro')+'</small><span class="mk-tags-chevron" aria-hidden="true">⌄</span>';if(summary.innerHTML!==html)summary.innerHTML=html;};
  const legend=box.querySelector('legend');if(legend)legend.remove();
  const note=box.querySelector('.ui-footnote');
  if(note)note.textContent='Refine quem recebe: a pessoa precisa ter todas as etiquetas marcadas e ter autorizado promoções neste canal.';
  details.append(summary);
  [...box.childNodes].forEach(n=>details.append(n));
  box.append(details);
  if(count())details.open=true;
  paint();groupTags(box);
  let grouping=false;
  const obs=new MutationObserver(()=>{
   if(grouping)return;grouping=true;
   try{groupTags(box);paint();}finally{grouping=false;}
  });
  obs.observe(box,{childList:true,subtree:true});
  box.addEventListener('change',paint);
 }
 const editorBase=campaignEditor;
 campaignEditor=function(id){
  editorBase(id);
  const f=document.querySelector('#campaign-form');
  if(!f||f.dataset.simple)return;
  f.dataset.simple='1';f.classList.add('mk-simple');
  const channelLabel=f.elements.channel?.closest('label');
  const audienceLabel=f.elements.audience?.closest('label');
  if(!channelLabel)return;
  /* Destino logo após o canal: 3 opções grandes, sem campo name para
     não misturar no salvar do rascunho (mesmo cuidado das etiquetas). */
  const dest=document.createElement('fieldset');dest.className='mk-dest';
  dest.innerHTML='<legend>Enviar para</legend><div class="mk-dest-row" role="radiogroup" aria-label="Destino da campanha">'
   +[['people','👤','Contatos'],['groups','👥','Grupos'],['both','👤👥','Ambos']].map(([v,icon,label])=>
     '<button type="button" role="radio" aria-checked="false" data-mk-target="'+v+'"><span aria-hidden="true">'+icon+'</span>'+label+'</button>').join('')
   +'</div><p class="mk-dest-hint" aria-live="polite"></p>';
  channelLabel.after(dest);
  /* Canal em botões visíveis (a caixinha escondia as opções no celular):
     WhatsApp, Telegram ou E-mail. O select original fica oculto só para
     guardar o valor de WhatsApp/Telegram no salvar do rascunho. */
  channelLabel.hidden=true;
  const channelBox=document.createElement('fieldset');channelBox.className='mk-channel';
  channelBox.innerHTML='<legend>Canal</legend><div class="mk-channel-row" role="radiogroup" aria-label="Canal da campanha">'
   +[['whatsapp','💬','WhatsApp'],['telegram','✈️','Telegram'],['email','✉️','E-mail']].map(([v,icon,label])=>
     '<button type="button" role="radio" aria-checked="false" data-mk-channel="'+v+'"><span aria-hidden="true">'+icon+'</span>'+label+'</button>').join('')
   +'</div><p class="mk-channel-hint" aria-live="polite"></p>';
  const emailBox=document.createElement('section');emailBox.className='mk-email-box';emailBox.hidden=true;
  emailBox.innerHTML='<h3>✉️ E-mail marketing com IA</h3><p>A campanha de e-mail abre na área própria: a IA gera 3 variações com banner clicável e botão, você aprova a prévia e só aí o sistema dispara pelo Brevo gratuito, só para quem autorizou.</p><button type="button" class="mk-email-open" data-mk-open-email>Abrir E-mail marketing com IA</button>';
  channelLabel.after(channelBox,emailBox);
  let emailMode=false;
  let revealOnChannelChange=false;
  const paintChannel=()=>{
   channelBox.querySelectorAll('[data-mk-channel]').forEach(b=>{
    const on=emailMode?b.dataset.mkChannel==='email':b.dataset.mkChannel===f.elements.channel.value;
    b.classList.toggle('active',on);b.setAttribute('aria-checked',on?'true':'false');
   });
   channelBox.querySelector('.mk-channel-hint').textContent=emailMode
    ?'E-mail abre a área de IA e banner, com aprovação antes do disparo.'
    :(f.elements.channel.value==='telegram'?'Telegram: contatos, grupos e canais onde o bot está.':'WhatsApp: contatos e grupos do número conectado.');
  };
  emailBox.addEventListener('click',e=>{
   if(!e.target.closest('[data-mk-open-email]'))return;
   if(typeof closeDrawer==='function')closeDrawer();
   const target=document.querySelector('#emkt-ai')||document.querySelector('#emkt-card');
   if(target){target.scrollIntoView({behavior:'smooth',block:'start'});target.classList.add('mk-email-flash');setTimeout(()=>target.classList.remove('mk-email-flash'),1800);}
   else if(typeof toast==='function')toast('Role a página de Marketing até E-mail marketing com IA.');
  });
  f.addEventListener('submit',e=>{if(emailMode){e.preventDefault();e.stopImmediatePropagation();}},true);

  /* Segunda opção: seleção de grupos/canais nesta mesma tela. */
  const contactPicker=document.createElement('section');
  contactPicker.className='mk-group-picker mk-contact-picker';contactPicker.hidden=true;
  contactPicker.setAttribute('aria-label','Escolher contatos autorizados');
  dest.after(contactPicker);
  const picker=document.createElement('section');
  picker.className='mk-group-picker';picker.hidden=true;
  picker.setAttribute('aria-label','Escolher grupos e canais');
  contactPicker.after(picker);
  /* Toque precisa entrar na configuração: rola a gaveta até a área certa,
     destaca e foca o título. Sem isso, no celular a troca acontecia fora
     da vista e parecia que o botão não fazia nada. */
  const revealConfig=el=>{
   if(!el)return;
   setTimeout(()=>{
    const scroller=el.closest('dialog,.ui-drawer,#ui-drawer,#drawer');
    if(scroller&&scroller.scrollHeight>scroller.clientHeight){
     const top=scroller.scrollTop+el.getBoundingClientRect().top-scroller.getBoundingClientRect().top-14;
     scroller.scrollTo({top:Math.max(0,top),behavior:'smooth'});
     /* Se a rolagem suave não sair do lugar (gaveta/dialog), entra direto. */
     setTimeout(()=>{if(Math.abs(scroller.scrollTop-top)>24)scroller.scrollTop=Math.max(0,top);},520);
    }else el.scrollIntoView({behavior:'smooth',block:'start'});
    el.classList.remove('mk-config-flash');void el.offsetWidth;el.classList.add('mk-config-flash');
    const heading=el.querySelector('h3')||el;
    heading.setAttribute('tabindex','-1');
    heading.focus({preventScroll:true});
    setTimeout(()=>el.classList.remove('mk-config-flash'),1800);
   },60);
  };
  const currentConfig=()=>currentTarget==='groups'?picker:contactPicker;
  const saved=store.getSelection(id);
  let currentTarget='people';
  let currentChannel=f.elements.channel.value;
  let selectedAccount=saved?.channel===currentChannel?Number(saved.accountId)||0:0;
  /* Campanha nova começa sem nada marcado. Só restaura marcações ao
     reabrir uma campanha já existente. */
  let selected=new Set(id&&saved?.channel===currentChannel?saved.groups.map(Number):[]);
  let visibleGroups=[];
  let loadToken=0;
  const savedPeople=store.getPeopleSelection(id);
  if(!selectedAccount&&savedPeople?.channel===currentChannel)selectedAccount=Number(savedPeople.accountId)||0;
  let selectedContacts=new Set(id&&savedPeople?.channel===currentChannel?savedPeople.contacts.map(Number):[]);
  let visibleContacts=[];
  let contactLoadToken=0;
  let contactFilterDays=0;
  const persist=()=>store.setSelection(id,{channel:currentChannel,accountId:selectedAccount,groups:[...selected]});
  const persistContacts=()=>store.setPeopleSelection(id,{channel:currentChannel,accountId:selectedAccount,contacts:[...selectedContacts]});
  const isModerate=a=>a?.purpose==='both';
  const purposeLabel=a=>isModerate(a)?'Atendimento + Marketing · modo moderado':'Marketing exclusivo';
  const moderateNote='🐢 Modo moderado: esta conexão também atende clientes, então o ritmo é mais lento (até 30 envios/dia, mínimo de 10 min entre contatos e 30 min entre grupos) para proteger o número principal.';
  /* Sem escolha salva, prefere a exclusiva: o número que atende fica poupado. */
  const pickDefault=accounts=>{
   if(!accounts.some(a=>Number(a.id)===selectedAccount))
    selectedAccount=Number((accounts.find(a=>!isModerate(a))||accounts[0]).id);
  };
  const connectionCards=(accounts,attr)=>accounts.length>1
   ?'<div class="mk-conn" role="radiogroup" aria-label="Conexão de envio">'
    +accounts.map(a=>'<button type="button" role="radio" aria-checked="'+(Number(a.id)===selectedAccount)+'" class="mk-conn-card'+(Number(a.id)===selectedAccount?' active':'')+(isModerate(a)?' is-moderate':'')+'" '+attr+'="'+a.id+'"><b>'+escHtml(a.name)+'</b><small>'+purposeLabel(a)+'</small></button>').join('')
    +'</div>'
   :'<p class="mk-picker-connection">Conexão: <b>'+escHtml(accounts[0].name)+'</b> · '+purposeLabel(accounts[0])+'</p>';
  const modeNote=accounts=>{
   const a=accounts.find(x=>Number(x.id)===selectedAccount)||accounts[0];
   return isModerate(a)?'<p class="mk-mode-note">'+moderateNote+'</p>':'';
  };
  const counterText=()=>{
   const selectable=visibleGroups.filter(g=>g.available&&g.authorized).length;
   return selected.size+' de '+selectable+' selecionado(s)'+(selected.size?'':' · nada é marcado sozinho');
  };
  const paintCounter=()=>{
   const counter=picker.querySelector('[data-mk-group-counter]');
   if(counter)counter.textContent=counterText();
   const warning=picker.querySelector('[data-mk-group-warning]');
   if(warning)warning.hidden=selected.size>0;
   const clear=picker.querySelector('[data-mk-group-clear]');
   if(clear)clear.disabled=selected.size===0;
  };
  const groupItem=g=>{
   const kind=g.kind==='channel'?'📢 Canal':'👥 Grupo';
   if(!g.available)return '<label class="mk-picker-item is-off"><input type="checkbox" disabled data-mk-group="'+g.id+'"><span><b>'+escHtml(g.name)+'</b><small>'+kind+' · indisponível nesta conexão</small></span></label>';
   if(!g.authorized)return '<label class="mk-picker-item is-off"><input type="checkbox" disabled data-mk-group="'+g.id+'"><span><b>'+escHtml(g.name)+'</b><small>'+kind+' · sem autorização do admin</small></span></label>';
   return '<label class="mk-picker-item"><input type="checkbox" data-mk-group="'+g.id+'"'+(selected.has(Number(g.id))?' checked':'')+'><span><b>'+escHtml(g.name)+'</b><small>'+kind+' · autorizado</small></span></label>';
  };

  const contactCounterText=()=>{
   return selectedContacts.size+' de '+visibleContacts.filter(c=>c.authorized).length+' selecionado(s)'+(selectedContacts.size?'':' · nada é marcado sozinho');
  };
  const paintContactCounter=()=>{
   const counter=contactPicker.querySelector('[data-mk-contact-counter]');
   if(counter)counter.textContent=contactCounterText();
   const warning=contactPicker.querySelector('[data-mk-contact-warning]');
   if(warning)warning.hidden=selectedContacts.size>0;
   const clear=contactPicker.querySelector('[data-mk-contact-clear]');
   if(clear)clear.disabled=selectedContacts.size===0;
  };
  const lastTalkText=contact=>{
   if(contact.days_since===null||contact.days_since===undefined)return 'sem conversa registrada';
   if(contact.days_since<=0)return 'conversou hoje';
   if(contact.days_since===1)return 'sem conversa há 1 dia';
   return 'sem conversa há '+contact.days_since+' dias';
  };
  const contactItem=contact=>contact.authorized
   ?'<label class="mk-picker-item" data-mk-contact-days="'+(contact.days_since??99999)+'"><input type="checkbox" data-mk-contact="'+contact.id+'"'+(selectedContacts.has(Number(contact.id))?' checked':'')+'><span><b>'+escHtml(contact.name)+'</b><small>👤 Autorizado · '+lastTalkText(contact)+(contact.days_since>=90?' · reativação':'')+'</small></span></label>'
   :'<label class="mk-picker-item is-off" data-mk-contact-days="'+(contact.days_since??99999)+'"><input type="checkbox" disabled data-mk-contact="'+contact.id+'"><span><b>'+escHtml(contact.name)+'</b><small>⏳ Aguardando autorização · '+escHtml(contact.reason||'não autorizou promoções neste canal')+'</small></span></label>';
  const applyContactFilters=()=>{
   const input=contactPicker.querySelector('[data-mk-contact-search]');
   const term=normalize(input?.value.trim()||'');let shown=0;
   contactPicker.querySelectorAll('.mk-picker-item').forEach(item=>{
    const days=Number(item.dataset.mkContactDays||0);
    const match=item.querySelector('[data-mk-contact]:checked')||((!term||normalize(item.textContent).includes(term))&&(!contactFilterDays||days>=contactFilterDays));
    item.hidden=!match;if(match)shown++;
   });
   const empty=contactPicker.querySelector('[data-mk-contact-empty]');
   if(empty)empty.hidden=shown>0;
  };
  async function loadContactPicker(){
   if(currentTarget==='groups'){contactPicker.hidden=true;return;}
   contactPicker.hidden=false;
   const token=++contactLoadToken;
   contactPicker.innerHTML='<div class="mk-picker-head"><div><h3>Escolha os contatos</h3><p>Só quem autorizou promoções neste canal. Marque só os que você quer.</p></div></div><p class="mk-picker-status">Carregando contatos autorizados…</p>';
   let accounts=[];
   try{accounts=typeof loadAccounts==='function'?await loadAccounts():await api('/api/accounts');}
   catch(e){if(token===contactLoadToken)contactPicker.innerHTML='<p class="mk-picker-status is-error">Não consegui carregar as conexões deste canal.</p>';return;}
   if(token!==contactLoadToken||currentTarget==='groups')return;
   accounts=(accounts||[]).filter(a=>a.channel===currentChannel&&a.purpose!=='attendance');
   if(!accounts.length){
    contactPicker.innerHTML='<div class="mk-picker-head"><div><h3>Escolha os contatos</h3><p>Só quem autorizou promoções neste canal. Marque só os que você quer.</p></div></div><p class="mk-picker-status is-error">Nenhuma conexão de Marketing neste canal. Conecte em Bots e serviços.</p>';
    return;
   }
   pickDefault(accounts);
   let data={contacts:[],hidden:0};
   try{data=await api('/api/ui/marketing/contacts?account_id='+selectedAccount);}
   catch(e){if(token===contactLoadToken)contactPicker.innerHTML='<p class="mk-picker-status is-error">Não consegui listar os contatos autorizados desta conexão.</p>';return;}
   if(token!==contactLoadToken||currentTarget==='groups')return;
   visibleContacts=data.contacts||[];
   const allowed=new Set(visibleContacts.filter(contact=>contact.authorized).map(contact=>Number(contact.id)));
   selectedContacts=new Set([...selectedContacts].filter(contactId=>allowed.has(contactId)));
   const account=accounts.find(a=>Number(a.id)===selectedAccount)||accounts[0];
   contactPicker.innerHTML=
    '<div class="mk-picker-head"><div><h3>Escolha os contatos</h3><p>Só quem autorizou promoções neste canal. Marque só os que você quer; os desmarcados não recebem.</p></div><strong data-mk-contact-counter>'+contactCounterText()+'</strong></div>'
    +connectionCards(accounts,'data-mk-contact-account')
    +modeNote(accounts)
    +'<div class="mk-contact-filters" role="group" aria-label="Filtrar por tempo sem conversa">'
    +[[0,'Todos'],[30,'Sem conversa há 30+ dias'],[90,'90+ dias · reativação'],[180,'180+ dias']].map(([days,label])=>'<button type="button" data-mk-contact-filter="'+days+'" class="'+(contactFilterDays===days?'active':'')+'" aria-pressed="'+(contactFilterDays===days)+'">'+label+'</button>').join('')
    +'</div>'
    +'<div class="mk-picker-tools"><label class="mk-picker-search"><span aria-hidden="true">⌕</span><input type="search" data-mk-contact-search placeholder="Buscar pelo nome" aria-label="Buscar contato pelo nome"></label><button type="button" data-mk-contact-clear>Limpar</button></div>'
    +'<div class="mk-picker-list">'
    +(visibleContacts.length?visibleContacts.map(contactItem).join(''):'<p class="mk-picker-status">Nenhum contato conhecido nesta conexão ainda. Quando alguém conversar e autorizar promoções neste canal, por exemplo enviando QUERO RECEBER, aparece aqui.</p>')
    +(visibleContacts.length?'<p class="mk-picker-status" data-mk-contact-empty hidden>Nenhum contato nesse filtro. Tente outro período ou limpe a busca.</p>':'')+'</div>'
    +(visibleContacts.some(c=>!c.authorized)?'<p class="mk-picker-note">Contato com ⏳ ainda não pode receber: a caixinha libera sozinha quando a pessoa autorizar promoções neste canal.</p>':'')
    +'<p class="mk-picker-warning" data-mk-contact-warning>Escolha pelo menos um contato autorizado para continuar.</p>'
    +(data.limits?'<p class="mk-picker-note">📊 Hoje nesta conexão: '+(data.sent_today||0)+' envio(s) · restam até '+(data.remaining_today??data.limits.daily_limit)+' de '+data.limits.daily_limit+(data.next_at&&data.next_at*1000>Date.now()?' · próximo envio liberado às '+new Date(data.next_at*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}):'')+'. Nada sai sem você aprovar e agendar.</p>':'')
    +'<p class="mk-picker-note">🛡️ Proteções anti-spam automáticas: '+(isModerate(account)
      ?'mínimo de 10 min entre contatos (padrão 15 min), até 30 envios/dia'
      :'mínimo de 3 min entre contatos (padrão 5 min)')
      +', variação aleatória, pausa longa a cada poucos envios, aquecimento do número e mesma pessoa só a cada 3 dias — mesmo usando as duas conexões.</p>';
   paintContactCounter();applyContactFilters();persistContacts();
  }
  contactPicker.addEventListener('change',e=>{

   if(!e.target.matches('[data-mk-contact]')||e.target.disabled)return;
   const contactId=Number(e.target.dataset.mkContact);
   if(e.target.checked)selectedContacts.add(contactId);else selectedContacts.delete(contactId);
   paintContactCounter();persistContacts();
  });
  contactPicker.addEventListener('input',e=>{
   if(e.target.matches('[data-mk-contact-search]'))applyContactFilters();
  });
  contactPicker.addEventListener('click',e=>{
   const conn=e.target.closest('[data-mk-contact-account]');
   if(conn){
    if(Number(conn.dataset.mkContactAccount)===selectedAccount)return;
    selectedAccount=Number(conn.dataset.mkContactAccount);selectedContacts.clear();selected.clear();
    persistContacts();persist();loadContactPicker();
    if(currentTarget!=='people')loadPicker();
    return;
   }
   const filter=e.target.closest('[data-mk-contact-filter]');
   if(filter){
    contactFilterDays=Number(filter.dataset.mkContactFilter);
    contactPicker.querySelectorAll('[data-mk-contact-filter]').forEach(button=>{
     const on=Number(button.dataset.mkContactFilter)===contactFilterDays;
     button.classList.toggle('active',on);button.setAttribute('aria-pressed',on?'true':'false');
    });
    filter.scrollIntoView({block:'nearest',inline:'center'});
    applyContactFilters();return;
   }
   if(!e.target.closest('[data-mk-contact-clear]'))return;
   selectedContacts.clear();
   contactPicker.querySelectorAll('[data-mk-contact]:checked').forEach(input=>{input.checked=false;});
   paintContactCounter();persistContacts();
  });
  async function loadPicker(){
   if(currentTarget==='people'){picker.hidden=true;return;}
   picker.hidden=false;
   const token=++loadToken;
   const telegram=currentChannel==='telegram';
   const noun=telegram?'grupos e canais':'grupos';
   picker.innerHTML='<div class="mk-picker-head"><div><h3>Escolha os '+noun+'</h3><p>Marque só os que você quer. Os desmarcados não recebem.</p></div></div><p class="mk-picker-status">Carregando '+noun+' da conexão…</p>';
   let accounts=[];
   try{accounts=typeof loadAccounts==='function'?await loadAccounts():await api('/api/accounts');}
   catch(e){if(token===loadToken)picker.innerHTML='<p class="mk-picker-status is-error">Não consegui carregar as conexões deste canal.</p>';return;}
   if(token!==loadToken||currentTarget==='people')return;
   accounts=(accounts||[]).filter(a=>a.channel===currentChannel&&a.purpose!=='attendance');
   if(!accounts.length){
    picker.innerHTML='<div class="mk-picker-head"><div><h3>Escolha os '+noun+'</h3><p>Marque só os que você quer. Os desmarcados não recebem.</p></div></div><p class="mk-picker-status is-error">Nenhuma conexão de Marketing neste canal. Conecte em Bots e serviços e sincronize os '+noun+'.</p>';
    return;
   }
   pickDefault(accounts);
   let groups=[];
   try{groups=await api('/api/accounts/'+selectedAccount+'/groups');}
   catch(e){if(token===loadToken)picker.innerHTML='<p class="mk-picker-status is-error">Não consegui listar os '+noun+' desta conexão.</p>';return;}
   if(token!==loadToken||currentTarget==='people')return;
   visibleGroups=groups||[];
   const account=accounts.find(a=>Number(a.id)===selectedAccount)||accounts[0];
   const connected=account.status==='connected';
   const allowed=new Set(visibleGroups.filter(g=>g.available&&g.authorized).map(g=>Number(g.id)));
   selected=new Set([...selected].filter(groupId=>allowed.has(groupId)));
   picker.innerHTML=
    '<div class="mk-picker-head"><div><h3>Escolha os '+noun+'</h3><p>Marque só os que você quer. Os desmarcados não recebem.</p></div><strong data-mk-group-counter>'+counterText()+'</strong></div>'
    +connectionCards(accounts,'data-mk-group-account')
    +modeNote(accounts)
    +'<div class="mk-picker-tools"><label class="mk-picker-search"><span aria-hidden="true">⌕</span><input type="search" data-mk-group-search placeholder="Buscar pelo nome" aria-label="Buscar '+(telegram?'grupo ou canal':'grupo')+' pelo nome"></label><button type="button" data-mk-group-clear>Limpar</button></div>'
    +'<div class="mk-picker-list">'
    +(!connected?'<p class="mk-picker-status is-error">Esta conexão está '+(account.status==='qr_required'||account.status==='code_required'?'aguardando conexão por QR Code/código':'desconectada')+'. Conecte em Bots e serviços, na área do Marketing, e depois toque em Sincronizar.</p>':'')
    +(visibleGroups.length?visibleGroups.map(groupItem).join(''):'<p class="mk-picker-status">Nenhum '+(telegram?'grupo ou canal reconhecido':'grupo reconhecido')+' nesta conexão ainda.'+(connected?' Toque em Sincronizar grupos para atualizar a lista agora.':'')+'</p>')
    +'<button type="button" class="mk-picker-sync" data-mk-group-sync>🔄 Sincronizar '+(telegram?'grupos e canais':'grupos')+'</button>'
    +'<p class="mk-picker-status" data-mk-group-empty hidden>Nenhum resultado para essa busca.</p></div>'
    +'<p class="mk-picker-warning" data-mk-group-warning>Escolha pelo menos um '+(telegram?'grupo ou canal':'grupo')+' para continuar.</p>'
    +'<p class="mk-picker-note">🛡️ Proteções anti-spam automáticas: '+(isModerate(accounts.find(a=>Number(a.id)===selectedAccount))
      ?'mínimo de 30 min entre '+(telegram?'grupos/canais':'grupos')+' (padrão 45 min), máximo de 3 por dia'
      :'mínimo de 10 min entre '+(telegram?'grupos/canais':'grupos')+' (padrão 15 min), máximo de 10 por dia')
      +', variação aleatória, pausa longa e mesmo '+(telegram?'grupo/canal':'grupo')+' só a cada 3 dias — mesmo usando as duas conexões.</p>';
   paintCounter();persist();
  }
  picker.addEventListener('change',e=>{

   if(!e.target.matches('[data-mk-group]')||e.target.disabled)return;
   const groupId=Number(e.target.dataset.mkGroup);
   if(e.target.checked)selected.add(groupId);else selected.delete(groupId);
   paintCounter();persist();
  });
  picker.addEventListener('input',e=>{
   if(!e.target.matches('[data-mk-group-search]'))return;
   const term=normalize(e.target.value.trim());let shown=0;
   picker.querySelectorAll('.mk-picker-item').forEach(item=>{
    const match=item.querySelector('[data-mk-group]:checked')||!term||normalize(item.textContent).includes(term);
    item.hidden=!match;if(match)shown++;
   });
   const empty=picker.querySelector('[data-mk-group-empty]');
   if(empty)empty.hidden=shown>0;
  });
  picker.addEventListener('click',e=>{
   const conn=e.target.closest('[data-mk-group-account]');
   if(conn){
    if(Number(conn.dataset.mkGroupAccount)===selectedAccount)return;
    selectedAccount=Number(conn.dataset.mkGroupAccount);selected.clear();selectedContacts.clear();
    persist();persistContacts();loadPicker();
    if(currentTarget!=='groups')loadContactPicker();
    return;
   }
   const sync=e.target.closest('[data-mk-group-sync]');
   if(sync){
    sync.disabled=true;sync.textContent='Sincronizando…';
    api('/api/accounts/'+selectedAccount+'/action','POST',{action:'groups'})
     .then(()=>{let tries=0;const poll=setInterval(()=>{tries++;loadPicker();if(tries>=3)clearInterval(poll);},4000);})
     .catch(()=>{sync.disabled=false;sync.textContent='Não consegui sincronizar. Tentar de novo';});
    return;
   }
   if(!e.target.closest('[data-mk-group-clear]'))return;
   selected.clear();
   picker.querySelectorAll('[data-mk-group]:checked').forEach(input=>{input.checked=false;});
   paintCounter();persist();
  });
  const hint=dest.querySelector('.mk-dest-hint');
  const apply=(v,reveal=false)=>{
   currentTarget=v;
   dest.querySelectorAll('[data-mk-target]').forEach(b=>{
    const on=b.dataset.mkTarget===v;
    b.classList.toggle('active',on);b.setAttribute('aria-checked',on?'true':'false');
   });
   const tg=currentChannel==='telegram';
   hint.textContent=v==='people'
    ?'Escolha abaixo, um a um, os contatos que autorizaram promoções neste canal.'
    :v==='groups'
     ?(tg?'Escolha abaixo os grupos e canais onde o bot está.':'Escolha abaixo os grupos que o número participa.')
     :(tg?'Marque abaixo os contatos autorizados e os grupos/canais.':'Marque abaixo os contatos autorizados e os grupos.');
   /* Público e etiquetas só fazem sentido para contatos. */
   const onlyGroups=v==='groups';
   if(audienceLabel)audienceLabel.hidden=onlyGroups;
   const tags=f.querySelector('.seg-campaign');if(tags)tags.hidden=onlyGroups;
   store.set(id,v);
   if(v==='people'){loadToken++;picker.hidden=true;}else loadPicker();
   if(v==='groups'){contactLoadToken++;contactPicker.hidden=true;}else loadContactPicker();
   if(reveal)revealConfig(v==='groups'?picker:contactPicker);
  };
  dest.addEventListener('click',e=>{
   const b=e.target.closest('[data-mk-target]');if(b)apply(b.dataset.mkTarget,true);
  });
  channelBox.addEventListener('click',e=>{
   const b=e.target.closest('[data-mk-channel]');if(!b)return;
   const v=b.dataset.mkChannel;
   if(v==='email'){
    emailMode=true;f.classList.add('mk-email-mode');emailBox.hidden=false;
    loadToken++;contactLoadToken++;picker.hidden=true;contactPicker.hidden=true;
    paintChannel();revealConfig(emailBox);return;
   }
   emailMode=false;f.classList.remove('mk-email-mode');emailBox.hidden=true;
   if(f.elements.channel.value!==v){revealOnChannelChange=true;f.elements.channel.value=v;f.elements.channel.dispatchEvent(new Event('change'));}
   else apply(currentTarget||store.get(id),true);
   paintChannel();
  });
  f.elements.channel.addEventListener('change',()=>{
   const nextChannel=f.elements.channel.value;
   if(nextChannel!==currentChannel){currentChannel=nextChannel;selectedAccount=0;selected.clear();selectedContacts.clear();visibleGroups=[];visibleContacts=[];contactFilterDays=0;}
   apply(currentTarget||store.get(id),revealOnChannelChange);revealOnChannelChange=false;paintChannel();
  });
  collapseTags(f);paintChannel();
  apply(store.get(id));
  /* Mensagem mais curta e exemplo recolhido: menos rolagem. */
  const ta=f.elements.content;if(ta)ta.rows=5;
  const sample=f.querySelector('.mk-sample');
  if(sample&&!sample.dataset.simple){
   sample.dataset.simple='1';
   const d=document.createElement('details');d.className='mk-sample-fold';
   const s=document.createElement('summary');s.textContent='Exemplo de como chega';
   const title=sample.querySelector('b');if(title)title.remove();
   d.append(s);[...sample.childNodes].forEach(n=>d.append(n));sample.append(d);
  }
  /* Ações fixas embaixo: conferir e salvar sem rolar até o fim. */
  const check=f.querySelector('#campaign-check');
  const submit=f.querySelector('[type=submit]');
  if(check&&submit&&!f.querySelector('.mk-actions')){
   const bar=document.createElement('div');bar.className='mk-actions';
   bar.append(check,submit);f.append(bar);
  }
 };
 /* Contatos marcados na campanha entram no público e na confirmação do
    agendamento. O servidor confere autorização de novo antes de enviar. */
 const apiBase=api;
 api=async function(path,method,body){
  const match=String(path).match(/\/api\/ui\/marketing\/campaigns\/(\d+)\/(schedule|audience)$/);
  if(match&&(method||'GET')==='POST'&&body){
   if(['people','both'].includes(body.target)){
    const selection=store.getPeopleSelection(Number(match[1]));
    body={...body,contacts:selection?.contacts||[]};
   }
   const f=document.querySelector('#campaign-schedule');
   if(f&&f.elements.mk_people_minutes){
    body={...body,
     people_interval_minutes:Number(f.elements.mk_people_minutes.value)||5,
     group_interval_minutes:Number(f.elements.mk_group_minutes.value)||15,
     pause_every:Number(f.elements.mk_pause_every.value)||8,
     pause_minutes:Number(f.elements.mk_pause_minutes.value)||20,
     humanize:true};
   }
  }
  return apiBase(path,method,body);
 };
 /* Destino, conexão e marcações da campanha já vêm selecionados
    ao agendar. O usuário ainda pode mudar tudo antes de confirmar. */
 const scheduleBase=campaignSchedule;
 campaignSchedule=async function(id){
  await scheduleBase(id);
  const f=document.querySelector('#campaign-schedule');
  if(!f||!f.elements.target)return;
  /* Intervalos anti-ban configuráveis em minutos, com pisos humanos:
     contatos mínimo 3 (padrão 5), grupos mínimo 10 (padrão 15),
     variação aleatória sempre e pausa longa a cada poucos envios. */
  if(!f.elements.mk_people_minutes){
   const box=document.createElement('fieldset');box.className='mk-pace';
   box.innerHTML='<legend>🛡️ Ritmo anti-ban (minutos)</legend>'
    +'<div class="mk-pace-grid">'
    +'<label>Entre contatos<input type="number" name="mk_people_minutes" min="3" max="120" step="1" value="5"><small>mínimo 3 min</small></label>'
    +'<label>Entre grupos/canais<input type="number" name="mk_group_minutes" min="10" max="240" step="1" value="15"><small>mínimo 10 min</small></label>'
    +'<label>Pausa longa a cada<input type="number" name="mk_pause_every" min="3" max="50" step="1" value="8"><small>envios</small></label>'
    +'<label>Duração da pausa<input type="number" name="mk_pause_minutes" min="10" max="180" step="5" value="20"><small>minutos</small></label>'
    +'</div><p class="mk-picker-note">O intervalo varia sozinho (+0% a +80%) para não parecer robô. Nada dispara sem você conferir o público e confirmar.</p>';
   const anchor=f.elements.interval_minutes?.closest('label')||f.elements.target.closest('label');
   if(anchor)anchor.after(box);else f.append(box);
   if(f.elements.interval_minutes){f.elements.interval_minutes.value=5;f.elements.interval_minutes.min=3;}
  }
  /* Rótulo de cada conexão no agendamento e ritmo do modo: na que também
     atende, os campos já nascem no modo moderado (o servidor trava igual). */
  let scheduleAccounts=[];
  try{scheduleAccounts=typeof loadAccounts==='function'?await loadAccounts():await apiBase('/api/accounts');}catch(e){}
  const moderateNote='🐢 Modo moderado: esta conexão também atende clientes, então o ritmo é mais lento (até 30 envios/dia, mínimo de 10 min entre contatos e 30 min entre grupos) para proteger o número principal.';
  const applyScheduleMode=()=>{
   const sel=f.elements.account_id;if(!sel)return;
   const acc=(scheduleAccounts||[]).find(a=>Number(a.id)===Number(sel.value));
   const moderate=acc?.purpose==='both';
   let note=f.querySelector('[data-mk-mode-note]');
   if(!note){
    note=document.createElement('p');note.className='mk-mode-note';note.dataset.mkModeNote='1';
    (sel.closest('label')||sel).after(note);
   }
   note.textContent=moderate?moderateNote:'';note.hidden=!moderate;
   const set=(name,value,min,max,hint)=>{
    const input=f.elements[name];if(!input)return;
    input.value=value;input.min=min;if(max)input.max=max;else input.removeAttribute('max');
    const small=input.closest('label')?.querySelector('small');if(small&&hint)small.textContent=hint;
   };
   if(moderate){
    set('mk_people_minutes',15,10,120,'mínimo 10 min · modo moderado');
    set('mk_group_minutes',45,30,240,'mínimo 30 min · modo moderado');
    set('mk_pause_every',5,3,5,'envios · modo moderado');
    set('mk_pause_minutes',45,30,180,'minutos · modo moderado');
    if(f.elements.daily_limit){f.elements.daily_limit.max=30;if(Number(f.elements.daily_limit.value)>30)f.elements.daily_limit.value=30;}
    if(f.elements.interval_minutes){f.elements.interval_minutes.value=15;f.elements.interval_minutes.min=10;}
   }else{
    set('mk_people_minutes',5,3,120,'mínimo 3 min');
    set('mk_group_minutes',15,10,240,'mínimo 10 min');
    set('mk_pause_every',8,3,50,'envios');
    set('mk_pause_minutes',20,10,180,'minutos');
    if(f.elements.daily_limit)f.elements.daily_limit.removeAttribute('max');
    if(f.elements.interval_minutes){f.elements.interval_minutes.value=5;f.elements.interval_minutes.min=3;}
   }
  };
  if(f.elements.account_id&&scheduleAccounts?.length){
   [...f.elements.account_id.options].forEach(option=>{
    const acc=scheduleAccounts.find(a=>Number(a.id)===Number(option.value));
    if(acc&&!option.dataset.mkLabeled){
     option.dataset.mkLabeled='1';
     option.textContent=option.textContent.trim()+' — '+(acc.purpose==='both'?'Atendimento + Marketing · modo moderado':'Marketing exclusivo');
    }
   });
   f.elements.account_id.addEventListener('change',applyScheduleMode);
  }
  const target=store.get(id);
  const selection=store.getSelection(id)||store.getPeopleSelection(id);
  if(selection?.accountId&&f.elements.account_id
     &&[...f.elements.account_id.options].some(o=>Number(o.value)===Number(selection.accountId))){
   f.elements.account_id.value=String(selection.accountId);
  }
  applyScheduleMode();
  f.elements.target.value=target;
  f.elements.target.dispatchEvent(new Event('change'));
  if(!['groups','both'].includes(target)||!selection?.groups?.length)return;
  const wanted=new Set(selection.groups.map(Number));
  const deadline=Date.now()+5000;
  const mark=()=>{
   const boxes=[...f.querySelectorAll('[name=group]')];
   if(!boxes.length)return false;
   boxes.forEach(box=>{
    const on=wanted.has(Number(box.value));
    if(box.checked!==on){box.checked=on;box.dispatchEvent(new Event('change'));}
   });
   return true;
  };
  if(mark())return;
  const observer=new MutationObserver(()=>{if(mark()||Date.now()>deadline)observer.disconnect();});
  observer.observe(f,{childList:true,subtree:true});
  setTimeout(()=>observer.disconnect(),5100);
 };
})();
