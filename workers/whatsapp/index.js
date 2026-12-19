const path=require('node:path');
const fs=require('node:fs');
const QRCode=require('qrcode');
const wpp=require('@wppconnect-team/wppconnect');
require('dotenv').config({path:path.resolve(__dirname,'../../.env'),quiet:true});
const BASE=(process.env.BACKEND_URL||'http://127.0.0.1:8000').replace(/\/$/,'');
const auth={Authorization:'Bearer '+process.env.WORKER_TOKEN};
const CONNECTION_ID=Number(process.env.CONNECTION_ID||0);
let attendance=true,marketing=false,lastGroupSync=0;
// Robô de grupos: finalidade própria, não atende e não faz Marketing.
let robot=null;const robotFlood=new Map(),robotWarned=new Map();
let client,status='starting',qr='',polling=false,qr_created=0,identity='',detail='',enabled=true,busy=false,lastCode='',epoch=0;
// v2.5.6: modo de vínculo — 'idle' (nada exibido até o admin escolher), 'qr' ou 'code' (pareamento pelo número).
let mode='idle',qrStarted=0,pair_code='',pair_created=0,pair_phone='';
let pendingQr=null,lastStartTry=0; // QR emitido antes do clique fica guardado, não descartado
const PAIR_TTL=160,QR_WINDOW=180000;
const IDLE_DETAIL='Escolha como conectar: Gerar QR Code ou Conectar com código.';
const data=process.env.WORKER_DATA||path.resolve(__dirname,'../../data/whatsapp');
fs.mkdirSync(data,{recursive:true});

async function backend(route,body){if(CONNECTION_ID){const base='/internal/accounts/'+CONNECTION_ID;if(route==='/internal/connection')route=base+'/heartbeat';else if(route==='/internal/channels/whatsapp')route=base+'/config';else if(route.startsWith('/internal/commands/whatsapp'))route=route.replace('/internal/commands/whatsapp',base+'/commands');else if(route==='/internal/outbox/whatsapp')route=base+'/outbox';else if(route==='/internal/events')route=base+'/events';else if(route.startsWith('/internal/media-allowed/whatsapp?peer=')){const peer=decodeURIComponent(route.split('peer=')[1]);route='/internal/media-allowed/whatsapp?peer='+encodeURIComponent('conn:'+CONNECTION_ID+':'+peer);}}const r=await fetch(BASE+route,{method:body===undefined?'GET':'POST',headers:{...auth,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(45000)});if(!r.ok)throw Error('Backend indisponível');return r.json();}
async function heartbeat(){try{await backend('/internal/connection',{channel:'whatsapp',status,qr,qr_created,identity,detail,pair_code,pair_created});}catch{console.warn('Não foi possível atualizar o estado de conexão.');}}
async function phoneOf(peer){if(/^\d{10,15}@c\.us$/.test(peer))return peer.split('@')[0];if(peer.endsWith('@lid')){const entry=await client.getPnLidEntry(peer);const p=typeof entry.phoneNumber==='string'?entry.phoneNumber:entry.phoneNumber?._serialized;const digits=String(p||'').split('@')[0].replace(/\D/g,'');return /^\d{10,15}$/.test(digits)?digits:null;}return null;}
const pendingDir=path.join(data,'pending-events');fs.mkdirSync(pendingDir,{recursive:true});
async function drainEvents(){for(const name of fs.readdirSync(pendingDir).filter(n=>n.endsWith('.json'))){const file=path.join(pendingDir,name);try{const event=JSON.parse(fs.readFileSync(file,'utf8'));await backend('/internal/events',event);fs.unlinkSync(file);}catch{break;}}}
// v2.5.4: canais (newsletter), listas de transmissão, status e grupos nunca viram atendimento.
const IGNORED_CHAT=/(@newsletter|@broadcast|@g\.us)$/i;
function ignoredChat(id){return !id||typeof id!=='string'||IGNORED_CHAT.test(id)||id==='status@broadcast';}
const MEDIA_TYPES={image:'image',sticker:'sticker',audio:'audio',ptt:'audio',video:'video',document:'document'};
// Nunca enviar o corpo base64 da mídia como texto: só a legenda (se houver) e o tipo.
function messageText(message){const media=MEDIA_TYPES[message.type]||(message.isMedia?'document':'');if(media){const caption=typeof message.caption==='string'?message.caption:'';return {text:caption.slice(0,4000),media};}return {text:typeof message.body==='string'?message.body.slice(0,4000):'',media:''};}

const LINK_RE=/(https?:\/\/|www\.|chat\.whatsapp\.com\/|wa\.me\/|t\.me\/|bit\.ly\/|tinyurl\.com\/)/i;
function robotGroup(peer){return Boolean(robot&&Array.isArray(robot.groups)&&robot.groups.includes(peer));}
async function robotSay(peer,text){try{await client.sendText(peer,text);}catch{}}
async function robotDelete(peer,messageId){
  try{await client.deleteMessage(peer,messageId);return true;}catch{}
  try{return await client.page.evaluate(async(chatId,msgId)=>{try{await window.WPP.chat.deleteMessage(chatId,msgId,true);return true;}catch{return false;}},peer,messageId);}catch{return false;}
}
async function robotAdmins(peer){
  try{const members=await client.getGroupMembers(peer);return (members||[]).filter(m=>m.isAdmin||m.isSuperAdmin).map(m=>typeof m.id==='string'?m.id:m.id?._serialized||'').filter(Boolean);}catch{return [];}
}
async function robotSave(patch){
  try{const r=await backend('/internal/accounts/'+CONNECTION_ID+'/robot-config',patch);if(r.config)robot={...robot,...r.config};}catch{}
}
function robotPrefix(){return (robot&&robot.prefix)||'!';}
function robotMenu(){const x=robotPrefix();return '🤖 *Robô de grupos Shelby*\n\n'+x+'menu — este menu\n'+x+'regras — regras do grupo\n'+x+'ping — testar o robô\n\n*Só admin ou dono:*\n'+x+'antilink on/off — bloquear links\n'+x+'boasvindas on/off — boas-vindas\n'+x+'abrir — liberar mensagens\n'+x+'fechar — só admin fala\n'+x+'ban — remover (responda a mensagem da pessoa)\n'+x+'marcar — marcar todos';}
const ROBOT_MENU='🤖 *Robô de grupos Shelby*\n\n!menu — este menu\n!regras — regras do grupo\n!ping — testar o robô\n\n*Só admin:*\n!antilink on/off — bloquear links\n!boasvindas on/off — boas-vindas\n!abrir — liberar mensagens\n!fechar — só admin fala\n!ban — remover (responda a mensagem da pessoa)\n!marcar — marcar todos';
async function robotCommand(message,peer,sender,text){
  const parts=text.trim().split(/\s+/),raw=(parts[0]||'').toLowerCase(),arg=(parts[1]||'').toLowerCase();
  const cmd='!'+raw.slice(robotPrefix().length);
  if(cmd==='!ping'){await robotSay(peer,'🏓 Pong! Robô online e protegendo este grupo.');return true;}
  if(cmd==='!menu'){await robotSay(peer,robotMenu());return true;}
  if(cmd==='!regras'){await robotSay(peer,'📜 *Regras do grupo*\n\n1. Sem links de divulgação\n2. Sem spam ou flood\n3. Respeito com todos\n\nQuem descumprir pode ser removido.');return true;}
  if(!['!antilink','!boasvindas','!abrir','!fechar','!ban','!marcar'].includes(cmd))return false;
  const admins=await robotAdmins(peer);
  const isOwner=Boolean(robot.owner_number)&&String(sender).replace(/\D/g,'')===String(robot.owner_number).replace(/\D/g,'');
  if(!isOwner&&admins.length&&!admins.includes(sender)){await robotSay(peer,'⛔ Esse comando é só para administradores do grupo.');return true;}
  if(cmd==='!antilink'||cmd==='!boasvindas'){
    const key=cmd==='!antilink'?'antilink':'welcome';
    if(!['on','off'].includes(arg)){await robotSay(peer,'Use '+cmd+' on ou '+cmd+' off');return true;}
    await robotSave({[key]:arg==='on'});
    await robotSay(peer,(cmd==='!antilink'?'🛡️ Anti-link ':'👋 Boas-vindas ')+(arg==='on'?'ligado ✅':'desligado'));
    return true;
  }
  if(cmd==='!abrir'||cmd==='!fechar'){
    const close=cmd==='!fechar';let done=false;
    try{await client.setGroupProperty(peer,'announcement',close);done=true;}catch{}
    if(!done){try{done=await client.page.evaluate(async(chatId,value)=>{try{await window.WPP.group.setGroupProperty(chatId,'announcement',value);return true;}catch{return false;}},peer,close);}catch{}}
    await robotSay(peer,done?(close?'🔒 Grupo fechado. Só administradores falam.':'🔓 Grupo aberto para todos.'):'Não consegui mudar agora. Confira se o robô é administrador do grupo.');
    return true;
  }
  if(cmd==='!ban'){
    const quoted=message.quotedMsgObj||message.quotedMsg||{};
    const target=quoted.author||quoted.sender?.id?._serialized||message.mentionedJidList?.[0]||'';
    if(!target){await robotSay(peer,'Responda a mensagem da pessoa com '+robotPrefix()+'ban para remover.');return true;}
    try{await client.removeParticipant(peer,target);await robotSay(peer,'🚫 Participante removido do grupo.');}
    catch{await robotSay(peer,'Não consegui remover. Confira se o robô é administrador.');}
    return true;
  }
  if(cmd==='!marcar'){
    try{const members=await client.getGroupMembers(peer);const ids=(members||[]).map(m=>typeof m.id==='string'?m.id:m.id?._serialized||'').filter(Boolean);
      await client.sendText(peer,'📣 Atenção, pessoal! '+ids.map(id=>'@'+id.split('@')[0]).join(' '),{mentionedList:ids});}
    catch{await robotSay(peer,'📣 Atenção, pessoal!');}
    return true;
  }
  return true;
}
async function robotReceived(message){
  const peer=message.from;
  if(!robotGroup(peer)||message.fromMe)return;
  if(robot.state&&robot.state!=='running')return; // pausado/parado pelo dono
  const sender=message.author||message.sender?.id?._serialized||'';
  const {text}=messageText(message);
  const clean=(text||'').trim();
  // Anti-spam: flood do mesmo participante em poucos segundos.
  if(robot.antispam&&sender){
    const now=Date.now(),key=peer+':'+sender;
    const hits=(robotFlood.get(key)||[]).filter(t=>now-t<10000);hits.push(now);robotFlood.set(key,hits);
    if(hits.length>6){
      const id=typeof message.id==='string'?message.id:message.id?._serialized;
      if(id)await robotDelete(peer,id);
      if(now-(robotWarned.get(key)||0)>60000){robotWarned.set(key,now);await robotSay(peer,'⚠️ Segura o flood aí. Mensagens repetidas em sequência são apagadas.');}
      return;
    }
  }
  if(clean.startsWith(robotPrefix())){
    if(await robotCommand(message,peer,sender,clean))return;
  }
  if(robot.antilink&&LINK_RE.test(clean)){
    const admins=await robotAdmins(peer);
    if(admins.includes(sender))return;
    if(robot.owner_number&&String(sender).replace(/\D/g,'')===String(robot.owner_number).replace(/\D/g,''))return;
    const id=typeof message.id==='string'?message.id:message.id?._serialized;
    const deleted=id?await robotDelete(peer,id):false;
    await robotSay(peer,deleted?'🛡️ Link removido. Neste grupo, links só de administradores.':'🛡️ Links não são permitidos neste grupo. Para apagar, o robô precisa ser administrador.');
  }
}
async function robotParticipants(event){
  try{
    if(!robot||!robot.welcome||(robot.state&&robot.state!=='running'))return;
    const peer=event?.groupId||event?.chatId||event?.id||'';
    if(!robotGroup(peer))return;
    const action=event?.action||event?.type||'';
    if(action&&!/add|join|invite/i.test(action))return;
    const who=event?.who||event?.participants||[];
    const names=(Array.isArray(who)?who:[who]).map(x=>typeof x==='string'?x:x?._serialized||x?.id?._serialized||'').filter(Boolean);
    if(!names.length)return;
    await robotSay(peer,'👋 Seja bem-vindo(a) ao grupo, '+names.map(id=>'@'+id.split('@')[0]).join(', ')+'!\nLeia as regras com '+robotPrefix()+'regras e aproveite. 🤖');
  }catch{}
}

async function received(message){if(!enabled||message.fromMe)return;if(robot){if(message.isGroupMsg||String(message.from||'').endsWith('@g.us'))await robotReceived(message);return;}if(message.isGroupMsg||ignoredChat(message.from))return;try{let phone=null;try{phone=await phoneOf(message.from);}catch{console.warn('Telefone indisponível; mantendo identificação pelo ID do WhatsApp.');}const list=message.listResponse;let action=message.selectedRowId||list?.singleSelectReply?.selectedRowId||list?.single_select_reply?.selected_row_id||'';if(!action&&message.type==='list_response'){try{action=await client.page.evaluate(async id=>{const m=await window.WPP.chat.getMessageById(id);return m?.listResponse?.singleSelectReply?.selectedRowId||m?.listResponse?.single_select_reply?.selected_row_id||m?.selectedRowId||'';},message.id);}catch{console.warn('Não foi possível interpretar resposta de lista.');}}let attachment='';if(message.isMedia&&['image','document'].includes(message.type)&&(await backend('/internal/media-allowed/whatsapp?peer='+encodeURIComponent(message.from))).allowed){try{if((message.size||0)>5*1024*1024)throw Error('Grande');const bytes=await client.decryptFile(message);if(!bytes||bytes.length>5*1024*1024)throw Error('Grande');const form=new FormData();form.append('file',new Blob([bytes]),'proof');const r=await fetch(BASE+'/internal/proof',{method:'POST',headers:auth,body:form,signal:AbortSignal.timeout(20000)});if(!r.ok)throw Error('Upload');attachment=(await r.json()).filename;}catch{await client.sendText(message.from,'Envie o comprovante como imagem ou PDF de até 5 MB.');}}
const event={channel:'whatsapp',peer:message.from,event_id:typeof message.id==='string'?message.id:message.id?._serialized,name:message.sender?.pushname||message.notifyName||'Cliente',...messageText(message),action,verified_phone:phone,attachment};if(!event.event_id)return;const name=require('node:crypto').createHash('sha256').update(event.event_id).digest('hex')+'.json';fs.writeFileSync(path.join(pendingDir,name),JSON.stringify(event),{mode:0o600});await drainEvents();}catch{console.warn('Falha ao receber mensagem; consulte o estado do worker.');}}

async function send(row){const p={...row.payload};if(p.media==='welcome')return false;const links=(p.options||[]).filter(([a])=>a.startsWith('https://'));p.options=(p.options||[]).filter(([a])=>!a.startsWith('https://'));if(links.length)p.text+='\n\n'+links.map(([url,label])=>label+': '+url).join('\n');if(p.options?.length){try{await client.sendListMessage(row.peer,{buttonText:'Ver opções',description:p.text,footer:'Atendimento e vendas',sections:[{title:'Escolha uma opção',rows:p.options.map(([action,label])=>({rowId:action,title:label.slice(0,24),description:label.length>24?label:''}))}]});return;}catch{console.warn('ListMenu indisponível; usando menu numerado.');}await client.sendText(row.peer,p.text+'\n\n'+p.options.map(([,label],i)=>`${i+1}. ${label}`).join('\n')+'\n\nResponda com o número da opção.');}else await client.sendText(row.peer,p.text);}
async function poll(){if(polling||!client||status!=='connected')return;polling=true;try{await drainEvents();const rows=await backend('/internal/outbox/whatsapp');for(const row of rows){let success=false;try{success=(await send(row))!==false;}catch{console.warn('Falha de entrega WhatsApp; mensagem '+row.id);}await backend(`/internal/outbox/${row.id}/ack`,{success,skipped:row.payload.media==='welcome'&&!success});}if(CONNECTION_ID&&marketing){for(const row of await backend('/internal/accounts/'+CONNECTION_ID+'/marketing/next')){let success=false;try{success=(await send(row))!==false;}catch{console.warn('Campanha: falha de envio; pausando.');}await backend('/internal/accounts/'+CONNECTION_ID+'/marketing/'+row.id+'/ack',{success,error:success?'':'WhatsApp recusou o envio ou a conexão foi interrompida. Confira o destino.'});}}}catch{console.warn('Backend indisponível. Mensagens permanecem na fila.');}finally{polling=false;}}
async function syncGroups(){
 if(!CONNECTION_ID||!client||status!=='connected')throw Error('Conecte a conta antes de sincronizar grupos');
 const groups=await client.getAllGroups();
 const items=groups.map(g=>({peer:typeof g.id==='string'?g.id:g.id?._serialized||'',name:g.name||g.formattedTitle||g.contact?.name||'Grupo',available:!g.isReadOnly}));
 await backend('/internal/accounts/'+CONNECTION_ID+'/groups',{full:true,items});lastGroupSync=Date.now();
}
function accountNumber(wid){
  const value=typeof wid==='string'?wid:wid?._serialized||wid?.id?._serialized||wid?.user||wid?.id?.user||'';
  const phone=String(value).split('@')[0].split(':')[0];
  return /^\d{10,15}$/.test(phone)?phone:'';
}
async function authenticatedAccount(){
  if(!client||!enabled)return '';
  try{
    const state=client.page?await client.page.evaluate(()=>{const c=window.WPP?.conn;if(!c)return null;const wid=c.getMyUserWid?.()||c.getMyUserId?.();return {authenticated:c.isAuthenticated(),ready:c.isMainReady(),wid:wid?.toString()||''};}):null;
    if(state?.authenticated&&state.ready&&state.wid)return accountNumber(state.wid)||'Conta vinculada';
    if(!await client.isAuthenticated()||!await client.isMainReady())return '';
    const wid=await client.getWid();
    return accountNumber(wid)||(wid?'Conta vinculada':'');
  }catch{return '';}
}
function formatPairCode(code){
  const clean=String(code||'').toUpperCase().replace(/[^A-Z0-9]/g,'');
  if(!/^[A-Z0-9]{8}$/.test(clean))return '';
  return clean.slice(0,4)+'-'+clean.slice(4);
}
function clearPair(){pair_code='';pair_created=0;}
async function requestPairCode(phone){
  const digits=String(phone||'').replace(/\D/g,'');
  if(!/^[1-9]\d{9,14}$/.test(digits))throw Error('Número inválido');
  mode='code';pair_phone=digits;qr='';qr_created=0;lastCode='';clearPair();
  status='starting';detail='Gerando código de pareamento…';await heartbeat();
  // WhatsApp Web pode ainda estar carregando: espera a função existir.
  let ready=false;
  for(let i=0;i<20&&!ready;i++){try{ready=await client.page.evaluate(()=>Boolean(window.WPP?.conn&&(window.WPP.conn.startLinkDeviceCodeForPhoneNumber||window.WPP.conn.genLinkDeviceCodeForPhoneNumber)));}catch{}if(!ready)await new Promise(r=>setTimeout(r,1000));}
  if(!ready)throw Error('WhatsApp ainda carregando');
  const raw=await client.page.evaluate(async p=>{
    window.__shelbyPairCode='';
    if(!window.__shelbyPairHooked){window.__shelbyPairHooked=true;window.WPP.on('conn.link_code_change',c=>{window.__shelbyPairCode=String(c||'');});}
    try{window.WPP.conn.cancelLinkDeviceCode?.();}catch{}
    const fn=window.WPP.conn.startLinkDeviceCodeForPhoneNumber||window.WPP.conn.genLinkDeviceCodeForPhoneNumber;
    const c=await fn(p,true);window.__shelbyPairCode=String(c||'');return window.__shelbyPairCode;
  },digits);
  let code=formatPairCode(raw);
  for(let i=0;i<10&&!code;i++){await new Promise(r=>setTimeout(r,1000));await readPairCode();code=pair_code;}
  if(!code)throw Error('Código indisponível');
  pair_code=code;pair_created=Date.now()/1000;status='code_required';
  detail='Digite o código no WhatsApp do número final '+digits.slice(-4)+'.';
  await heartbeat();
}
async function readPairCode(){
  if(!client?.page)return;
  try{const raw=await client.page.evaluate(()=>window.__shelbyPairCode||'');const code=formatPairCode(raw);if(code&&code!==pair_code){pair_code=code;pair_created=Date.now()/1000;}}catch{}
}
async function captureQR(base64,ascii,attempt,urlCode){
  if(!enabled)return;
  const source=typeof urlCode==='string'&&urlCode?urlCode:'';
  const image=typeof base64==='string'&&/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(base64)?base64:'';
  const key=source||image;
  if(!key||key===lastCode)return;
  const generation=epoch;
  const png=source?await QRCode.toDataURL(source,{scale:8,margin:4,errorCorrectionLevel:'M',color:{dark:'#000000ff',light:'#ffffffff'}}):image;
  if(!enabled||generation!==epoch)return;
  lastCode=key;pendingQr={png,created:Date.now()/1000};
  if(mode!=='qr')return; // guardado: aparece assim que clicar em QR Code
  qr=png;qr_created=pendingQr.created;identity='';status='qr_required';detail='Escaneie o código com o celular.';await heartbeat();
}
async function readQR(){
  let code;try{code=await client.getQrCode();}catch{return;}
  if(typeof code==='string')await captureQR(code,'',0,'');
  else if(code)await captureQR(code.base64Image||code.base64||code.qrcode,'',0,code.urlCode);
}
function cleanStaleLock(){
 const folder=path.join(data,'browser'),lock=path.join(folder,'SingletonLock');
 try{const target=fs.readlinkSync(lock),match=target.match(/^(.*)-(\d+)$/);if(!match)throw Error('Trava de perfil desconhecida');
 if(match[1]===require('node:os').hostname()){try{process.kill(Number(match[2]),0);throw Error('Perfil em uso por processo ativo');}catch(e){if(e.code!=='ESRCH')throw e;}}
 for(const name of ['SingletonLock','SingletonCookie','SingletonSocket'])fs.rmSync(path.join(folder,name),{force:true});
 }catch(e){if(e.code!=='ENOENT')throw e;}
}
async function start(){
  if(client)return;
  status='starting';detail='Preparando conexão segura…';await heartbeat();
  cleanStaleLock();
  const generation=++epoch;
  client=await wpp.create({session:process.env.WA_SESSION||'shelby-play',waitForLogin:false,headless:process.env.WA_HEADLESS!=='false',folderNameToken:data,logQR:false,disableWelcome:true,autoClose:0,whatsappVersion:'',
    catchQR:(...args)=>{captureQR(...args).catch(()=>{detail='Não foi possível preparar o QR Code.';});},
    statusFind:s=>{if(generation!==epoch||!enabled)return;if(['isLogged','inChat'].includes(s)){if(!qr)status='starting';detail='Verificando a conta vinculada…';}else if(['notLogged','qrReadFail'].includes(s)){identity='';if(mode==='qr'){status='qr_required';detail='Aguardando leitura do QR Code.';}else if(mode==='idle'){status='unpaired';detail=IDLE_DETAIL;}}else if(['browserClose','disconnectedMobile','desconnectedMobile','serverClose'].includes(s)){status='offline';qr='';identity='';detail='Conexão interrompida. Clique em gerar QR Code para reconectar.';}heartbeat();},
    puppeteerOptions:{userDataDir:path.join(data,'browser'),executablePath:process.env.CHROME_BIN||undefined,args:process.env.WA_DOCKER==='true'?['--no-sandbox','--disable-setuid-sandbox']:[]}});
  client.onMessage(received);
  try{client.onParticipantsChanged(robotParticipants);}catch{}
  client.onStateChange(s=>{if(generation!==epoch||!enabled)return;if(['UNPAIRED','UNPAIRED_IDLE'].includes(s)){identity='';if(mode==='qr')status='qr_required';else if(mode==='idle'){status='unpaired';detail=IDLE_DETAIL;}}else if(s==='CONNECTED'&&!qr){status='starting';detail='Verificando autenticação da conta…';}else if(!qr){status='starting';}heartbeat();});
  await inspect();
}
async function inspect(){
  if(!client||!enabled)return;
  const phone=await authenticatedAccount();
  if(phone){
    status='connected';qr='';qr_created=0;identity=phone;detail='Conta autenticada e disponível: '+phone;mode='idle';clearPair();
  }else if(mode==='code'){
    identity='';qr='';qr_created=0;
    await readPairCode();
    if(!pair_code){status='starting';detail='Gerando código de pareamento…';}
    else if(Date.now()/1000-pair_created>PAIR_TTL){clearPair();status='code_expired';detail='O código expirou. Gere um novo código.';}
    else{status='code_required';detail='Digite o código no WhatsApp do número final '+pair_phone.slice(-4)+'.';}
  }else if(mode==='idle'||(mode==='qr'&&Date.now()-qrStarted>QR_WINDOW)){
    if(mode==='qr'){mode='idle';lastCode='';}
    identity='';qr='';qr_created=0;status='unpaired';detail=IDLE_DETAIL;
  }else{
    identity='';
    if(status==='connected')status='starting';
    await readQR();
    if(qr_created&&Date.now()/1000-qr_created>45){qr='';status='qr_expired';detail='O código expirou. Clique em atualizar.';}
    else if(qr){status='qr_required';detail='Aguardando leitura do QR Code.';}
    else{status='qr_required';detail='Aguardando o WhatsApp disponibilizar o QR Code. Clique em atualizar se necessário.';}
  }
  await heartbeat();
}
async function control(){
  if(busy)return;busy=true;
  try{
    const config=await backend('/internal/channels/whatsapp');enabled=config.enabled;attendance=config.attendance!==false;marketing=Boolean(config.marketing);robot=config.purpose==='robots'?(config.robot||{groups:[]}):null;
    const commands=await backend('/internal/commands/whatsapp');
    for(const cmd of commands){
      let success=true,message='';
      try{
        if(cmd.action==='groups'){await syncGroups();message='Grupos sincronizados.';}else if(robot&&['pause','resume'].includes(cmd.action)){message=cmd.action==='resume'?'Robô retomado. Ele já volta a proteger os grupos.':'Robô pausado. Continua conectado, mas não age nos grupos.';}else if(robot&&cmd.action==='stop'){enabled=false;++epoch;qr='';qr_created=0;lastCode='';identity='';mode='idle';clearPair();status='stopped';detail='Robô parado pelo dono. Sessão preservada: é só ligar de novo.';if(client){const old=client;client=null;try{await old.close();}catch{}}message='Robô parado. Sessão preservada.';}else if(robot&&cmd.action==='restart'){enabled=true;++epoch;qr='';qr_created=0;lastCode='';mode='idle';clearPair();status='starting';detail='Reiniciando o robô…';if(client){const old=client;client=null;try{await old.close();}catch{}}await start();await inspect();message='Robô reiniciado.';}else if(['pause','resume'].includes(cmd.action)){attendance=cmd.action==='resume';message=attendance?'Atendimento ativado.':'Atendimento pausado. Conta preservada.';}else if(['disconnect','reset'].includes(cmd.action)){
          enabled=false;++epoch;qr='';qr_created=0;lastCode='';identity='';mode='idle';clearPair();status='disconnecting';await heartbeat();
          if(client){const old=client;client=null;try{if(await old.isAuthenticated())await old.logout();}finally{await old.close();}}
          if(cmd.action==='reset'){for(const name of ['browser',process.env.WA_SESSION||'shelby-play',(process.env.WA_SESSION||'shelby-play')+'.data.json'])fs.rmSync(path.join(data,name),{recursive:true,force:true});}
          status='stopped';detail='Conta desconectada pelo administrador.';message='WhatsApp desconectado.';
        }else if(cmd.action==='pair'){
          enabled=true;
          if(client?.page?.isClosed?.()){client=null;}
          if(!client)await start();
          if(await authenticatedAccount()){await inspect();message='Conta já conectada.';}
          else{await requestPairCode(cmd.phone);message='Código gerado. Digite no WhatsApp em Aparelhos conectados.';}
        }else if(cmd.action==='refresh'&&mode==='code'&&pair_phone){
          enabled=true;
          if(client?.page?.isClosed?.()){client=null;}
          if(!client)await start();
          if(await authenticatedAccount()){await inspect();message='Conta já conectada.';}
          else{await requestPairCode(pair_phone);message='Novo código de pareamento gerado.';}
        }else{
          enabled=true;
          if(client?.page?.isClosed?.()){client=null;}
          if(!client)await start();
          if(mode==='code'){clearPair();try{await client.page.evaluate(()=>{try{window.WPP.conn.cancelLinkDeviceCode?.();}catch{}});}catch{}}
          const wantsQR=cmd.action==='connect'||mode!=='idle';
          if(wantsQR){mode='qr';qrStarted=Date.now();}
          if(wantsQR&&!await authenticatedAccount()){
            if(pendingQr&&Date.now()/1000-pendingQr.created<40){qr=pendingQr.png;qr_created=pendingQr.created;}
            else{qr='';qr_created=0;lastCode='';
              try{await client.page.evaluate(async()=>{await window.WPP?.conn?.refreshQR?.();});}catch{}
              for(let i=0;i<8&&!qr;i++){await readQR();if(!qr)await new Promise(r=>setTimeout(r,1000));}
            }
          }
          await inspect();message=status==='connected'?'Conta já conectada.':mode==='idle'?'Status atualizado.':'Novo QR Code solicitado. Aguarde a atualização.';
        }
      }catch{success=false;status='error';qr='';clearPair();detail=cmd.action==='pair'?'Não foi possível gerar o código. Confira o número (DDI+DDD) e tente de novo, ou use o QR Code.':'Não foi possível concluir a ação. Atualize a conexão e confira o serviço.';message=detail;if(cmd.action==='pair')mode='idle';}
      await heartbeat();await backend(`/internal/commands/whatsapp/${cmd.id}/ack`,{success,message});
    }
    if(enabled&&!client&&status==='starting'&&Date.now()-lastStartTry>15000){lastStartTry=Date.now();try{await start();}catch{status='error';detail='Não foi possível abrir o WhatsApp do robô. Toca em QR Code de novo em alguns segundos.';await heartbeat();}}
    if(!enabled){qr='';status=status==='error'?'error':'stopped';await heartbeat();}
    else{await inspect();if(CONNECTION_ID&&status==='connected'&&Date.now()-lastGroupSync>300000){try{await syncGroups();}catch{console.warn('Grupos não atualizados; use Sincronizar grupos.');}}}
  }catch(e){console.warn('Controle WhatsApp: '+e.message);}
  finally{busy=false;}
}
setInterval(control,3000);setInterval(poll,2000);control();

for(const signal of ['SIGTERM','SIGINT'])process.on(signal,async()=>{enabled=false;++epoch;try{if(client)await client.close();}finally{process.exit(0);}});
