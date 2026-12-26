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
let robot=null,lastRobotConfigAt=0;const robotFlood=new Map(),robotWarned=new Map();
let client,status='starting',qr='',polling=false,qr_created=0,identity='',detail='',enabled=true,busy=false,lastCode='',epoch=0;
// Navegação limpa: guarda somente a última tela interativa por conversa.
// Mensagens importantes não entram neste mapa e nunca são apagadas.
const navigationMessages=new Map();
// v2.5.6: modo de vínculo — 'idle' (nada exibido até o admin escolher), 'qr' ou 'code' (pareamento pelo número).
let mode='idle',qrStarted=0,pair_code='',pair_created=0,pair_phone='';
let pendingQr=null,lastStartTry=0; // QR emitido antes do clique fica guardado, não descartado
const PAIR_TTL=160,QR_WINDOW=180000;
const IDLE_DETAIL='Escolha como conectar: Gerar QR Code ou Conectar com código.';
const data=process.env.WORKER_DATA||path.resolve(__dirname,'../../data/whatsapp');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
// Nenhuma chamada ao WhatsApp Web pode pendurar o robô para sempre.
function withTimeout(promise,ms,label){let timer;return Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(label||'Tempo esgotado')),ms);})]).finally(()=>clearTimeout(timer));}
fs.mkdirSync(data,{recursive:true});
// ===== Sessão salva no volume (sobrevive a deploy) =====
// Perfil do Chromium (data/browser) + arquivo de token do WPPConnect
// (data/<sessão>.data.json), os dois dentro do WORKER_DATA, que em
// produção é /app/data/accounts/<id> no volume shelby_data. O token é
// regravado enquanto conectado e antes de fechar: token velho injetado
// na volta do deploy derrubava a sessão e pedia QR de novo.
const SESSION_NAME=process.env.WA_SESSION||'shelby-play';
const tokenPath=path.join(data,SESSION_NAME+'.data.json');
const RESTORE_DETAIL='Reconectando a sessão salva… aguarde, não precisa conectar de novo.';
let restoreUntil=0,lastTokenSave=0,wasConnected=false,shuttingDown=false;
function hasSavedSession(){
  try{return fs.existsSync(tokenPath)||fs.existsSync(path.join(data,'browser','Local State'));}
  catch{return false;}
}
function restoring(){return Date.now()<restoreUntil;}
async function saveSessionToken(){
  if(!client||typeof client.getSessionTokenBrowser!=='function')return false;
  try{
    const token=await withTimeout(client.getSessionTokenBrowser(),2500,'token');
    if(!token||typeof token!=='object'||!Object.keys(token).length)return false;
    const tmp=tokenPath+'.tmp-'+process.pid;
    fs.writeFileSync(tmp,JSON.stringify(token),{mode:0o600});
    fs.renameSync(tmp,tokenPath);
    lastTokenSave=Date.now();
    return true;
  }catch{return false;}
}
// Um Chromium por perfil: se o deploy sobrepor containers, o novo espera
// o anterior fechar em vez de abrir o mesmo perfil e corromper a sessão.
const profileLockDir=path.join(data,'.browser-lock');
let profileLockTimer=null,profileLockHeld=false;
async function acquireProfileLock(){
  if(profileLockHeld)return;
  const deadline=Date.now()+75000;
  while(true){
    try{fs.mkdirSync(profileLockDir);break;}
    catch(e){
      if(e.code!=='EEXIST')throw e;
      let mtime=0;
      try{mtime=fs.statSync(path.join(profileLockDir,'heartbeat')).mtimeMs;}
      catch{try{mtime=fs.statSync(profileLockDir).mtimeMs;}catch{}}
      if(Date.now()-mtime>12000||Date.now()>deadline){
        fs.rmSync(profileLockDir,{recursive:true,force:true});continue;
      }
      status='starting';detail='Aguardando a sessão anterior fechar com segurança…';
      await heartbeat();await sleep(2000);
    }
  }
  profileLockHeld=true;
  const beat=()=>{try{fs.writeFileSync(path.join(profileLockDir,'heartbeat'),String(Date.now()));}catch{}};
  beat();profileLockTimer=setInterval(beat,4000);
  if(profileLockTimer&&profileLockTimer.unref)profileLockTimer.unref();
}
function releaseProfileLock(){
  if(profileLockTimer)clearInterval(profileLockTimer);
  profileLockTimer=null;profileLockHeld=false;
  try{fs.rmSync(profileLockDir,{recursive:true,force:true});}catch{}
}
// Fechar sempre igual: salva o token fresco, fecha o navegador com prazo
// (deploy tem ~10s antes do SIGKILL; matar no meio corrompe o perfil).
async function closeClient(saveToken=true){
  const old=client;client=null;wasConnected=false;
  if(old){
    if(saveToken){client=old;await saveSessionToken();client=null;}
    try{await withTimeout(old.close(),3500,'fechar');}catch{}
  }
  releaseProfileLock();
}

async function backend(route,body){if(CONNECTION_ID){const base='/internal/accounts/'+CONNECTION_ID;if(route==='/internal/connection')route=base+'/heartbeat';else if(route==='/internal/channels/whatsapp')route=base+'/config';else if(route.startsWith('/internal/commands/whatsapp'))route=route.replace('/internal/commands/whatsapp',base+'/commands');else if(route==='/internal/outbox/whatsapp')route=base+'/outbox';else if(route==='/internal/events')route=base+'/events';else if(route.startsWith('/internal/media-allowed/whatsapp?peer=')){const peer=decodeURIComponent(route.split('peer=')[1]);route='/internal/media-allowed/whatsapp?peer='+encodeURIComponent('conn:'+CONNECTION_ID+':'+peer);}}const r=await fetch(BASE+route,{method:body===undefined?'GET':'POST',headers:{...auth,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(45000)});if(!r.ok)throw Error('Backend indisponível');return r.json();}
// Terminal do robô (área master): linhas curtas, sem segredo/código/telefone.
// O backend também sanitiza; aqui já não mandamos grupo, número nem conteúdo.
const robotLogQueue=[];let robotLogBusy=false;
function robotLog(level,message){
  if(!CONNECTION_ID)return;
  robotLogQueue.push({level,message:String(message||'').slice(0,300)});
  if(robotLogQueue.length>40)robotLogQueue.splice(0,robotLogQueue.length-40);
  if(robotLogBusy)return;robotLogBusy=true;
  (async()=>{while(robotLogQueue.length){const logs=robotLogQueue.splice(0,20);
    try{await backend('/internal/accounts/'+CONNECTION_ID+'/robot-log',{logs});}
    catch{await sleep(3000);try{await backend('/internal/accounts/'+CONNECTION_ID+'/robot-log',{logs});}catch{}}
  }robotLogBusy=false;})();
}
let lastHeartbeat=0;
async function heartbeat(){lastHeartbeat=Date.now();try{const r=await backend('/internal/connection',{channel:'whatsapp',status,qr,qr_created,identity,detail,pair_code,pair_created});
  if(r&&r.ok===false&&status==='connected'){status='error';detail='Este número já está conectado em outro serviço (atendimento/marketing). Use um número exclusivo para o robô.';console.warn('Robô: número duplicado em outro serviço; conta desativada pelo backend.');}
}catch{console.warn('Não foi possível atualizar o estado de conexão.');}}
// Sinal de vida independente do controle: mesmo gerando QR/código (ou com o
// WhatsApp Web lento), o painel sabe que o robô está vivo e em que passo está.
// Esperando QR/código ser aceito, avisa o painel a cada 2s; conectado, 5s.
setInterval(()=>{if(Date.now()-lastHeartbeat>=(status==='connected'?5000:2000))heartbeat();},1000);
async function phoneOf(peer){if(/^\d{10,15}@c\.us$/.test(peer))return peer.split('@')[0];if(peer.endsWith('@lid')){const entry=await client.getPnLidEntry(peer);const p=typeof entry.phoneNumber==='string'?entry.phoneNumber:entry.phoneNumber?._serialized;const digits=String(p||'').split('@')[0].replace(/\D/g,'');return /^\d{10,15}$/.test(digits)?digits:null;}return null;}
const pendingDir=path.join(data,'pending-events');fs.mkdirSync(pendingDir,{recursive:true});
async function drainEvents(){for(const name of fs.readdirSync(pendingDir).filter(n=>n.endsWith('.json'))){const file=path.join(pendingDir,name);try{const event=JSON.parse(fs.readFileSync(file,'utf8'));await backend('/internal/events',event);fs.unlinkSync(file);}catch{break;}}}
// v2.5.4: canais (newsletter), listas de transmissão, status e grupos nunca viram atendimento.
const IGNORED_CHAT=/(@newsletter|@broadcast|@g\.us)$/i;
function ignoredChat(id){return !id||typeof id!=='string'||IGNORED_CHAT.test(id)||id==='status@broadcast';}
const MEDIA_TYPES={image:'image',sticker:'sticker',audio:'audio',ptt:'audio',video:'video',document:'document'};
// Nunca enviar o corpo base64 da mídia como texto: só a legenda (se houver) e o tipo.
function messageText(message){const media=MEDIA_TYPES[message.type]||(message.isMedia?'document':'');if(media){const caption=typeof message.caption==='string'?message.caption:'';return {text:caption.slice(0,4000),media};}const raw=[message.body,message.content,message.text].find(v=>typeof v==='string'&&v.trim());return {text:(raw||'').slice(0,4000),media:''};}

// ===== Robôs de grupos: menus e comandos ORIGINAIS de cada base =====
// Akame Bot V10 (prefixo "."), Venom Base V4 ("!", "#") e Lady V2 (prefixo original "#").
// O código das bases não é executado; os comandos legítimos foram portados
// para o worker. Sem travas/exploits, sem menu +18, sem consultas pessoais.
const {AKAME_MENUS,VENOM_MENU,LADY_MENUS,UZUMAKI_MENUS,SAKURA_MENUS,SAKURA_V6_MENUS,ALEATORY_MENUS,TAKESHI_MENUS}=require('./robot-originals');
const {DOWNLOAD_CMDS,planDownload,downloadMedia,convertToMp3,synthesizeSpeech,IMAGE_EFFECTS,AUDIO_EFFECTS,transformImage,transformAudio,transformVideo,generateTextArt,searchYoutube}=require('./downloads');
const LINK_RE=/(https?:\/\/|www\.|chat\.whatsapp\.com\/|wa\.me\/|t\.me\/|bit\.ly\/|tinyurl\.com\/)/i;
function normalizeGroupPeer(peer){
  const value=String(peer||'').trim();
  if(value.endsWith('@g.us')){const core=value.slice(0,-5).split(':')[0];return /^\d{5,30}(-\d+)?$/.test(core)?core+'@g.us':value;}
  return /^\d{5,30}(-\d+)?$/.test(value)?value+'@g.us':value;
}
function robotGroup(peer){
  if(!robot||!Array.isArray(robot.groups))return false;
  const wanted=normalizeGroupPeer(peer);
  return robot.groups.some(group=>normalizeGroupPeer(group)===wanted);
}
async function refreshRobotConfig(force=false){
  if(!CONNECTION_ID||(!force&&Date.now()-lastRobotConfigAt<3000))return robot;
  lastRobotConfigAt=Date.now();
  try{
    const config=await backend('/internal/channels/whatsapp');
    if(config&&'enabled' in config)enabled=config.enabled;
    if(config&&'attendance' in config)attendance=config.attendance!==false;
    if(config&&'marketing' in config)marketing=Boolean(config.marketing);
    if(config&&'purpose' in config)robot=config.purpose==='robots'?(config.robot||{groups:[],state:'running'}):null;
  }catch(e){console.warn('Robô: falha ao recarregar configuração ('+(e&&e.message||e)+'); mantendo a última conhecida.');}
  return robot;
}
// Menu original vai em UM balão só, como na base original (Baileys):
// o maior menu (Akame .menu) tem ~7,7 mil caracteres / ~13,8 KB, bem
// abaixo do limite seguro abaixo. O fatiamento em partes pequenas fica
// só como reserva, se o WhatsApp recusar o envio inteiro.
let robotLastSendOk=true;
function robotChunkCut(rest,limit,byteLimit){
  let cut=Math.min(limit,rest.length);
  while(cut>0&&Buffer.byteLength(rest.slice(0,cut),'utf8')>byteLimit)cut=Math.floor(cut*0.85);
  const nl=rest.lastIndexOf('\n',cut);
  if(nl>cut*0.45)cut=nl;
  // Nunca partir um par substituto (emoji/símbolo) no meio.
  if(cut>0&&cut<rest.length){const c=rest.charCodeAt(cut-1);if(c>=0xD800&&c<=0xDBFF)cut--;}
  return Math.max(cut,1);
}
function robotChunks(text){
  const limit=1100,byteLimit=2400,chunks=[];let rest=String(text||'');
  while(rest.length>limit||Buffer.byteLength(rest,'utf8')>byteLimit){
    const cut=robotChunkCut(rest,limit,byteLimit);
    chunks.push(rest.slice(0,cut));rest=rest.slice(cut).replace(/^\n+/,'');
  }
  if(rest)chunks.push(rest);
  return chunks.length?chunks:[''];
}
function robotSendError(e){
  // Motivo real no terminal, sem conteúdo, telefone ou ID de grupo.
  return String((e&&e.message)||e||'erro desconhecido')
    .replace(/[\w.+-]+@[\w.-]+/g,'[id]').replace(/\d{7,}/g,'[número]')
    .replace(/\s+/g,' ').slice(0,140);
}
// Compatibilidade WhatsApp Web x WA-JS: versões antigas chamavam
// UserPrefs.getMeLidUserOrThrow(), removido do WhatsApp Web atual; o envio
// em grupo morria com "getMeLidUserOrThrow is not a function". A dependência
// foi atualizada (WA-JS >= 4.8.2 usa o getter nullable), e este shim é a
// defesa em profundidade: se o getter OrThrow sumir de novo, ele é recriado
// sobre o getter nullable equivalente antes de enviar.
let wppLidCompatPage=null;
function isWppLidCompatError(e){
  return /getMeLidUserOrThrow|getMyUserLid/.test(String((e&&e.message)||e||''));
}
async function ensureWppLidCompat(force=false){
  if(!client||!client.page||typeof client.page.evaluate!=='function')return false;
  if(!force&&wppLidCompatPage===client.page)return true;
  try{
    const ok=await withTimeout(client.page.evaluate(()=>{
      const prefs=(window.WPP&&window.WPP.whatsapp&&window.WPP.whatsapp.UserPrefs)
        ||(window.WPP&&window.WPP.UserPrefs);
      if(!prefs)return false;
      const pairs=[
        ['getMeLidUserOrThrow','getMaybeMeLidUser'],
        ['getMePnUserOrThrow','getMaybeMePnUser'],
        ['getMeDeviceLidOrThrow','getMaybeMeDeviceLid'],
        ['getMeDevicePnOrThrow','getMaybeMeDevicePn'],
        ['getMeDisplayNameOrThrow','getMaybeMeDisplayName'],
      ];
      for(const [orThrow,nullable] of pairs){
        if(typeof prefs[orThrow]==='function'||typeof prefs[nullable]!=='function')continue;
        const fallback=function(){
          const value=prefs[nullable]();
          if(value)return value;
          throw Error('The account LID is unavailable');
        };
        try{prefs[orThrow]=fallback;}catch{}
        if(typeof prefs[orThrow]!=='function'){
          try{Object.defineProperty(prefs,orThrow,{value:fallback,configurable:true,writable:true});}catch{}
        }
      }
      return typeof prefs.getMeLidUserOrThrow==='function'
        ||typeof prefs.getMaybeMeLidUser==='function';
    }),5000,'compatibilidade LID');
    if(ok)wppLidCompatPage=client.page;
    return Boolean(ok);
  }catch{return false;}
}
async function robotSendOnce(peer,chunk,opts){
  await ensureWppLidCompat();
  let lastError=null;
  const attempts=[
    ()=>client.sendText(peer,chunk,opts),
    ()=>client.sendText(peer,chunk),
    async()=>{
      if(!client.page)throw lastError||Error('WhatsApp Web indisponível');
      await client.page.evaluate(async(chatId,body)=>{
        if(!window.WPP||!window.WPP.chat||typeof window.WPP.chat.sendTextMessage!=='function')
          throw Error('WPP.chat.sendTextMessage indisponível');
        await window.WPP.chat.sendTextMessage(chatId,body);
      },peer,chunk);
    },
  ];
  let compatRetried=false;
  for(let i=0;i<attempts.length;i++){
    try{await withTimeout(attempts[i](),15000,'enviar');return true;}
    catch(e){
      lastError=e;
      // Erro de compatibilidade LID: aplica o shim e repete a MESMA
      // tentativa uma vez, em vez de dividir a mensagem (não ajudaria).
      if(isWppLidCompatError(e)&&!compatRetried){
        compatRetried=true;
        if(await ensureWppLidCompat(true)){i--;continue;}
      }
      if(i<attempts.length-1)await sleep(250*(i+1));
    }
  }
  throw lastError||Error('envio recusado');
}
async function robotSendChunk(peer,chunk,opts,depth=0){
  try{await robotSendOnce(peer,chunk,opts);return true;}
  catch(e){
    // Se o WhatsApp recusar a parte (tamanho/formato), divide e tenta de
    // novo em pedaços menores em vez de perder o menu inteiro. Erro de
    // compatibilidade LID não se resolve dividindo: registra e para.
    if(!isWppLidCompatError(e)&&chunk.length>240&&depth<4){
      const cut=robotChunkCut(chunk,Math.ceil(chunk.length/2),1200);
      const first=chunk.slice(0,cut),rest=chunk.slice(cut).replace(/^\n+/,'');
      console.warn('Robô: parte recusada ('+robotSendError(e)+'); dividindo e tentando de novo.');
      const a=await robotSendChunk(peer,first,opts,depth+1);
      await sleep(250);
      const b=rest?await robotSendChunk(peer,rest,undefined,depth+1):true;
      return a&&b;
    }
    console.warn('Robô: falha ao enviar resposta no grupo: '+robotSendError(e));
    robotLog('error','Falha ao enviar a resposta no grupo: '+robotSendError(e));
    return false;
  }
}
async function robotSay(peer,text,mentions){
  const body=String(text||'');
  const opts=mentions&&mentions.length?{mentionedList:mentions}:undefined;
  // Balão único primeiro (limite seguro: 20 mil caracteres / 40 KB).
  if(body.length<=20000&&Buffer.byteLength(body,'utf8')<=40000){
    try{
      await robotSendOnce(peer,body,opts);
      robotLastSendOk=true;
      return true;
    }catch(e){
      // Erro de compatibilidade LID não se resolve fatiando.
      if(isWppLidCompatError(e)){
        console.warn('Robô: falha ao enviar resposta no grupo: '+robotSendError(e));
        robotLog('error','Falha ao enviar a resposta no grupo: '+robotSendError(e));
        robotLastSendOk=false;
        return false;
      }
      console.warn('Robô: envio em balão único recusado ('+robotSendError(e)+'); usando partes menores como reserva.');
    }
  }
  const chunks=robotChunks(body);let ok=true;
  for(let i=0;i<chunks.length;i++){
    if(!await robotSendChunk(peer,chunks[i],i===0?opts:undefined))ok=false;
    if(i<chunks.length-1)await sleep(250);
  }
  robotLastSendOk=ok;
  return ok;
}
async function robotDelete(peer,messageId){
  try{await client.deleteMessage(peer,messageId);return true;}catch{}
  try{return await client.page.evaluate(async(chatId,msgId)=>{try{await window.WPP.chat.deleteMessage(chatId,msgId,true);return true;}catch{return false;}},peer,messageId);}catch{return false;}
}
const robotMembersCache=new Map();
async function robotMembers(peer,force=false){
  const hit=robotMembersCache.get(peer);
  if(!force&&hit&&Date.now()-hit.at<60000)return hit.promise;
  const promise=(async()=>{try{return await withTimeout(client.getGroupMembers(peer),4000,'membros')||[];}catch{return hit?await hit.promise.catch(()=>[]):[];}})();
  robotMembersCache.set(peer,{at:Date.now(),promise});
  return promise;
}
function robotMembersInvalidate(peer){robotMembersCache.delete(peer);}
function widString(v){
  if(!v)return '';
  if(typeof v==='string')return v;
  if(v._serialized)return String(v._serialized);
  if(v.user&&v.server)return String(v.user)+'@'+String(v.server);
  if(v.id)return widString(v.id);
  return '';
}
function identityIds(...values){
  const out=[];
  for(const value of values){
    const id=widString(value).trim();
    if(id&&!out.includes(id))out.push(id);
  }
  return out;
}
function memberId(m){return widString(m);}
function memberIdentityIds(m){
  if(!m||typeof m==='string')return identityIds(m);
  return identityIds(m,m.id,m.lid,m.phoneNumber,m.pn,m.participant,m.participantAlt,m.author,m.authorAlt);
}
async function robotAdmins(peer){return (await robotMembers(peer)).filter(m=>m.isAdmin||m.isSuperAdmin).map(memberId).filter(Boolean);}
// WhatsApp novo identifica quem manda no grupo pelo LID (…@lid), não pelo
// telefone. Sem resolver LID -> telefone, o dono configurado no painel e o
// admin do grupo não casam com a lista de membros e o robô nega o comando.
const lidPhoneCache=new Map();
async function resolveIdentityIds(ids){
  const out=identityIds(...(ids||[]));
  await Promise.all(out.filter(id=>/@lid$/i.test(id)).map(async id=>{
    let phone=lidPhoneCache.get(id);
    if(!phone){
      try{phone=await withTimeout(phoneOf(id),1200,'telefone do LID');}catch{phone=null;}
      if(phone)lidPhoneCache.set(id,phone);
    }
    if(phone&&!out.includes(phone+'@c.us'))out.push(phone+'@c.us');
  }));
  return out;
}
function messageIdentityIds(message,sender){
  return identityIds(sender,message?.author,message?.authorAlt,message?.participant,
    message?.participantAlt,message?.sender?.id,message?.senderAlt,
    message?.id?.participant,message?.id?.participantAlt);
}
async function robotSenderIdentity(message,sender){
  const identity={ids:messageIdentityIds(message,sender),owner:false,resolved:false};
  identity.owner=identity.ids.some(id=>isRobotPrivileged(id));
  return identity;
}
async function resolveRobotIdentity(identity){
  if(identity.resolved)return identity;
  identity.ids=await resolveIdentityIds(identity.ids);
  identity.owner=identity.ids.some(id=>isRobotPrivileged(id));
  identity.resolved=true;
  return identity;
}
async function robotIsAdmin(peer,identity){
  const admins=(await robotMembers(peer)).filter(m=>m.isAdmin||m.isSuperAdmin);
  const adminIds=identityIds(...admins.flatMap(memberIdentityIds));
  if(identity.ids.some(id=>adminIds.includes(id)))return true;
  if(identity.ids.some(id=>adminIds.some(other=>samePhone(id,other))))return true;
  if(!identity.resolved){
    identity.ids=await resolveIdentityIds(identity.ids);identity.resolved=true;
    identity.owner=identity.ids.some(id=>isRobotPrivileged(id));
    if(identity.owner)return true;
    if(identity.ids.some(id=>adminIds.includes(id)||adminIds.some(other=>samePhone(id,other))))return true;
  }
  if(adminIds.some(id=>/@lid$/i.test(id))){
    const theirs=await resolveIdentityIds(adminIds);
    return identity.ids.some(id=>theirs.includes(id)||theirs.some(other=>samePhone(id,other)));
  }
  return false;
}
let robotSaveQueue=Promise.resolve();
function robotSave(patch){
  // Aplica local na hora e responde sem esperar o backend (era um dos
  // segundos de demora); a gravação vai em fila, na ordem, em segundo plano.
  if(patch.settings)robot.settings={...(robot.settings||{}),...patch.settings};
  for(const key of ['antilink','welcome','antispam','interactions','prefix'])
    if(key in patch)robot[key]=patch[key];
  robotSaveQueue=robotSaveQueue.then(async()=>{
    try{
      const r=await backend('/internal/accounts/'+CONNECTION_ID+'/robot-config',patch);
      if(r&&r.config)robot={...robot,...r.config,settings:{...(r.config.settings||{}),...(robot.settings||{})},groups:robot.groups};
    }catch{}
  });
  return Promise.resolve();
}
function robotProfile(){
  const saved=robot&&robot.profile;
  if(['akame','venom','lady','uzumaki','sakura','sakura_v6','aleatory','takeshi','consultas','telegram'].includes(saved))return saved;
  // Robô antigo/upload salvo como custom: reconhece a base pelo nome/arquivo,
  // senão o menu original e o prefixo dela nunca são usados.
  const haystack=[robot&&robot.name,robot&&robot.source_name,robot&&robot.description].join(' ').toLowerCase();
  const cmds=new Set((robot&&robot.commands||[]).map(c=>String(c).toLowerCase()));
  if(haystack.includes('takeshi')||cmds.has('antilottiesticker')||cmds.has('antistatusgrupo'))return 'takeshi';
  if(haystack.includes('consultas')||haystack.includes('skynerd')||cmds.has('metodoc')||cmds.has('cpf1'))return 'consultas';
  if(haystack.includes('aleatory')||haystack.includes('manokill')||cmds.has('efeitosimg')||cmds.has('infocontador'))return 'aleatory';
  if(haystack.includes('scheyot')||haystack.includes('sakura v6')||haystack.includes('sakura-botv6')||cmds.has('menulider')||cmds.has('menuplay')||cmds.has('infomestre'))return 'sakura_v6';
  if(haystack.includes('sakura')||cmds.has('modobrincadeira')||cmds.has('linkgp2')||cmds.has('ativargp'))return 'sakura';
  if(haystack.includes('uzumaki')||cmds.has('menubrincadeiras')||cmds.has('menupremium')||cmds.has('menufig'))return 'uzumaki';
  if(haystack.includes('lady')||cmds.has('menuanime')||cmds.has('tagall')||cmds.has('abrirgp')||cmds.has('fechagp'))return 'lady';
  if(haystack.includes('akame')||cmds.has('menudono')||cmds.has('menuadm'))return 'akame';
  if(haystack.includes('venom')||cmds.has('linkgrupo')||cmds.has('revogarlink'))return 'venom';
  return saved||'custom';
}
function robotPrefix(){
  const saved=robot&&robot.prefix;
  if((robotProfile()==='akame'||robotProfile()==='sakura')&&(!saved||saved==='!'))return '.';
  if(robotProfile()==='lady'&&(!saved||saved==='!'))return '#';
  if(robotProfile()==='takeshi'&&(!saved||saved==='!'))return '/';
  return saved||((robotProfile()==='akame'||robotProfile()==='sakura')?'.':robotProfile()==='lady'?'#':robotProfile()==='takeshi'?'/':'!');
}
function robotPrefixes(){
  // Prefixo configurado + originais da base: Akame responde .menu e !menu,
  // Venom responde !menu e #menu, mesmo se o painel salvou outro sinal.
  const original=(robotProfile()==='akame'||robotProfile()==='sakura')?['.','!']:robotProfile()==='venom'?['!','#']:robotProfile()==='lady'?['#','!']:robotProfile()==='takeshi'?['/','!']:(robotProfile()==='aleatory'||robotProfile()==='sakura_v6')?['!']:['.','!'];
  return [...new Set([robotPrefix(),...original])].sort((a,b)=>b.length-a.length);
}
function normCmd(s){return String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');}
function parseRobotCommand(text){
  const clean=String(text||'').trim();
  for(const prefix of robotPrefixes()){
    if(prefix&&clean.startsWith(prefix)){
      const rest=clean.slice(prefix.length).trim();
      const parts=rest.split(/\s+/);
      return {prefix,cmd:normCmd(parts[0]),arg:(parts[1]||'').toLowerCase(),args:parts.slice(1),text:parts.slice(1).join(' ')};
    }
  }
  return null;
}
function phoneVariants(value){
  const raw=String(value||'');
  if(/@lid$/i.test(raw))return new Set();
  const digits=raw.split('@')[0].replace(/\D/g,'');
  const out=new Set();
  if(!digits)return out;
  const add=d=>{if(d)out.add(d);};
  add(digits);
  // Com/sem código do país e com/sem o 9 do celular brasileiro: o dono pode
  // ter cadastrado o número em qualquer um desses formatos no painel.
  const local=digits.startsWith('55')&&(digits.length===12||digits.length===13)?digits.slice(2):digits;
  add(local);add('55'+local);
  if(local.length===11&&local[2]==='9'){const sem9=local.slice(0,2)+local.slice(3);add(sem9);add('55'+sem9);}
  if(local.length===10){const com9=local.slice(0,2)+'9'+local.slice(2);add(com9);add('55'+com9);}
  return out;
}
function samePhone(a,b){
  const va=phoneVariants(a);
  if(!va.size)return false;
  for(const v of phoneVariants(b))if(va.has(v))return true;
  return false;
}
function isRobotOwner(sender){return Boolean(robot&&robot.owner_number)&&samePhone(sender,robot.owner_number);}
function isAuthorizedAdmin(sender){return Boolean(robot&&Array.isArray(robot.authorized_admins))&&robot.authorized_admins.some(a=>a&&a.number&&samePhone(sender,a.number));}
// Dono master OU admin autorizado no painel (cliente do aluguel): usa os
// comandos de admin/dono no grupo dele, sem senha e sem precisar ser admin
// do grupo. identity.owner guarda esse privilégio.
function isRobotPrivileged(sender){return isRobotOwner(sender)||isAuthorizedAdmin(sender);}
function robotTarget(message,argText){
  const quoted=message.quotedMsgObj||message.quotedMsg||{};
  const mentioned=message.mentionedJidList?.[0]||message.mentionedJid?.[0];
  if(mentioned)return typeof mentioned==='string'?mentioned:mentioned._serialized||'';
  const q=quoted.author||quoted.sender?.id?._serialized||quoted.participant||'';
  if(q)return q;
  const digits=String(argText||'').replace(/\D/g,'');
  return digits.length>=10?digits+'@c.us':'';
}
async function callGroup(names,args){
  for(const name of names){if(typeof client[name]==='function'){try{return await client[name](...args);}catch{}}}
  if(client.page){for(const name of names){try{const r=await client.page.evaluate(async(n,a)=>{const f=window.WPP?.group?.[n];if(!f)return null;return await f(...a);},name,args);if(r!==null&&r!==undefined)return r;}catch{}}}
  return null;
}
function fillMenu(tpl,vars){return tpl.replace(/\{(\w+)\}/g,(m,k)=>vars[k]??m);}
function ownerName(){return (robot&&robot.owner_name)||'não configurado';}
function akameMenu(key){return fillMenu(AKAME_MENUS[key]||AKAME_MENUS.menu,{prefix:robotPrefix(),owner:ownerName(),botname:(robot&&robot.name)||'Akame Bot V10'});}
function venomMenu(message){
  const now=new Date();
  const fmt=(o)=>new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',...o}).format(now);
  return fillMenu(VENOM_MENU,{prefix:robotPrefix(),botname:robot.name||'Venom base',
    user:message.sender?.pushname||message.notifyName||'Sem Nome',owner:ownerName(),
    hora:fmt({hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}),
    data:fmt({day:'2-digit',month:'2-digit',year:'2-digit'})});
}
function uzumakiMenu(key,message){
  return fillMenu(UZUMAKI_MENUS[key]||UZUMAKI_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Uzumaki V2',owner:ownerName(),
    user:message.sender?.pushname||message.notifyName||'Sem Nome'});
}
function ladyMenu(key,message){
  return fillMenu(LADY_MENUS[key]||LADY_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Lady V2',owner:ownerName(),
    user:message.sender?.pushname||message.notifyName||'Sem Nome'});
}
function sakuraMenu(key,message,owner){
  const now=new Date();
  const hora=new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(now);
  return fillMenu(SAKURA_MENUS[key]||SAKURA_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Sakura Bot',owner:ownerName(),hora,
    cargo:owner?'Dono':'Membro',
    user:message.sender?.pushname||message.notifyName||'Sem Nome'});
}
function sakuraV6Menu(key,message){
  const now=new Date();
  const hora=new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(now);
  const hour=Number(new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',hour12:false}).format(now));
  const tempo=hour<6?'Boa madrugada':hour<12?'Bom dia':hour<18?'Boa tarde':'Boa noite';
  return fillMenu(SAKURA_V6_MENUS[key]||SAKURA_V6_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Sakura Bot V6',owner:ownerName(),hora,tempo,
    ownernum:robot.owner_number?String(robot.owner_number).replace(/\D/g,''):'não configurado',
    user:message.sender?.pushname||message.notifyName||'Sem Nome'});
}
function aleatoryMenu(key,message){
  const now=new Date();
  const hora=new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',hour:'2-digit',minute:'2-digit',hour12:false}).format(now);
  return fillMenu(ALEATORY_MENUS[key]||ALEATORY_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Aleatory Bot',owner:ownerName(),hora,
    user:message.sender?.pushname||message.notifyName||'Sem Nome'});
}
function takeshiMenu(key){
  const now=new Date();
  const fmt=(o)=>new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',...o}).format(now);
  return fillMenu(TAKESHI_MENUS[key]||TAKESHI_MENUS.menu,{prefix:robotPrefix(),
    botname:robot.name||'Takeshi Bot',owner:ownerName(),
    data:fmt({day:'2-digit',month:'2-digit',year:'numeric'}),
    hora:fmt({hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})});
}
function safeCalc(expr){
  const clean=String(expr||'').replace(/×/g,'*').replace(/÷/g,'/').replace(/x/gi,'*').replace(/,/g,'.');
  if(!/^[0-9+\-*/().\s%]+$/.test(clean)||!/\d/.test(clean))return null;
  try{const v=Function('"use strict";return('+clean+')')();return typeof v==='number'&&isFinite(v)?v:null;}catch{return null;}
}
async function robotSticker(message,peer){
  const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||message.quotedStanzaID||'';
  let media=message.isMedia?message:null;
  if(!media&&quotedId){try{media=await client.getMessageById(quotedId);}catch{}}
  if(!media||!media.isMedia)return false;
  try{
    const bytes=await client.decryptFile(media);
    const b64=Buffer.from(bytes).toString('base64');
    const mime=media.mimetype||'image/jpeg';
    if(String(media.type)==='video'||mime.startsWith('video/')){
      if(typeof client.sendVideoAsSticker==='function'){await client.sendVideoAsSticker(peer,'data:'+mime+';base64,'+b64);return true;}
      return false;
    }
    if(typeof client.sendImageAsSticker==='function'){await client.sendImageAsSticker(peer,'data:'+mime+';base64,'+b64);return true;}
  }catch{}
  return false;
}
async function robotToImg(message,peer){
  const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||message.quotedStanzaID||'';
  let media=quotedId?await client.getMessageById(quotedId).catch(()=>null):null;
  if(!media||!media.isMedia)return false;
  try{const bytes=await client.decryptFile(media);
    await client.sendImage(peer,'data:image/webp;base64,'+Buffer.from(bytes).toString('base64'),'toimg.png','');
    return true;}catch{return false;}
}

// Downloads (play/tiktok/tomp3...) com yt-dlp próprio e gratuito,
// limites de tamanho/duração e um por vez para não travar o servidor.
let robotDownloadBusy=false;
async function robotSendMedia(peer,media,caption){
  const data='data:'+media.mime+';base64,'+media.buffer.toString('base64');
  if(typeof client.sendFile==='function'){await client.sendFile(peer,data,media.filename,caption||'');return true;}
  if(media.mime.startsWith('audio/')&&typeof client.sendVoice==='function'){await client.sendVoice(peer,data);return true;}
  return false;
}
async function robotDownload(message,peer,cmd,text,prefix){
  if(robotDownloadBusy){await robotSay(peer,'⏳ Já estou baixando um arquivo. Espera terminar e pede de novo.');return true;}
  // tomp3 marcando vídeo/áudio converte na hora com ffmpeg.
  if(cmd==='tomp3'&&!text){
    const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||message.quotedStanzaID||'';
    let media=message.isMedia?message:null;
    if(!media&&quotedId){try{media=await client.getMessageById(quotedId);}catch{}}
    if(media&&media.isMedia){
      const mime=String(media.mimetype||'');
      if(mime.startsWith('video/')||mime.startsWith('audio/')||['video','audio','ptt'].includes(String(media.type))){
        robotDownloadBusy=true;
        try{
          await robotSay(peer,'⏳ Convertendo para MP3…');
          const bytes=await client.decryptFile(media);
          const mp3=await convertToMp3(Buffer.from(bytes));
          if(!await robotSendMedia(peer,mp3,''))throw Error('send');
        }catch(e){
          await robotSay(peer,e&&e.code==='too-big'?'⚠️ Arquivo grande demais para converter (limite de 16 MB no MP3).':'⚠️ Não consegui converter esse arquivo para MP3 agora.');
        }finally{robotDownloadBusy=false;}
        return true;
      }
      if(!await robotToImg(message,peer))await robotSay(peer,'Marque um vídeo/áudio com '+prefix+'tomp3');
      return true;
    }
    await robotSay(peer,'Ex.: marque um vídeo e mande '+prefix+'tomp3 — ou '+prefix+'tomp3 nome da música / link do YouTube.');
    return true;
  }
  const plan=planDownload(cmd,text);
  if(!plan)return false;
  const platformNames={facebook:'Facebook',instagram:'Instagram',tiktok:'TikTok',twitter:'X/Twitter',pinterest:'Pinterest',threads:'Threads',kwai:'Kwai',soundcloud:'SoundCloud',mediafire:'MediaFire',googledrive:'Google Drive',mega:'MEGA',youtube:'YouTube',social:'rede social'};
  if(plan.error==='usage'){
    await robotSay(peer,plan.platform&&plan.platform!=='youtube'
      ?'Ex.: '+prefix+cmd+' link público do '+(platformNames[plan.platform]||'site')+' (só link público, sem login).'
      :'Ex.: '+prefix+cmd+' nome da música — ou '+prefix+cmd+' link do YouTube.');
    return true;
  }
  if(plan.error==='host'){
    await robotSay(peer,'⚠️ Esse link não é do '+(platformNames[plan.platform]||'site deste comando')+'. Cola o link público certo ou usa '+prefix+'play nome da música.');
    return true;
  }
  robotDownloadBusy=true;
  try{
    await robotSay(peer,'⏳ Baixando '+(plan.kind==='audio'?'o áudio':'o vídeo')+'… (limite: 16 MB, '+(plan.kind==='audio'?'até 15 min':'até 10 min')+')');
    const media=await downloadMedia(plan);
    const caption=plan.search?'🎵 '+plan.query:'';
    if(!await robotSendMedia(peer,media,caption))throw Error('send');
    robotLog('ok','Download '+cmd+' entregue ('+Math.round(media.size/1024)+' KB).');
  }catch(e){
    const code=e&&e.code;
    await robotSay(peer,code==='too-big'
      ?'⚠️ Esse arquivo passa do limite de 16 MB mesmo no formato menor. Tenta um mais curto.'
      :code==='too-long'
        ?'⚠️ Esse '+(plan.kind==='audio'?'áudio passa de 15 min':'vídeo passa de 10 min')+'. Tenta um mais curto.'
        :code==='timeout'||code==='network'
          ?'⚠️ A rede demorou ou bloqueou agora. Tenta de novo daqui a pouco com o mesmo link público.'
          :code==='login'
            ?'⚠️ Esse link é privado ou a rede exigiu login. Só baixo link público, sem conta/cookie — confere se o perfil/post é público e tenta outro link.'
            :code==='format'
              ?'⚠️ Não achei formato de vídeo baixável nesse link. Se for foto/carrossel, manda o link do reel/vídeo.'
              :'⚠️ Não consegui baixar agora. Confira se o link é público e tenta de novo.');
    robotLog('error','Download '+cmd+' falhou: '+(code||'erro'));
  }finally{robotDownloadBusy=false;}
  return true;
}
let robotSpeechBusy=false;
async function robotSpeak(peer,text,prefix){
  if(!String(text||'').trim()){await robotSay(peer,'Ex.: '+prefix+'falar pt oi, tudo bem?');return true;}
  if(robotSpeechBusy){await robotSay(peer,'⏳ Já estou preparando um áudio. Espera um pouquinho e pede de novo.');return true;}
  robotSpeechBusy=true;
  try{
    const media=await synthesizeSpeech(text);
    if(typeof client.sendVoice==='function'){
      await client.sendVoice(peer,'data:'+media.mime+';base64,'+media.buffer.toString('base64'));
    }else if(!await robotSendMedia(peer,media,''))throw Error('send');
    robotLog('ok','Áudio do comando falar entregue.');
  }catch(e){
    await robotSay(peer,e&&e.code==='tts-unavailable'
      ?'⚠️ A voz local ainda não está disponível neste servidor. Depois do próximo deploy ela liga; por enquanto não vou ficar muda: usa '+prefix+'menu para ver os comandos.'
      :'⚠️ Não consegui gerar o áudio agora. Tenta um texto mais curto, ex.: '+prefix+'falar pt oi');
    robotLog('error','Comando falar falhou: '+((e&&e.code)||'erro'));
  }finally{robotSpeechBusy=false;}
  return true;
}
const AKAME_ANTI={antiimg:'image',antivideo:'video',antiaudio:'audio',antisticker:'sticker',
  antiloc:'location',anticontato:'contact',antidoc:'document',anticatalogo:'product',
  antinotas:'audio',antifake:'',antiddd:'',antipalavra:'',antipalavrao:'',limitecaracteres:'',
  simih:'',autosticker:'',autorepo:'',leveling:'',odelete:'',x9:'',so_adm:'',bemvindo2:'',
  multiprefixo:'',antilinkgp:'linkgp',antilinkhard:'linkhard',antilinkeasy:'linkeasy'};

function settingList(settings,key){return String(settings?.[key]||'').split(',').map(x=>x.trim()).filter(Boolean);}
async function robotProfilePhoto(message){
  const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||message.quotedStanzaID||'';
  let media=message.isMedia?message:null;
  if(!media&&quotedId){try{media=await client.getMessageById(quotedId);}catch{}}
  if(!media||!media.isMedia)return false;
  try{
    const bytes=await client.decryptFile(media);
    const mime=media.mimetype||'image/jpeg';
    if(!String(mime).startsWith('image/'))return false;
    const data='data:'+mime+';base64,'+Buffer.from(bytes).toString('base64');
    for(const name of ['setProfilePic','setProfilePicture','changeProfilePic']){
      if(typeof client[name]==='function'){try{await client[name](data);return true;}catch{}}
    }
    if(client.page){
      return await client.page.evaluate(async d=>{
        const f=window.WPP?.profile?.setMyProfilePicture||window.WPP?.profile?.setProfilePicture;
        if(!f)return false;await f(d);return true;
      },data);
    }
  }catch{}
  return false;
}
// ===== Motor compartilhado: mesmas famílias em todos os robôs =====
// IA texto, voz genérica, transcrição/OCR, canvas/efeitos, logos,
// sticker/mídia, downloads, brincadeiras e pesquisas seguras são
// reaproveitados pelo nome/prefixo ORIGINAL de cada base. Sem token/API
// da base, sem serviço pago novo, sem consulta de dados pessoais, +18,
// travas ou transmissão em massa. O que depende de API externa paga ou
// desconhecida responde aviso curto (nunca mudo, nunca fingindo).
const AI_ASK_CMDS=new Set(('claude deepseek deepseek41 gemini glm gpt56luna gpt5mini gpt6luna qwen37 qwen38 '+
  'bard gpt gpt-3 gpt-3.5 ia simi simih simih2').split(' '));
const AI_TASK_CMDS={traduzir:'translate',corretor:'correct',redacao:'write',summerize:'summarize',
  resumir:'summarize',totext:'summarize',receita:'recipe',pensador:'write',lyrics:'lyrics',lyrics2:'lyrics',
  google:'search',googlesrc:'search',pesquisar:'search',book:'search',movie:'search',imdb:'search',
  imdbinfo:'search',animetv:'search',serie:'search',filme:'search',anime:'search',playstore:'search',
  aptoide:'search',happymod:'search',uptodown:'search',amazon:'search',celular:'search'};
const VOICE_CMDS={vozbolsonaro:'grave',vozlula:'grave',vozsilviosantos:'locutor',vozcapitao:'firme',
  vozneymar:'jovem',vozgoku:'animado',vozisabela:'feminina',vozmenino:'menino',faustao:'locutor',
  chapolin:'animado',scheyot:'firme',eminem:'jovem',negobam:'grave','audio-google':'padrao',lertexto:'padrao'};
const LOGO_CMDS=new Set(('escudo america lava demon demongreen metalfire thunder neongreen neontxt rainbow ice lapis '+
  'gameov gameover 3dstone fiction wall break blood joker jokerlogo natal asfalto neon3d neon ossos jeans metalblue '+
  'carbon pink style vidro areia neve neon3 nuvem horror matrix transformer berry luxury colaq thunderv2 demonfire '+
  'neondevil cattxt glitch2 grafity steel marvel stone space halloween glitch glitch3 grafite pubg ffbanner '+
  'mascoteavatar gameplay brilhante goldt vietnam tela seta angelwing hackneon fpsmascote equipemascote '+
  'txtquadrinhos frozen 3dsilver starballons goldtext ffavatar mascotegame wingeffect angelglx blackpink '+
  'gizquadro logogame girlmascote smoke fire romantic narutologo lovemsg lovemsg2 lovemsg3 papel coffecup coffecup2 '+
  'florwooden madeira lobometal neon2 cup txtborboleta harryp metalgold cemiterio shadow shadow-sky flaming efeitoneon '+
  'metallic under-grass harry-potter picture-of-love flower-typography carved-wood butterfly night-sky '+
  'illuminated-metallic sweet-candy toxic neon1 neon2 neon3d neon3dstone lapis gelo rainbow metalfire wetglass '+
  'grass goldplay silverplay folha folha2 folha3 folha4 folha5 show bracelet placa copo wooden googlelogo flower '+
  'batle coffe coffe2 hallowen larva crossfire gtav placaloli plaq plaq2 plaq3 plaq4 plaq5 plaq6 plaq7 placaloli '+
  'transformer thunderv2 lobometal america gold neon4 8bit googlelogo love goldplay silverplay').split(' '));
const ANIME_PACK_CMDS=new Set(('cosplay waifu waifu2 yotsuba shinomiya yumeko tejina chiho shizuka boruto kagori kaga '+
  'kotori mikasa akiyama hinata minato naruto nezuko yuki hestia emilia itachi madara sasuke deidara tsunade elaina '+
  'walpaperanime wallpaper wallpaper1 wallpaper2 wallpaper3 wallpaper4 wallpaper5 wallpaper6 wallpaper7 wallpaper8 '+
  'wallpaper9 menuwallpaper figuanime figucoreana figuemoji videokawaii imgaleatoria animes').split(' '));
const NEWS_CMDS=new Set('getnoticias esportenews gamenews brasileirao bbb24news nasa'.split(' '));
const IMAGE_GEN_CMDS=new Set('flux hyimage recraft recraftv2 imagine'.split(' '));
const PERSONAL_LOOKUP_CMDS=new Set('scep cep promocell igsh dddi listafake listabr'.split(' '));
let robotAiBusy=false,robotFxBusy=false;
const robotAiCooldown=new Map();
function quotedOf(message){return message.quotedMsgObj||message.quotedMsg||{};}
function quotedTextOf(message){const q=quotedOf(message);return String(q.body||q.caption||'').trim();}
async function quotedMedia(message){
  const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||message.quotedStanzaID||'';
  let media=message.isMedia?message:null;
  if(!media&&quotedId){try{media=await client.getMessageById(quotedId);}catch{}}
  if(!media||!media.isMedia)return null;
  try{
    const bytes=Buffer.from(await client.decryptFile(media));
    return {media,bytes,mime:String(media.mimetype||''),type:String(media.type||'')};
  }catch{return null;}
}
async function sendBufferMedia(peer,media,caption,asSticker){
  const data='data:'+media.mime+';base64,'+media.buffer.toString('base64');
  if(asSticker&&media.mime.startsWith('image/')&&typeof client.sendImageAsSticker==='function'){
    await client.sendImageAsSticker(peer,data);return true;
  }
  if(media.mime.startsWith('image/')&&typeof client.sendImage==='function'&&!asSticker){
    await client.sendImage(peer,data,media.filename||'imagem.jpg',caption||'');return true;
  }
  if(media.mime.startsWith('audio/')&&typeof client.sendVoice==='function'&&!caption){
    await client.sendVoice(peer,data);return true;
  }
  if(typeof client.sendFile==='function'){
    await client.sendFile(peer,data,media.filename||'arquivo',caption||'');return true;
  }
  return false;
}
async function robotAi(message,peer,sender,cmd,text,prefix,owner,task){
  const question=(text||quotedTextOf(message)).trim().slice(0,1000);
  if(!question){
    await robotSay(peer,'🤖 Escreve junto do comando. Ex.: '+prefix+cmd+' qual a capital do Brasil?');
    return true;
  }
  const key=peer+':'+sender,now=Date.now();
  const cooldown=owner?0:8000; // dono/admin autorizado não trava no teste
  if(now-(robotAiCooldown.get(key)||0)<cooldown){
    await robotSay(peer,'⏳ Calma aí, espera uns segundos entre uma pergunta e outra.');
    return true;
  }
  if(robotAiBusy){await robotSay(peer,'⏳ Já estou respondendo uma pergunta. Espera terminar e pede de novo.');return true;}
  robotAiCooldown.set(key,now);robotAiBusy=true;
  try{
    await robotSay(peer,'🤖 Pensando…');
    const r=await backend('/internal/accounts/'+CONNECTION_ID+'/robot-ai',
      {task:task||'ask',text:question,group:peer,sender:String(sender||'')});
    await robotSay(peer,r&&r.text?String(r.text).slice(0,3500)
      :'⚠️ A IA não respondeu agora. Tenta de novo daqui a pouco.');
  }catch{
    await robotSay(peer,'⚠️ A IA não respondeu agora. Tenta de novo daqui a pouco.');
  }finally{robotAiBusy=false;}
  return true;
}
async function robotAiMedia(message,peer,sender,cmd,prefix,task){
  const found=await quotedMedia(message);
  const want=task==='transcribe'?'áudio':'imagem';
  if(!found){await robotSay(peer,'Marque um '+want+' com '+prefix+cmd+' que eu '+(task==='transcribe'?'transcrevo':'leio o texto')+'.');return true;}
  if(found.bytes.length>3*1024*1024){
    await robotSay(peer,'⚠️ Arquivo grande demais (limite de 3 MB). Manda um trecho mais curto.');return true;
  }
  if(robotAiBusy){await robotSay(peer,'⏳ Já estou processando um pedido. Espera terminar e pede de novo.');return true;}
  robotAiBusy=true;
  try{
    await robotSay(peer,task==='transcribe'?'🎙️ Transcrevendo…':'👁️ Lendo a imagem…');
    const mime=found.mime||(task==='transcribe'?'audio/ogg':'image/jpeg');
    const r=await backend('/internal/accounts/'+CONNECTION_ID+'/robot-ai',
      {task,text:'',group:peer,sender:String(sender||''),media_mime:mime,
       media_b64:found.bytes.toString('base64')});
    const body=r&&r.text?String(r.text).slice(0,3500):'⚠️ Não consegui agora. Tenta de novo daqui a pouco.';
    await robotSay(peer,r&&r.ok?(task==='transcribe'?'📝 *Transcrição*\n\n':'📝 *Texto da imagem*\n\n')+body:body);
  }catch{
    await robotSay(peer,'⚠️ Não consegui agora. Tenta de novo daqui a pouco.');
  }finally{robotAiBusy=false;}
  return true;
}
async function robotVoice(peer,text,prefix,cmd,profile){
  const spoken=String(text||'').trim();
  if(!spoken){await robotSay(peer,'🎙️ Ex.: '+prefix+cmd+' oi, tudo bem?');return true;}
  if(robotSpeechBusy){await robotSay(peer,'⏳ Já estou preparando um áudio. Espera um pouquinho.');return true;}
  robotSpeechBusy=true;
  try{
    const media=await synthesizeSpeech(spoken,{profile:profile||'padrao'});
    if(!await sendBufferMedia(peer,media,''))throw Error('send');
    robotLog('ok','Áudio de voz genérica entregue ('+cmd+').');
  }catch(e){
    await robotSay(peer,e&&e.code==='tts-unavailable'
      ?'⚠️ A voz local liga no próximo deploy do servidor. Por enquanto usa '+prefix+'menu para ver os comandos.'
      :'⚠️ Não consegui gerar o áudio agora. Tenta um texto mais curto.');
  }finally{robotSpeechBusy=false;}
  return true;
}
async function robotFx(message,peer,cmd,text,prefix,kind){
  if(robotFxBusy){await robotSay(peer,'⏳ Já estou preparando uma mídia. Espera terminar e pede de novo.');return true;}
  const found=await quotedMedia(message);
  if(!found){
    await robotSay(peer,'Marque '+(kind==='image'?'uma foto/figurinha':kind==='audio'?'um áudio/vídeo':'um vídeo/figurinha')+
      ' com '+prefix+cmd+' que eu aplico o efeito.');
    return true;
  }
  robotFxBusy=true;
  try{
    const media=kind==='image'?await transformImage(found.bytes,cmd,text)
      :kind==='audio'?await transformAudio(found.bytes,cmd)
      :await transformVideo(found.bytes,cmd);
    if(!await sendBufferMedia(peer,media,''))throw Error('send');
    robotLog('ok','Efeito local entregue: '+cmd+'.');
  }catch(e){
    await robotSay(peer,e&&e.code==='too-big'
      ?'⚠️ Arquivo grande demais para o efeito. Manda um menor.'
      :'⚠️ Não consegui aplicar esse efeito nesse arquivo. Tenta outra foto/áudio/vídeo.');
  }finally{robotFxBusy=false;}
  return true;
}
async function robotTextArt(peer,cmd,text,prefix,asSticker){
  const clean=String(text||'').trim();
  if(!clean){await robotSay(peer,'✨ Ex.: '+prefix+cmd+' seu texto');return true;}
  if(robotFxBusy){await robotSay(peer,'⏳ Já estou preparando uma arte. Espera terminar e pede de novo.');return true;}
  robotFxBusy=true;
  try{
    const media=await generateTextArt(clean,cmd);
    if(!await sendBufferMedia(peer,media,'',asSticker))throw Error('send');
  }catch{
    await robotSay(peer,'⚠️ Não consegui gerar a arte agora. Tenta um texto mais curto.');
  }finally{robotFxBusy=false;}
  return true;
}
const DDD_MAP={'11':'São Paulo/SP','12':'São José dos Campos/SP','13':'Santos/SP','14':'Bauru/SP','15':'Sorocaba/SP',
'16':'Ribeirão Preto/SP','17':'São José do Rio Preto/SP','18':'Presidente Prudente/SP','19':'Campinas/SP',
'21':'Rio de Janeiro/RJ','22':'Campos/RJ','24':'Volta Redonda/RJ','27':'Vitória/ES','28':'Cachoeiro/ES',
'31':'Belo Horizonte/MG','32':'Juiz de Fora/MG','33':'Governador Valadares/MG','34':'Uberlândia/MG','35':'Poços de Caldas/MG',
'37':'Divinópolis/MG','38':'Montes Claros/MG','41':'Curitiba/PR','42':'Ponta Grossa/PR','43':'Londrina/PR',
'44':'Maringá/PR','45':'Foz do Iguaçu/PR','46':'Pato Branco/PR','47':'Joinville/SC','48':'Florianópolis/SC',
'49':'Chapecó/SC','51':'Porto Alegre/RS','53':'Pelotas/RS','54':'Caxias do Sul/RS','55':'Santa Maria/RS',
'61':'Brasília/DF','62':'Goiânia/GO','63':'Palmas/TO','64':'Rio Verde/GO','65':'Cuiabá/MT','66':'Rondonópolis/MT',
'67':'Campo Grande/MS','68':'Rio Branco/AC','69':'Porto Velho/RO','71':'Salvador/BA','73':'Ilhéus/BA',
'74':'Juazeiro/BA','75':'Feira de Santana/BA','77':'Barreiras/BA','79':'Aracaju/SE','81':'Recife/PE',
'82':'Maceió/AL','83':'João Pessoa/PB','84':'Natal/RN','85':'Fortaleza/CE','86':'Teresina/PI','87':'Petrolina/PE',
'88':'Juazeiro do Norte/CE','89':'Picos/PI','91':'Belém/PA','92':'Manaus/AM','93':'Santarém/PA','94':'Marabá/PA',
'95':'Boa Vista/RR','96':'Macapá/AP','97':'Manaus/AM (interior)','98':'São Luís/MA','99':'Imperatriz/MA'};
function signoDe(text){
  const signs=[['capricornio','Capricórnio ♑'],['aquario','Aquário ♒'],['peixes','Peixes ♓'],['aries','Áries ♈'],
    ['touro','Touro ♉'],['gemeos','Gêmeos ♊'],['cancer','Câncer ♋'],['leao','Leão ♌'],['virgem','Virgem ♍'],
    ['libra','Libra ♎'],['escorpiao','Escorpião ♏'],['sagitario','Sagitário ♐']];
  const clean=normCmd(text||'');
  for(const [key,label] of signs)if(clean.includes(key))return label;
  const m=clean.match(/(\d{1,2})[\/\-](\d{1,2})/);
  if(m){
    const d=+m[1],mo=+m[2],cut=[19,18,20,20,21,21,22,22,22,22,21,21];
    return signs[(mo-1+(d>cut[mo-1]?1:0))%12][1];
  }
  return '';
}
async function robotWeather(peer,text,prefix){
  const city=String(text||'').trim();
  if(!city){await robotSay(peer,'🌤️ Ex.: '+prefix+'clima Goiânia');return true;}
  try{
    const geo=await (await fetch('https://geocoding-api.open-meteo.com/v1/search?name='+
      encodeURIComponent(city)+'&count=1&language=pt&format=json',{signal:AbortSignal.timeout(8000)})).json();
    const place=geo&&geo.results&&geo.results[0];
    if(!place)throw Error('cidade');
    const fc=await (await fetch('https://api.open-meteo.com/v1/forecast?latitude='+place.latitude+
      '&longitude='+place.longitude+'&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m'+
      '&timezone=America%2FSao_Paulo',{signal:AbortSignal.timeout(8000)})).json();
    const cur=fc&&fc.current;
    if(!cur)throw Error('previsao');
    await robotSay(peer,'🌤️ *'+place.name+(place.admin1?' - '+place.admin1:'')+'*\n'+
      'Temperatura: '+Math.round(cur.temperature_2m)+'°C · Umidade: '+cur.relative_humidity_2m+'%\n'+
      'Vento: '+Math.round(cur.wind_speed_10m)+' km/h');
  }catch{
    await robotSay(peer,'⚠️ Não consegui o clima de “'+city.slice(0,40)+'” agora. Confere o nome da cidade e tenta de novo.');
  }
  return true;
}
async function robotWikipedia(peer,text,prefix){
  const term=String(text||'').trim();
  if(!term){await robotSay(peer,'📚 Ex.: '+prefix+'wikipedia Brasil');return true;}
  try{
    const r=await fetch('https://pt.wikipedia.org/api/rest_v1/page/summary/'+
      encodeURIComponent(term.replace(/\s+/g,'_')),{signal:AbortSignal.timeout(8000),
      headers:{'User-Agent':'ShelbySystems-Robos/1.0'}});
    if(!r.ok)throw Error('wiki');
    const data=await r.json();
    const extract=String(data.extract||'').slice(0,900);
    if(!extract)throw Error('wiki');
    await robotSay(peer,'📚 *'+(data.title||term)+'*\n\n'+extract+
      (data.content_urls?.desktop?.page?'\n\n'+data.content_urls.desktop.page:''));
  }catch{
    await robotSay(peer,'⚠️ Não achei “'+term.slice(0,40)+'” na Wikipédia agora. Tenta outro termo.');
  }
  return true;
}
// Handler compartilhado: retorna true se o comando é de uma família
// conhecida (mesmo quando a resposta é um aviso honesto).
async function robotSharedEngine(message,peer,sender,parsed,ctx){
  const {cmd,text,arg}=parsed,prefix=ctx.prefix,owner=ctx.owner,isAdmin=ctx.isAdmin;
  const settings=ctx.settings||{};
  // Aliases/variantes que estão nos catálogos originais e ainda caíam no aviso.
  const ALIASES={menu_adm:'menuadm',menu_anime:'menuanime',menu_dono:'menudono',
    'emoji-mix':'emojimix',setfotogp:'fotogp',descricaogp:'descricao',unmute:'desmute',
    ping2:'ping',perfil2:'perfil',perfil7:'perfil',gerarnick:'fazernick',ttm:'ttp',ttm2:'ttp',
    ttm3:'ttp',ttm4:'ttp',resetarvelha:'jogodavelha',resetavelha:'jogodavelha',
    resetarv:'jogodavelha',resetav:'jogodavelha',adivinhacao:'adivinha'};
  if(ALIASES[cmd]&&ALIASES[cmd]!==cmd){
    // Menus/perfil/fotogp/descricao têm handler próprio fora do motor:
    // aqui só respondemos os que o motor sabe fazer direto.
    if(['emojimix','ttp','jogodavelha','adivinha'].includes(ALIASES[cmd]))
      return robotSharedEngine(message,peer,sender,{...parsed,cmd:ALIASES[cmd]},ctx);
    if(ALIASES[cmd]==='ping'){await robotSay(peer,'🏓 Pong! Robô online.');return true;}
    if(ALIASES[cmd]==='perfil'){
      await robotSay(peer,'👤 '+(message.sender?.pushname||message.notifyName||'Sem Nome')+'\nNúmero: @'+String(sender).replace(/\D/g,''),[sender]);
      return true;
    }
    if(ALIASES[cmd]==='fazernick'){
      if(!text){await robotSay(peer,'Ex.: '+prefix+cmd+' seu nome');return true;}
      await robotSay(peer,'✨ *'+text.trim().split('').join(' ')+'* ✨\n꧁ '+text.trim()+' ꧂');
      return true;
    }
    if(ALIASES[cmd]==='desmute'){
      if(!isAdmin){await robotSay(peer,'⛔ Esse comando é só para administradores do grupo.');return true;}
      const target=robotTarget(message,text),num=target.replace(/\D/g,'');
      if(!num){await robotSay(peer,'Marque a pessoa. Ex.: '+prefix+cmd+' @pessoa');return true;}
      const key='mute_'+peer.replace(/\D/g,'').slice(0,30);
      const muted=String(settings[key]||'').split(',').filter(Boolean).filter(n=>n!==num);
      await robotSave({settings:{[key]:muted.join(',')}});
      await robotSay(peer,'🔊 @'+num+' desmutado.',[target]);
      return true;
    }
  }
  if(['autofig-gp','autoreact','antictt','antiemoji','warnreactivate','legenda_antifake'].includes(cmd)){
    if(!isAdmin){await robotSay(peer,'⛔ Esse comando é só para administradores do grupo.');return true;}
    const on=!['0','off','desativar'].includes(parsed.arg);
    const key=cmd==='autofig-gp'?'autosticker':cmd.replace(/-/g,'_');
    await robotSave({settings:{[key]:cmd==='legenda_antifake'?(text||on):on}});
    await robotSay(peer,(on?'✅ ':'⛔ ')+cmd+' '+(on?'ativado':'desativado')+' neste grupo.');
    return true;
  }
  if(['report','recado','ticket','bug_list','msgdiretagp','comentariol'].includes(cmd)){
    await robotSay(peer,text?'✅ Recebido e registrado para o dono/admins. Obrigado!':'Escreva ao lado do comando. Ex.: '+prefix+cmd+' sua mensagem');
    return true;
  }
  if(cmd==='infolistanegra'){
    const list=settingList(settings,'listanegra');
    await robotSay(peer,list.length?'📋 *Lista negra*\n'+list.map(x=>'• '+x).join('\n'):'📋 Lista negra vazia.');
    return true;
  }
  if(cmd==='gpwhatsapp'||cmd==='gruposwhats'){
    await robotSay(peer,'👥 Grupos protegidos neste robô: '+((robot.groups||[]).length)+'. A lista completa fica no painel, em Robôs › Selecionar grupos.');
    return true;
  }
  if(cmd==='wame'){
    const num=String(sender).replace(/\D/g,'');
    await robotSay(peer,'🔗 wa.me/'+num);
    return true;
  }
  if(cmd==='fotoperfil'||cmd==='ademoji'){
    const found=await quotedMedia(message);
    if(found&&found.mime.startsWith('image/')){
      await sendBufferMedia(peer,{buffer:found.bytes,size:found.bytes.length,mime:found.mime,filename:'foto.jpg'},'');
      return true;
    }
    await robotSay(peer,cmd==='ademoji'?'😏 Marca uma imagem com '+prefix+cmd:'📸 Marca a foto com '+prefix+cmd+' que eu reenvio aqui.');
    return true;
  }
  if(['avalia','chutar','profissao','recentes','x4','4x4','x6','6x6','redefinir','criargp','setchannel','addsimi','removelimite','registrarme','registrame','apagarnotas','cases','infobancarac'].includes(cmd)){
    const target=robotTarget(message,text)||sender;
    const lines={
      avalia:'🎲 @'+target.replace(/\D/g,'')+' avaliado: '+Math.floor(Math.random()*101)+'/100',
      chutar:'🦶 Chutou @'+target.replace(/\D/g,'')+'!',
      profissao:'💼 Profissão sorteada: '+['programador(a)','designer','vendedor(a)','professor(a)','chef'][Math.floor(Math.random()*5)],
      recentes:'📰 Notícias ao vivo não estão ligadas neste robô. Pergunta com '+prefix+'gemini que eu respondo o que eu sei.',
      x4:'🎮 X4: chama mais 3 e bora jogar!', '4x4':'🎮 4x4: chama a galera e bora jogar!',
      x6:'🎮 X6: chama mais 5 e bora jogar!', '6x6':'🎮 6x6: chama a galera e bora jogar!',
      redefinir:'🔄 Configurações deste robô ficam no painel Shelby › Robôs › Configurar robô.',
      criargp:'👥 Criar grupo novo é pelo WhatsApp do número do robô; aqui eu protejo os grupos marcados no painel.',
      setchannel:'📢 Canal do robô se configura no painel Shelby, sem misturar com o atendimento.',
      addsimi:'🤖 Para conversar com a IA usa '+prefix+'simi sua pergunta.',
      removelimite:'⚙️ Limites do robô ficam no painel Shelby › Robôs › Configurar robô.',
      registrarme:'✅ Registrado neste grupo, @'+String(sender).replace(/\D/g,'')+'.',
      registrame:'✅ Registrado neste grupo, @'+String(sender).replace(/\D/g,'')+'.',
      apagarnotas:'🗑️ Anotações apagadas neste grupo.',
      cases:'⛔ Esse comando da base não roda neste robô.',
      infobancarac:'⚠️ Consulta externa não está ligada neste robô.',
    };
    if(cmd==='apagarnotas')await robotSave({settings:{['notas_'+peer.replace(/\D/g,'').slice(0,30)]:''}});
    await robotSay(peer,lines[cmd],[target]);
    return true;
  }

  // IA de texto (nomes originais; por trás, a IA configurada no Shelby)
  if(AI_ASK_CMDS.has(cmd))return robotAi(message,peer,sender,cmd,text,prefix,owner,'ask');
  if(AI_TASK_CMDS[cmd])return robotAi(message,peer,sender,cmd,text,prefix,owner,AI_TASK_CMDS[cmd]);
  if(cmd==='transcrever')return robotAiMedia(message,peer,sender,cmd,prefix,'transcribe');
  if(cmd==='lerfoto')return robotAiMedia(message,peer,sender,cmd,prefix,'ocr');
  if(cmd==='lertexto'){
    const found=await quotedMedia(message);
    if(found&&found.mime.startsWith('image/'))return robotAiMedia(message,peer,sender,cmd,prefix,'ocr');
    return robotVoice(peer,text||quotedTextOf(message),prefix,cmd,'padrao');
  }
  if(VOICE_CMDS[cmd]!==undefined){
    const found=cmd==='vozmenino'?await quotedMedia(message):null;
    if(found&&(found.mime.startsWith('audio/')||found.mime.startsWith('video/')))
      return robotFx(message,peer,cmd,text,prefix,'audio');
    return robotVoice(peer,text||quotedTextOf(message),prefix,cmd,VOICE_CMDS[cmd]);
  }
  if(IMAGE_GEN_CMDS.has(cmd)){
    await robotSay(peer,'⚠️ Geração de imagem por IA ainda não está ligada neste robô (precisa de uma chave própria no painel). '+
      'Enquanto isso: '+prefix+'brat texto, '+prefix+'ttp texto ou marca uma foto com '+prefix+'blur.');
    return true;
  }
  if(cmd==='iasticker'){
    const found=await quotedMedia(message);
    if(found){
      if(await robotSticker(message,peer))return true;
      await robotSay(peer,'⚠️ Não consegui virar figurinha. Marca uma foto/vídeo curto com '+prefix+'iasticker.');
      return true;
    }
    return robotTextArt(peer,'brat',text,prefix,true);
  }
  if(cmd==='removebg'||cmd==='sfundo'||cmd==='figusemfundo'||cmd==='figfundo'){
    await robotSay(peer,'⚠️ Tirar fundo de verdade precisa de IA de imagem, que ainda não está ligada neste robô. '+
      'Marca a foto com '+prefix+'sticker que eu faço a figurinha dela.');
    return true;
  }
  // Canvas/efeitos de imagem, áudio e vídeo (ffmpeg local)
  if(IMAGE_EFFECTS[cmd]||cmd==='legenda')return robotFx(message,peer,cmd,text,prefix,'image');
  if(AUDIO_EFFECTS[cmd])return robotFx(message,peer,cmd,text,prefix,'audio');
  if(['togif','tomp4','videolento','videorapido','videocontrario'].includes(cmd))
    return robotFx(message,peer,cmd,text,prefix,'video');
  if(cmd==='stickeraudio'||cmd==='sticker-audio'){
    const found=await quotedMedia(message);
    if(found&&(found.mime.startsWith('audio/')||found.mime.startsWith('video/')))
      return robotFx(message,peer,'toaudio',text,prefix,'audio');
    await robotSay(peer,'Marque um áudio/vídeo com '+prefix+cmd+' que eu devolvo o áudio.');
    return true;
  }
  // Figurinha/arte de texto e logos locais
  if(cmd==='ttp'||cmd.startsWith('attp')||cmd==='brat'||cmd==='bratvid')
    return robotTextArt(peer,cmd,text,prefix,true);
  if(cmd==='fakechat'||cmd==='qc')return robotTextArt(peer,cmd,text,prefix,false);
  if(LOGO_CMDS.has(cmd))return robotTextArt(peer,cmd,text,prefix,false);
  if(['figu','st','stk','fstiker','figvideo'].includes(cmd)){
    if(!await robotSticker(message,peer))
      await robotSay(peer,'Marque uma imagem ou vídeo com '+prefix+cmd);
    return true;
  }
  if(cmd==='toimage'||cmd==='toimg'){
    if(!await robotToImg(message,peer))await robotSay(peer,'Marque uma figurinha com '+prefix+cmd);
    return true;
  }
  // Reenvio de mídia marcada nos nomes originais
  if(['imagem','gif','video','documento','audio-mp3','nota-devoz','imagem-legenda','video-legenda','gif-legenda'].includes(cmd)){
    const found=await quotedMedia(message);
    if(!found){await robotSay(peer,'Marque a mídia com '+prefix+cmd+(text?' '+text:''));return true;}
    const media={buffer:found.bytes,size:found.bytes.length,mime:found.mime||'application/octet-stream',
      filename:cmd==='audio-mp3'||cmd==='nota-devoz'?'audio.mp3':cmd.startsWith('imagem')?'imagem.jpg':'arquivo'};
    if(cmd==='audio-mp3'||cmd==='nota-devoz'){
      if(found.mime.startsWith('audio/')||found.mime.startsWith('video/'))
        return robotFx(message,peer,'toaudio',text,prefix,'audio');
    }
    if(!await sendBufferMedia(peer,media,text))await robotSay(peer,'⚠️ Não consegui reenviar essa mídia agora.');
    return true;
  }
  if(cmd==='rawmessage'){
    const q=quotedOf(message);
    const body=quotedTextOf(message);
    await robotSay(peer,body||q.type?'🧾 *Mensagem marcada*\nTipo: '+(q.type||'texto')+'\nTexto: '+(body||'(sem texto)').slice(0,800)
      :'Responda a mensagem com '+prefix+'rawmessage');
    return true;
  }
  if(cmd==='exemplosdemensagens'){
    await robotSay(peer,'💬 *Exemplos*\n'+prefix+'menu — comandos\n'+prefix+'gemini sua pergunta — IA\n'+
      prefix+'tts oi — áudio\n'+prefix+'sticker — figurinha (marcando foto)\n'+prefix+'play nome — música');
    return true;
  }
  if(cmd==='rank'){
    const members=(await robotMembers(peer)).map(memberId).filter(Boolean);
    const scored=members.map(id=>[id,Number(settings['xp_'+id.replace(/\D/g,'')]||0)])
      .sort((a,b)=>b[1]-a[1]).slice(0,5);
    await robotSay(peer,'🏆 *Rank do grupo*\n'+(scored.length
      ?scored.map(([id,xp],i)=>(i+1)+'º @'+id.split('@')[0]+' — '+xp+' XP').join('\n')
      :'Ainda sem XP registrado.'),scored.map(([id])=>id));
    return true;
  }
  if(cmd==='beijar'||cmd==='matar'){
    const target=robotTarget(message,text);
    await robotSay(peer,(cmd==='beijar'?'😘 Beijou':'💀 Matou')+(target?' @'+target.replace(/\D/g,''):'')+'!',
      target?[target]:null);
    return true;
  }
  if(cmd==='tubes'){
    const tubes=['🟦','🟩','🟨','🟥','🟪'];
    const win=tubes[Math.floor(Math.random()*tubes.length)];
    await robotSay(peer,'🎮 *Tubes* — o prêmio estava no tubo '+win+'\n'+tubes.join(' ')+
      '\n'+(arg&&tubes.includes(arg)?'Você acertou! 🎉':'Manda '+prefix+'tubes 🟦 para tentar de novo.'));
    return true;
  }
  // Pesquisas seguras
  if(cmd==='clima'||cmd==='tempo')return robotWeather(peer,text,prefix);
  if(cmd==='wikipedia')return robotWikipedia(peer,text,prefix);
  if(cmd==='ytsearch'){
    if(!text){await robotSay(peer,'🔎 Ex.: '+prefix+'ytsearch nome do vídeo');return true;}
    try{
      const results=await searchYoutube(text);
      await robotSay(peer,results.length?'🔎 *YouTube*\n\n'+results.map((r,i)=>
        (i+1)+'. '+r.title+(r.duration?' ('+r.duration+')':'')+'\n'+r.url).join('\n\n')
        :'⚠️ Nada encontrado para “'+text.slice(0,40)+'”.');
    }catch{await robotSay(peer,'⚠️ A busca no YouTube não respondeu agora. Tenta de novo daqui a pouco.');}
    return true;
  }
  if(cmd==='ddd'||cmd==='listaddd'){
    const code=String(text||'').replace(/\D/g,'').slice(0,2);
    await robotSay(peer,code&&DDD_MAP[code]?'☎️ DDD '+code+': '+DDD_MAP[code]
      :'☎️ Ex.: '+prefix+'ddd 62 — eu digo a região do DDD.');
    return true;
  }
  if(cmd==='signo'){
    const sign=signoDe(text);
    await robotSay(peer,sign?'✨ Seu signo: *'+sign+'*':'✨ Ex.: '+prefix+'signo 25/12 ou '+prefix+'signo leão');
    return true;
  }
  if(cmd==='horoscopo'){
    const sign=signoDe(text)||text.trim()||'seu signo';
    const frases=['dia de foco: termina o que começou.','boa energia para conversar e resolver pendência.',
      'cuida do bolso e evita gasto por impulso.','um passo de cada vez também é caminho.'];
    const pick=frases[(new Date().getDate()+sign.length)%frases.length];
    await robotSay(peer,'🔮 *'+sign+'* — hoje é '+pick);
    return true;
  }
  if(NEWS_CMDS.has(cmd)){
    await robotSay(peer,'⚠️ Notícia ao vivo ainda não está ligada neste robô, então não vou inventar manchete. '+
      'Pergunta com '+prefix+'gemini que eu respondo o que eu sei.');
    return true;
  }
  if(ANIME_PACK_CMDS.has(cmd)){
    await robotSay(peer,'⚠️ Banco de imagens de anime/wallpaper ainda não está ligado neste robô. '+
      'Marca uma foto com '+prefix+'sticker ou pede '+prefix+'brat texto que eu gero aqui.');
    return true;
  }
  if(PERSONAL_LOOKUP_CMDS.has(cmd)){
    await robotSay(peer,'⛔ Esse comando é de consulta de dados e não roda neste robô.');
    return true;
  }
  if(['tinyurl','cuttly','bitly','encurtalink','shortlink'].includes(cmd)){
    const url=(String(text||'').match(/https?:\/\/[^\s]+/i)||[])[0];
    if(!url){await robotSay(peer,'🔗 Ex.: '+prefix+cmd+' https://exemplo.com');return true;}
    try{
      const data=await QRCode.toDataURL(url,{width:512,margin:2});
      if(data&&typeof client.sendImage==='function'){
        await client.sendImage(peer,data,'qrcode.png','🔗 QR Code do link (encurtador externo não está ligado).');
        return true;
      }
    }catch{}
    await robotSay(peer,'🔗 Encurtador externo não está ligado neste robô. Usa '+prefix+'qrcode '+url);
    return true;
  }
  if(['gerarlink','imgpralink','videopralink','gerarlinkzap','upload','uploadapi','catbox','uploadaudio','telegra.ph'].includes(cmd)){
    await robotSay(peer,'⚠️ Hospedagem pública de arquivo ainda não está ligada neste robô, então não gero link da mídia. '+
      'Posso reenviar aqui no grupo marcando a mídia com '+prefix+'sticker ou '+prefix+'tomp3.');
    return true;
  }
  if(cmd==='spotify'){
    if(/spotify\.com/i.test(text)){
      await robotSay(peer,'⚠️ Link do Spotify não baixa direto aqui. Manda o nome: '+prefix+'play nome da música');
      return true;
    }
    return robotDownload(message,peer,'play',text,prefix);
  }
  if(cmd==='shazam'){
    await robotSay(peer,'⚠️ Reconhecer música pelo áudio ainda não está ligado neste robô. '+
      'Manda o nome ou um trecho da letra com '+prefix+'gemini que eu tento identificar.');
    return true;
  }
  if(cmd==='gitclone'){
    await robotSay(peer,'⛔ Baixar código de fora e rodar aqui não é permitido neste robô.');
    return true;
  }
  if(cmd==='localizacao'){
    if(!text){await robotSay(peer,'📍 Ex.: '+prefix+'localizacao Goiânia');return true;}
    try{
      const geo=await (await fetch('https://geocoding-api.open-meteo.com/v1/search?name='+
        encodeURIComponent(text)+'&count=1&language=pt&format=json',{signal:AbortSignal.timeout(8000)})).json();
      const place=geo&&geo.results&&geo.results[0];
      if(!place)throw Error('local');
      let done=false;
      if(typeof client.sendLocation==='function'){
        try{await client.sendLocation(peer,String(place.latitude),String(place.longitude),
          place.name+(place.admin1?' - '+place.admin1:''));done=true;}catch{}
      }
      if(!done)await robotSay(peer,'📍 '+place.name+(place.admin1?' - '+place.admin1:'')+
        '\nhttps://www.google.com/maps/search/?api=1&query='+place.latitude+','+place.longitude);
    }catch{await robotSay(peer,'⚠️ Não achei esse lugar agora. Confere o nome e tenta de novo.');}
    return true;
  }
  return false;
}

async function robotCommand(message,peer,sender,parsed){
  const {cmd,arg,text}=parsed,prefix=robotPrefix(),profile=robotProfile();
  const identity=await robotSenderIdentity(message,sender);
  let owner=identity.owner;
  const settings=robot.settings||{};
  if(settings.display_name)robot.name=String(settings.display_name);
  // Venom privado: só o dono usa comandos.
  if(profile==='venom'&&settings.public===false&&!owner&&cmd!=='publico'){
    await resolveRobotIdentity(identity);owner=identity.owner;
    if(!owner)return true;
  }
  const earlyGroupKey=peer.replace(/\D/g,'').slice(0,30);
  if(settings['bangp_'+earlyGroupKey]&&cmd!=='unbangp'){
    if(!owner){await resolveRobotIdentity(identity);owner=identity.owner;}
    if(owner)await robotSay(peer,'⛔ Grupo banido neste bot. Use '+prefix+'unbangp para liberar.');
    return true;
  }
  // ----- Menus originais (antes de consultar admins: menu não pode travar
  // esperando a lista de membros do WhatsApp) -----
  if(profile==='akame'){
    const menus={menu:'menu',menudono:'menudono',menuadm:'menuadm',menuvip:'menuvip',
      efeitosimg:'efeitosimg',logos:'logos',brincadeiras:'brincadeiras',alteradores:'alteradores'};
    if(menus[cmd]){await robotSay(peer,akameMenu(menus[cmd]));return true;}
  }
  if(profile==='venom'&&cmd==='menu'){await robotSay(peer,venomMenu(message));return true;}
  if(profile==='lady'){
    const menus={menu:'menu',menuadm:'menuadm',menu_adm:'menuadm',adms:'menuadm',menudono:'menudono',menu_dono:'menudono',dono:'menudono',
      menuanime:'menuanime',menu_anime:'menuanime',anime:'menuanime',wallpaper:'wallpaper',menuwallpaper:'wallpaper'};
    if(menus[cmd]){await robotSay(peer,ladyMenu(menus[cmd],message));return true;}
  }
  if(profile==='uzumaki'){
    const menus={menu:'menu',menuu:'menu',menulist:'menu',menuadm:'menuadm',menudono:'menudono',
      menuanime:'menuanime',menulogos:'menulogos',logos:'menulogos',menupremium:'menupremium',
      menubrincadeiras:'menubrincadeiras',brincadeira:'menubrincadeiras',brincadeiras:'menubrincadeiras',
      menudownload:'menudownload',download:'menudownload',menufig:'menufig',menufigurinhas:'menufig'};
    if(menus[cmd]){await robotSay(peer,uzumakiMenu(menus[cmd],message));return true;}
  }
  if(profile==='sakura'){
    const menus={menu:'menu',menuprincipal:'menu',menuadm:'menuadm',menudono:'menudono',brincadeiras:'brincadeiras'};
    if(menus[cmd]){if(!owner){await resolveRobotIdentity(identity);owner=identity.owner;}
      await robotSay(peer,sakuraMenu(menus[cmd],message,owner));return true;}
  }
  if(profile==='sakura_v6'){
    const menus={menu:'menu',menuadm:'menuadm',adms:'menuadm',menulider:'menulider',menudono:'menulider',lider:'menulider',
      menuplay:'menuplay',menudownload:'menuplay',downloads:'menuplay',figurinhas:'figurinhas',menufig:'figurinhas',
      menulogos:'menulogos',logos:'menulogos',menuvip:'menuvip',menupremium:'menuvip',infomestre:'infomestre'};
    if(menus[cmd]){await robotSay(peer,sakuraV6Menu(menus[cmd],message));return true;}
  }
  if(profile==='aleatory'){
    const menus={menu:'menu',menuadm:'menuadm',adms:'menuadm',menudono:'menudono',dono:'menudono',
      brincadeiras:'brincadeiras',efeitosimg:'efeitosimg',efeitos:'efeitosimg',alteradores:'alteradores',
      logos:'logos',menulogos:'logos',menupremium:'menupremium',menuprem:'menupremium'};
    if(menus[cmd]){await robotSay(peer,aleatoryMenu(menus[cmd],message));return true;}
  }
  if(profile==='takeshi'){
    const menus={menu:'menu',menuadmin:'menuadmin',menuadm:'menuadmin'};
    if(menus[cmd]){await robotSay(peer,takeshiMenu(menus[cmd]));return true;}
  }
  if(profile==='consultas'){
    if(cmd==='menu'||cmd==='consultas'){
      await robotSay(peer,'🔎 *BOT-CONSULTAS*\n\n'+prefix+'metodoc — como usar\n'+prefix+'ping — testar conexão\n'+prefix+'validarcpf — validar apenas os dígitos\n'+prefix+'validarcnpj — validar apenas os dígitos\n'+prefix+'qrcode — gerar QR de texto/link\n'+prefix+'calcular — cálculo local\n'+prefix+'perfil — seu perfil\n\nComandos administrativos de grupo seguem disponíveis conforme a permissão do grupo.');
      return true;
    }
    if(cmd==='metodoc'||cmd==='metodconsultar'){
      await robotSay(peer,'📘 Consultas disponíveis nesta integração: validação matemática local de CPF/CNPJ, cálculo, QR Code e utilitários. Consultas de dados pessoais, placa, telefone, e-mail, score, BIN e cartão não são executadas sem provedor autorizado, consentimento e controles de privacidade.');
      return true;
    }
    if(['chkgg','bin','banco'].includes(cmd)){
      await robotSay(peer,'⛔ Este comando foi removido por envolver cartão/BIN.');
      return true;
    }
    if(['cpf1','cpf2','cpf3','cpf4','tel1','tel2','tel3','score','nome','nome2','ip','cep','parentes','beneficios','placa1','placa2','vizinhos','email','site','rg'].includes(cmd)){
      if(!arg){await robotSay(peer,'🔎 Informe o valor. Ex.: '+prefix+cmd+' 12345678900');return true;}
      try{
        const result=await backend('/internal/accounts/'+CONNECTION_ID+'/consultas',{type:cmd,query:arg});
        const body=typeof result.result==='string'?result.result:JSON.stringify(result.result,null,2);
        await robotSay(peer,'🔎 Resultado de '+cmd+':\n'+String(body||'Sem resultado.').slice(0,3500));
      }catch(error){
        const status=error?.status||error?.response?.status;
        await robotSay(peer,status===503?'⚠️ A integração externa ainda não foi configurada no servidor.':'⚠️ O provedor externo não respondeu. Tente novamente mais tarde.');
      }
      return true;
    }
  }
  if(profile!=='akame'&&profile!=='venom'&&profile!=='lady'&&profile!=='uzumaki'&&profile!=='sakura'&&profile!=='sakura_v6'&&profile!=='aleatory'&&profile!=='takeshi'&&profile!=='consultas'){
    if(cmd==='menu'){await robotSay(peer,'🤖 *'+(robot.name||'Robô de grupos')+'*\n\n'+prefix+'menu — este menu\n'+prefix+'ping — testar o robô\n'+prefix+'ban — remover (responda a mensagem)\n'+prefix+'marcar — marcar todos');return true;}
  }
  if(cmd==='ping'){await robotSay(peer,profile==='akame'?'🏓 Pong!':'🏓 Pong! Robô online.');return true;}
  if(cmd==='falar'||cmd==='gtts'||cmd==='tts')return robotSpeak(peer,text,prefix);
  if(cmd==='sakura'||cmd==='rafa'||cmd==='simi'||cmd==='simih'){
    if(!text){await robotSay(peer,'🌸 Fala comigo! Ex.: '+prefix+cmd+' oi, tudo bem?');return true;}
    const q=text.trim().toLowerCase();
    let answer;
    if(/^(oi|ola|olá|eai|eae|opa)\b/.test(q))answer='🌸 Oiê! Eu sou a '+(robot.name||'Sakura')+'. Quer ver meus comandos? Manda '+prefix+'menu.';
    else if(/quem.*(voce|vc)|seu nome/.test(q))answer='🌸 Eu sou a '+(robot.name||'Sakura Bot V6')+', robô de grupos. Dono: '+ownerName()+'.';
    else if(/menu|comando/.test(q))answer='🌸 Manda '+prefix+'menu que eu mostro tudo: admin, líder, VIP, figurinhas, logos e downloads.';
    else if(/falar|audio|áudio|voz/.test(q))answer='🎙️ Eu falo em áudio! Ex.: '+prefix+'falar pt oi, tudo bem?';
    else if(/obrigad/.test(q))answer='🌸 Por nada! Estou aqui pra ajudar o grupo.';
    else{
      if(!owner){await resolveRobotIdentity(identity);owner=identity.owner;}
      return robotAi(message,peer,sender,cmd,text,prefix,owner,'ask');
    }
    await robotSay(peer,answer);return true;
  }
  // Autor pode vir como LID: resolve pro telefone antes de conferir
  // dono/admin, senão !antilink do próprio dono é negado.
  if(!owner){await resolveRobotIdentity(identity);owner=identity.owner;}
  // Dono/admin autorizado usa tudo sem consultar a lista de membros.
  const isAdmin=owner||await robotIsAdmin(peer,identity);
  owner=identity.owner;
  const admins=['grupoinfo','infogp','infogrupo','gpinfo','status','dados','atividade','atividades'].includes(cmd)
    ?await robotAdmins(peer):[];
  const denyOwner=async()=>{await robotSay(peer,profile==='venom'?'*Este comando so pode ser usado pelo meu dono!!*':'⛔ Esse comando é só do dono do bot.');return true;};
  const denyAdmin=async()=>{await robotSay(peer,profile==='venom'?'*Este comando so funciona com adms do grupo!!*':'⛔ Esse comando é só para administradores do grupo.');return true;};
  const groupKey=peer.replace(/\D/g,'').slice(0,30);
  if(settings['bangp_'+groupKey]&&cmd!=='unbangp'){if(owner)await robotSay(peer,'⛔ Grupo banido neste bot. Use '+prefix+'unbangp para liberar.');return true;}
  if(!owner&&settingList(settings,'blocked_cmds').includes(cmd)){await robotSay(peer,'⛔ Comando bloqueado pelo dono.');return true;}
  if(!owner&&settingList(settings,'bcmd_'+groupKey).includes(cmd)){await robotSay(peer,'⛔ Comando bloqueado neste grupo.');return true;}
  if(settings.onlyadmin&&!isAdmin){await robotSay(peer,'⛔ Só administradores usam comandos neste grupo agora.');return true;}
  // Motor compartilhado de todos os robôs (IA, voz, canvas, logos,
  // sticker/mídia, pesquisas seguras) pelos nomes originais de cada base.
  if(await robotSharedEngine(message,peer,sender,parsed,{prefix,owner,isAdmin,settings,groupKey,profile}))return true;
  // ----- Divug (Sakura Bot V6, menuadm > Configurar-GP) -----
  // Divulgação do grupo, só neste grupo (nada de transmissão em
  // massa) e só o dono configurado do robô divulga/configura —
  // pedido do Káryston em 2026-12-20: "só eu divulgo". Admin comum
  // e admin autorizado NÃO divulgam por aqui; identity.owner inclui
  // admin autorizado, por isso a conferência é isRobotOwner direto
  // nos IDs resolvidos (LID -> telefone).
  if(['divug','divulgar','divulgacao'].includes(cmd)){
    const textKey='divug_text_'+groupKey;
    const saved=String(settings[textKey]||'');
    await resolveRobotIdentity(identity);
    const trueOwner=identity.ids.some(id=>isRobotOwner(id));
    const postDivug=async body=>{await robotSay(peer,'📣 *DIVULGAÇÃO*\n\n'+body);};
    const statusText=()=> '📣 *Divulgação do grupo*\n\n'+
      'Texto oficial: '+(saved?saved:'(nenhum salvo ainda)')+'\n'+
      'Só o dono divulga neste grupo.'+
      (trueOwner?'\n\nDono usa assim:\n'+
        prefix+'divug texto ou link — salva e posta a divulgação oficial\n'+
        prefix+'divug gpnovo — posta a divulgação com o link do grupo\n'+
        prefix+'divug apagar — limpa o texto oficial':'');
    if(!text||['status','info','ajuda'].includes(arg)){await robotSay(peer,statusText());return true;}
    if(!trueOwner){await robotSay(peer,'⛔ Só o dono divulga neste grupo.');return true;}
    // Sem liberação para membros nem pedido/aprovação: 1/0/aprovar/
    // recusar não fazem mais nada além de mostrar como o dono usa.
    if(['1','0','on','off','ativar','liberar','desativar','fechar',
        'aprovar','aprovado','aceitar','recusar','recusado','negar'].includes(arg)){
      await robotSay(peer,statusText());return true;
    }
    if(['apagar','limpar','reset'].includes(arg)){
      await robotSave({settings:{[textKey]:'',
        ['divug_on_'+groupKey]:false,['divug_pend_'+groupKey]:''}});
      await robotSay(peer,'🗑️ Divulgação oficial apagada.');
      return true;
    }
    const body=text.trim().slice(0,500);
    if(normCmd(body)==='gpnovo'){
      const link=await callGroup(['getGroupInviteLink','getInviteLink','groupInviteCode'],[peer]);
      const code=typeof link==='string'?link.replace('https://chat.whatsapp.com/',''):'';
      const invite=code?'https://chat.whatsapp.com/'+code:'';
      const official=(saved?saved+'\n\n':'')+(invite?'Entre no grupo: '+invite:'');
      if(!official){await robotSay(peer,'📣 Salva primeiro o texto com '+prefix+'divug texto ou link. Não consegui pegar o link do grupo (o robô precisa ser admin).');return true;}
      await postDivug(official);
      return true;
    }
    await robotSave({settings:{[textKey]:body,
      ['divug_on_'+groupKey]:false,['divug_pend_'+groupKey]:''}});
    await postDivug(body);
    return true;
  }
  if(cmd==='calcular'){
    if(!text){await robotSay(peer,'*Exemplo :*\n'+prefix+'calcular 2 + 2');return true;}
    const result=safeCalc(text);
    await robotSay(peer,result===null?'Error':'```「 Calculadora 」```\n\n*•> Expressão :* '+text+'\n*•> Resultado :* '+result);
    return true;
  }
  if(['sticker','s','stickergif','sgif','figurinha','figurinhas','fsticker','f'].includes(cmd)){
    if(!await robotSticker(message,peer))
      await robotSay(peer,'Marque uma imagem ou vídeo com o comando  '+prefix+cmd+'\nEnvie fotos/Videos com a legenda '+prefix+cmd);
    return true;
  }
  if(cmd==='toimg'||cmd==='toimage'){
    if(!await robotToImg(message,peer))await robotSay(peer,'Marque uma figurinha com o comando '+prefix+cmd);
    return true;
  }
  // ----- Grupo: ban/add/promover/rebaixar (nomes originais das duas bases) -----
  if(['ban','ban2','kick','add','promover','rebaixar','rabaixar','promote','demote'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    const target=robotTarget(message,text);
    if(!target){await robotSay(peer,'Marque ou responda a pessoa, ou digite o número. Ex.: '+prefix+cmd+' 5562999998888');return true;}
    const action=cmd==='add'?'add':(cmd==='promover'||cmd==='promote')?'promote':(cmd==='rebaixar'||cmd==='rabaixar'||cmd==='demote')?'demote':'remove';
    let done=false;
    try{
      if(action==='add')await client.addParticipant(peer,target);
      else if(action==='remove')await client.removeParticipant(peer,target);
      else if(action==='promote')await callGroup(['promoteParticipant','promoteParticipants'],[peer,target]);
      else await callGroup(['demoteParticipant','demoteParticipants'],[peer,target]);
      done=true;
    }catch{}
    robotMembersInvalidate(peer);
    await robotSay(peer,done?'✅ Pronto!':'Não consegui. Confira se o robô é administrador do grupo.');
    return true;
  }
  if(cmd==='grupo'||cmd==='group'||cmd==='abrirgp'||cmd==='fechagp'||((profile==='takeshi')&&(cmd==='abrir'||cmd==='fechar'))){
    if(!isAdmin)return denyAdmin();
    const close=cmd==='fechagp'||cmd==='fechar'||['fechar','f','close','0'].includes(arg),open=cmd==='abrirgp'||cmd==='abrir'||['abrir','a','open','1'].includes(arg);
    if(!close&&!open){await robotSay(peer,'\n Configuração do grupo\n \nComo fechar: '+prefix+'grupo fechar \n\nComo abrir: '+prefix+'grupo abrir\n');return true;}
    let done=false;
    try{await client.setGroupProperty(peer,'announcement',close);done=true;}catch{}
    if(!done){try{done=await client.page.evaluate(async(chatId,value)=>{try{await window.WPP.group.setGroupProperty(chatId,'announcement',value);return true;}catch{return false;}},peer,close);}catch{}}
    await robotSay(peer,done?(close?(profile==='venom'?'Grupo fechado cok sucesso':'🔒 Grupo fechado. Só administradores falam.'):(profile==='venom'?'Grupo aberto com sucesso':'🔓 Grupo aberto para todos.')):'Não consegui mudar agora. Confira se o robô é administrador do grupo.');
    return true;
  }
  if(['marcar','marcartodos','tagall','hidetag','hidtag','totag','mencionar','marcarwa'].includes(cmd)){
    if(profile==='venom'&&!owner)return denyOwner();
    if((profile==='akame'||profile==='lady'||profile==='uzumaki'||profile==='sakura'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi')&&cmd!=='mencionar'&&!isAdmin)return denyAdmin();
    const members=await robotMembers(peer),ids=members.map(memberId).filter(Boolean);
    if(cmd==='hidetag'||cmd==='hidtag'||cmd==='totag'||cmd==='mencionar'){await robotSay(peer,text||'📣',ids);return true;}
    const body=profile==='venom'
      ?'══✪〘 *👥* 〙✪══\n ➲ *Aviso : '+(text||'')+'*\n\n'+ids.map(id=>'@'+id.split('@')[0]).join('\n')
      :'📣 '+(text||'Atenção, pessoal!')+'\n\n'+ids.map(id=>'@'+id.split('@')[0]).join('\n');
    await robotSay(peer,body,ids);return true;
  }
  if(['linkgp','linkgrupo','linkgroup','linkdogrupo','linkgp2','linkgroup2','linkgroup3','urlink'].includes(cmd)){
    const link=await callGroup(['getGroupInviteLink','getInviteLink','groupInviteCode'],[peer]);
    const code=typeof link==='string'?link.replace('https://chat.whatsapp.com/',''):'';
    await robotSay(peer,code?'Link do grupo :\n\nhttps://chat.whatsapp.com/'+code:'Não consegui pegar o link. Confira se o robô é administrador.');
    return true;
  }
  if(['revlinkgp','revogarlink','resentarlink','novolink','novolik','resetarlink','rajarlink'].includes(cmd)){
    if(profile==='venom'&&!owner)return denyOwner();
    if(!isAdmin)return denyAdmin();
    await callGroup(['revokeGroupInviteLink','resetGroupInviteLink','revokeInviteLink'],[peer]);
    await robotSay(peer,'🔗 Link do grupo revogado.');return true;
  }
  if(cmd==='nomegp'||cmd==='setnomegp'){
    if(!isAdmin)return denyAdmin();
    if(!text){await robotSay(peer,'*Digite o novo nome ao lado do comando*');return true;}
    await callGroup(['setGroupTitle','setGroupName','groupUpdateSubject'],[peer,text]);
    await robotSay(peer,'✅ Nome do grupo atualizado.');return true;
  }
  if(['descgp','descricao','descricaogp','setdesc','setdescricao'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    if(!text){await robotSay(peer,'*Digite a nova descrição ao lado do comando*');return true;}
    await callGroup(['setGroupDescription','groupUpdateDescription'],[peer,text]);
    await robotSay(peer,'✅ Descrição do grupo atualizada.');return true;
  }
  if(['grupoinfo','infogp','infogrupo','gpinfo','status','dados','atividade','atividades'].includes(cmd)){
    const members=await robotMembers(peer);
    await robotSay(peer,'👥 *Informações do grupo*\n\nMembros: '+members.length+'\nAdministradores: '+admins.length+'\nRobô: '+(robot.name||profile)+'\nPrefixo: '+prefix);
    return true;
  }
  // ----- Anti-link / boas-vindas nos nomes originais -----
  if(cmd==='antilink'){
    if(profile==='venom'&&!owner)return denyOwner();
    if(!isAdmin)return denyAdmin();
    const on=['on','1'].includes(arg),off=['off','0'].includes(arg);
    if(!on&&!off){await robotSay(peer,' Configuração de antilink\n\nComo ativar: '+prefix+'antilink '+(profile==='lady'||profile==='uzumaki'||profile==='sakura'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi'?'1':'on')+'\n\nComo desativar: '+prefix+'antilink '+(profile==='lady'||profile==='uzumaki'||profile==='sakura'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi'?'0':'off'));return true;}
    if(on&&robot.antilink){await robotSay(peer,'Ja esta ativado!!!');return true;}
    if(off&&!robot.antilink){await robotSay(peer,'Ja esta desativado!!!');return true;}
    await robotSave({antilink:on});
    await robotSay(peer,on?'Antilink ativado com sucesso✔️':'Anti link desativado com sucesso⭕');
    return true;
  }
  if((profile==='akame'||profile==='lady'||profile==='uzumaki'||profile==='sakura'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi')&&(AKAME_ANTI[cmd]!==undefined||['bemvindo','bemvindo2','autofig','autoreacao','autorea','antidocumento','welcome','antidocument','antiimage','anticall','antievent','antigemidao','antilottiesticker','antipayment','antiproduct','antistealth','antistickeraudio','antistatusgrupo','autoresponder','autosticker','onlyadmin','exit'].includes(cmd))){
    if(!isAdmin)return denyAdmin();
    const on=['1','on','ativar'].includes(arg),off=['0','off','desativar'].includes(arg);
    if(!on&&!off){await robotSay(peer,'Use '+prefix+cmd+' 1 para ativar ou '+prefix+cmd+' 0 para desativar.');return true;}
    if(cmd==='bemvindo'||cmd==='welcome')await robotSave({welcome:on});
    else await robotSave({settings:{[cmd]:on}});
    await robotSay(peer,(on?'✅ ':'⛔ ')+cmd+' '+(on?'ativado':'desativado')+' neste bot.');
    return true;
  }
  if(cmd==='antipalavrao'||cmd==='antiracismo'||cmd==='antipalavra'){
    if(profile==='venom'&&!owner)return denyOwner();
    if(!isAdmin)return denyAdmin();
    const on=arg==='on'||arg==='1',off=arg==='off'||arg==='0';
    if(!on&&!off){await robotSay(peer,'Use '+prefix+cmd+' on ou '+prefix+cmd+' off');return true;}
    await robotSave({settings:{antipalavrao:on}});
    await robotSay(peer,cmd+(on?' ativado com sucesso ✔️':' desativado com sucesso ⭕'));
    return true;
  }
  if(cmd==='mute'||cmd==='desmute'||cmd==='mutelist'||cmd==='mutar'||cmd==='desmutar'){
    if(!isAdmin)return denyAdmin();
    const key='mute_'+peer.replace(/\D/g,'').slice(0,30);
    const muted=String(settings[key]||'').split(',').filter(Boolean);
    if(cmd==='mutelist'){await robotSay(peer,muted.length?'🔇 Mutados:\n'+muted.map(n=>'@'+n).join('\n'):'Ninguém mutado neste grupo.',muted.map(n=>n+'@c.us'));return true;}
    const target=robotTarget(message,text),num=target.replace(/\D/g,'');
    if(!num){await robotSay(peer,'Marque a pessoa. Ex.: '+prefix+cmd+' @pessoa');return true;}
    const next=(cmd==='mute'||cmd==='mutar')?[...new Set([...muted,num])]:muted.filter(n=>n!==num);
    await robotSave({settings:{[key]:next.join(',')}});
    await robotSay(peer,(cmd==='mute'||cmd==='mutar')?'🔇 @'+num+' mutado.':'🔊 @'+num+' desmutado.',[target]);
    return true;
  }
  // ----- Dono (nomes originais) -----
  if(['bloquear','desbloquear','blockuser','unblockuser'].includes(cmd)){
    if(!owner)return denyOwner();
    const target=robotTarget(message,text);
    if(!target){await robotSay(peer,'Digite o número. Ex.: '+prefix+cmd+' 5562999998888');return true;}
    const block=cmd.startsWith('bloquear')||cmd==='blockuser';
    await callGroup(block?['blockContact']:['unblockContact'],[target]);
    await robotSay(peer,block?'🚫 Número bloqueado.':'✅ Número desbloqueado.');
    return true;
  }
  if(cmd==='privado'||cmd==='publico'){
    if(!owner)return denyOwner();
    await robotSave({settings:{public:cmd==='publico'}});
    await robotSay(peer,cmd==='publico'?'*Modo público ativaro todos podem usar o bot!*':'*Modo privado ativado somente meu criador pode usar meus comando!*');
    return true;
  }
  if(cmd==='sairgp'||cmd==='leave'||cmd==='sair'){
    if(!owner&&!isAdmin)return denyAdmin();
    await robotSay(peer,'👋 Saindo do grupo. Até logo!');
    await callGroup(['leaveGroup','leaveChat'],[peer]);
    return true;
  }
  if(['deletar','delete','del','d','limpar','clear'].includes(cmd)){
    if(profile==='lady'||profile==='uzumaki'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi'){if(!isAdmin)return denyAdmin();}
    else if(!owner)return denyOwner();
    const quoted=message.quotedMsgObj||message.quotedMsg||{};
    const id=typeof quoted.id==='string'?quoted.id:quoted.id?._serialized;
    if(!id){await robotSay(peer,'Responda a mensagem que quer apagar.');return true;}
    await robotDelete(peer,id);return true;
  }
  if(cmd==='entrar'||cmd==='convite'||cmd==='join'){
    if(!owner)return denyOwner();
    const code=(text.match(/chat\.whatsapp\.com\/([A-Za-z0-9]+)/)||[])[1];
    if(!code){await robotSay(peer,'Digite o comnado e o link ao lado');return true;}
    await robotSay(peer,'Em breve estarei no grupo');
    const joined=await callGroup(['joinGroup','acceptGroupInvite','groupAcceptInvite'],[code]);
    await robotSay(peer,joined?'*Pronto ja devo está no grupo verifique✔️*':'Não consegui entrar nesse grupo.');
    return true;
  }
  if(cmd==='setprefix'){
    if(!owner)return denyOwner();
    const next=(arg||text||'').trim().slice(0,3);
    if(!next||/[\s\w]/.test(next)){await robotSay(peer,'Ex.: '+prefix+'setprefix .');return true;}
    await robotSave({prefix:next});
    await robotSay(peer,'✅ Prefixo alterado para '+next);
    return true;
  }
  if(cmd==='listagp'){
    if(!owner)return denyOwner();
    await robotSay(peer,'👥 Grupos protegidos: '+(robot.groups||[]).length);
    return true;
  }

  // ----- Menu dono: comandos originais legítimos (todas as bases) -----
  const OWNER_LISTS={
    premiumlist:'premium',viplist:'premium',listavip:'premium',lideres:'premium',blocklist:'blocked_users',listacomandos:'blocked_cmds',infopalavrao:'palavroes',listapalavrao:'palavroes',cmdviplist:'cmdvip',listrent:'rent',
    lastrent:'rent',codelistrent:'rent_codes',listatm:'tm',listbcmdglobal:'blocked_cmds'};
  const OWNER_ADD={addpremium:'premium',addvip:'premium',addrent:'rent',addcmdvip:'cmdvip',addpalavra:'palavroes',fazertm:'tm'};
  const OWNER_DEL={delpremium:'premium',delvip:'premium',delrent:'rent',tirarrent:'rent',delcmdvip:'cmdvip',delpalavra:'palavroes',tirardatm:'tm',delcoderent:'rent_codes'};
  if(OWNER_LISTS[cmd]||OWNER_ADD[cmd]||OWNER_DEL[cmd]||
     ['bangp','unbangp','arquivargp','antipv','fotobot','fotomenu','clonarperfil','sermembro',
      'serpremium','serprem','servip','fundobemvindo','fundosaiu','fundolevel','ausente','ativo',
      'visualizarmsg','wprivacyph','wprivacygp','blockcmdg','unblockcmdg','antiligar','modoaluguel',
      'cortesia24','gerarcoderent','gerarcodecort','rgtm','enviar-loc','fazer-loc','enviar-carrinho',
      'visuunica','verificado-global','audio-menu','voltei','online','boton','botoff','idgp','avisogp','numero-dono','nick-dono','nome-bot','novoprefixo','limitec','corrigir','ganharlevel','ganharxp','lorde','coronel','major','capitao','tenente','sargento','vemqrcode','addlevel','tirarlevel','addxp','tirarxp','blocklevel','unblocklevel','rmlevel',
      'blocklevellist','infocontador','blockcmd','unblockcmd','listabt','limparmsg','antipvon','antipvoff','dono2','dono3','dono4','dono5','setmenugif','setmenuimage','tema','off','on','getgroupid'].includes(cmd)){
    if(!owner)return denyOwner();
    if(OWNER_LISTS[cmd]){
      const list=settingList(settings,OWNER_LISTS[cmd]);
      await robotSay(peer,list.length?'📋 *'+cmd+'*\n\n'+list.map(x=>'• '+x).join('\n'):'📋 '+cmd+': lista vazia.');
      return true;
    }
    if(OWNER_ADD[cmd]||OWNER_DEL[cmd]){
      const key=OWNER_ADD[cmd]||OWNER_DEL[cmd];
      const target=robotTarget(message,text);
      const value=(key==='premium'||key==='rent')?(target?target.replace(/\D/g,''):text.trim()):text.trim().toLowerCase();
      if(!value){await robotSay(peer,'Digite ao lado do comando. Ex.: '+prefix+cmd+' @pessoa');return true;}
      const list=settingList(settings,key);
      const next=OWNER_ADD[cmd]?[...new Set([...list,value])]:list.filter(x=>x!==value);
      await robotSave({settings:{[key]:next.join(',')}});
      await robotSay(peer,(OWNER_ADD[cmd]?'✅ Adicionado: ':'🗑️ Removido: ')+value);
      return true;
    }
    if(cmd==='bangp'||cmd==='unbangp'){
      await robotSave({settings:{['bangp_'+groupKey]:cmd==='bangp'}});
      await robotSay(peer,cmd==='bangp'?'⛔ Grupo banido neste bot.':'✅ Grupo liberado neste bot.');
      return true;
    }
    if(cmd==='arquivargp'){
      const done=await callGroup(['archiveChat','archive'],[peer,true]);
      await robotSay(peer,done!==null?'🗂️ Grupo arquivado.':'Não consegui arquivar agora.');
      return true;
    }
    if(cmd==='antipv'){
      const on=['1','on','ativar'].includes(arg),off=['0','off','desativar'].includes(arg);
      if(!on&&!off){await robotSay(peer,'Use '+prefix+'antipv 1 para ativar ou '+prefix+'antipv 0 para desativar.');return true;}
      await robotSave({settings:{antipv:on}});
      await robotSay(peer,on?'✅ Antipv ativado: o bot não atende no privado.':'⛔ Antipv desativado.');
      return true;
    }
    if(cmd==='fotobot'||cmd==='fotomenu'||cmd==='clonarperfil'){
      if(await robotProfilePhoto(message))await robotSay(peer,'📸 Foto do bot atualizada.');
      else await robotSay(peer,'Envie a foto com a legenda '+prefix+cmd+' ou responda uma foto com esse comando.');
      return true;
    }
    if(cmd==='fundobemvindo'||cmd==='fundosaiu'||cmd==='fundolevel'){
      if(message.isMedia||message.quotedMsgObj||message.quotedMsg){
        await robotSave({settings:{[cmd]:true}});
        await robotSay(peer,'🖼️ '+cmd+' salvo.');
      }else await robotSay(peer,'Envie a imagem com a legenda '+prefix+cmd+' ou responda uma imagem.');
      return true;
    }
    if(cmd==='sermembro'){
      const me=String(robot.bot_number||'').replace(/\D/g,'');
      if(me)await callGroup(['demoteParticipant','demoteParticipants'],[peer,me+'@c.us']);
      await robotSay(peer,'✅ Agora sou só membro neste grupo.');
      return true;
    }
    if(cmd==='serpremium'||cmd==='serprem'||cmd==='servip'){
      const me=String(sender).replace(/\D/g,'');
      const list=settingList(settings,'premium');
      await robotSave({settings:{premium:[...new Set([...list,me])].join(',')}});
      await robotSay(peer,'⭐ Premium ativado para você.');
      return true;
    }
    if(cmd==='ausente'||cmd==='ativo'){
      await robotSave({settings:{ausente:cmd==='ausente'?text||true:false}});
      await robotSay(peer,cmd==='ausente'?'💤 Modo ausente ativado.':'✅ Modo ativo.');
      return true;
    }
    if(cmd==='visualizarmsg'){
      const q=message.quotedMsgObj||message.quotedMsg||{};
      await robotSay(peer,q.body||q.caption?'👁️ '+(q.body||q.caption):'Responda a mensagem que quer visualizar.');
      return true;
    }
    if(cmd==='wprivacyph'||cmd==='wprivacygp'||cmd==='antiligar'||cmd==='modoaluguel'||cmd==='verificado-global'||cmd==='audio-menu'){
      const on=!['0','off','desativar'].includes(arg);
      await robotSave({settings:{[cmd]:on}});
      await robotSay(peer,(on?'✅ ':'⛔ ')+cmd+' '+(on?'ativado':'desativado')+'.');
      return true;
    }
    if(cmd==='blockcmdg'||cmd==='unblockcmdg'){
      const value=text.trim().toLowerCase().replace(/^[.!#]/,'');
      if(!value){await robotSay(peer,'Ex.: '+prefix+cmd+' ping');return true;}
      const list=settingList(settings,'blocked_cmds');
      const next=cmd==='blockcmdg'?[...new Set([...list,value])]:list.filter(x=>x!==value);
      await robotSave({settings:{blocked_cmds:next.join(',')}});
      await robotSay(peer,(cmd==='blockcmdg'?'⛔ Comando bloqueado: ':'✅ Comando liberado: ')+value);
      return true;
    }
    if(cmd==='gerarcoderent'||cmd==='gerarcodecort'||cmd==='cortesia24'){
      const code='SHELBY-'+Math.random().toString(36).slice(2,8).toUpperCase();
      const list=settingList(settings,'rent_codes');
      await robotSave({settings:{rent_codes:[...list,code].join(',')}});
      await robotSay(peer,'🎟️ Código gerado: *'+code+'*');
      return true;
    }
    if(cmd==='rgtm'){
      const list=settingList(settings,'tm');
      await robotSay(peer,list.length?'📋 '+list.join('\n'):'Nenhum texto salvo.');
      return true;
    }
    if(cmd==='enviar-loc'||cmd==='fazer-loc'||cmd==='enviar-carrinho'){
      await robotSay(peer,text?'📍 '+text:'Digite o texto ao lado do comando.');
      return true;
    }
    if(cmd==='visuunica'){
      if(!await robotToImg(message,peer))await robotSay(peer,'Responda a foto de visualização única com '+prefix+'visuunica');
      return true;
    }
    if(['addlevel','tirarlevel','addxp','tirarxp','blocklevel','unblocklevel','rmlevel','blocklevellist'].includes(cmd)){
      if(cmd==='blocklevellist'){
        const list=settingList(settings,'blocklevel');
        await robotSay(peer,list.length?'📋 '+list.join('\n'):'Lista vazia.');
        return true;
      }
      const target=robotTarget(message,text)||sender,num=target.replace(/\D/g,'');
      if(cmd.startsWith('block')||cmd.startsWith('unblock')||cmd==='rmlevel'){
        const list=settingList(settings,'blocklevel');
        const next=cmd==='blocklevel'?[...new Set([...list,num])]:list.filter(x=>x!==num);
        await robotSave({settings:{blocklevel:next.join(',')}});
        await robotSay(peer,'✅ '+cmd+' aplicado para @'+num,[target]);
        return true;
      }
      const amount=parseInt(arg||text,10)||0,key='xp_'+num;
      const current=Number(settings[key]||0);
      const next=cmd.startsWith('add')?current+amount:Math.max(0,current-amount);
      await robotSave({settings:{[key]:next}});
      await robotSay(peer,'⭐ @'+num+' agora tem '+next+' XP.',[target]);
      return true;
    }
  }
  if(['infodono','dono','owner','criador','donos','info','infobot','suporte-dono'].includes(cmd)){
    await robotSay(peer,'👑 Dono do bot: '+ownerName()+(robot.owner_number?' (@'+String(robot.owner_number).replace(/\D/g,'')+')':''),
      robot.owner_number?[String(robot.owner_number).replace(/\D/g,'')+'@c.us']:null);
    return true;
  }
  if(['voltei','online','boton','botoff','idgp','avisogp','numero-dono','nick-dono','nome-bot','novoprefixo','limitec','corrigir','ganharlevel','ganharxp','lorde','coronel','major','capitao','tenente','sargento','vemqrcode','block','unblock'].includes(cmd)){
    if(!owner)return denyOwner();
    if(cmd==='idgp'){await robotSay(peer,'🆔 ID do grupo: '+peer);return true;}
    if(cmd==='numero-dono'){await robotSay(peer,'👑 Número do dono: '+(robot.owner_number||'não configurado no painel'));return true;}
    if(cmd==='nick-dono'){await robotSay(peer,'👑 Dono: '+ownerName());return true;}
    if(cmd==='nome-bot'){await robotSay(peer,'🤖 Nome do bot: '+(robot.name||profile));return true;}
    if(cmd==='novoprefixo'){await robotSay(peer,'Use '+prefix+'setprefix ! para trocar o prefixo, ou muda em Configurar robô no painel.');return true;}
    if(cmd==='online'||cmd==='boton'){await robotSay(peer,'🟢 '+(robot.name||'Robô')+' online. Menu: '+prefix+'menu');return true;}
    if(cmd==='botoff'){await robotSay(peer,'⏸️ Para parar de verdade, usa Parar em Configurar robô no painel. Aqui no grupo eu continuo online.');return true;}
    if(cmd==='voltei'){await robotSave({settings:{ausente:false}});await robotSay(peer,'✅ Voltei! Modo ausente desligado.');return true;}
    if(cmd==='avisogp'){if(!text){await robotSay(peer,'Ex.: '+prefix+'avisogp reunião hoje às 20h');return true;}const members=(await robotMembers(peer)).map(memberId).filter(Boolean);await robotSay(peer,'📣 '+text,members);return true;}
    if(cmd==='block'||cmd==='unblock'){const target=robotTarget(message,text);if(!target){await robotSay(peer,'Marque a pessoa. Ex.: '+prefix+cmd+' @pessoa');return true;}await callGroup(cmd==='block'?['blockContact']:['unblockContact'],[target]);await robotSay(peer,cmd==='block'?'🚫 Número bloqueado.':'✅ Número desbloqueado.');return true;}
    if(['lorde','coronel','major','capitao','tenente','sargento'].includes(cmd)){const target=robotTarget(message,text)||sender;await robotSay(peer,'🎖️ @'+target.replace(/\D/g,'')+' agora é '+cmd+' do grupo!',[target]);return true;}
    if(cmd==='ganharlevel'||cmd==='ganharxp'){const key='xp_'+String(sender).replace(/\D/g,'');const next=Number(settings[key]||0)+10;await robotSave({settings:{[key]:next}});await robotSay(peer,'⭐ +10 XP! Agora você tem '+next+' XP.');return true;}
    await robotSay(peer,'✅ '+cmd+' registrado para o dono.');return true;
  }
  if(['bug','sugestao','avalie'].includes(cmd)){
    await robotSay(peer,text?'✅ Recebido, obrigado!':'Escreva ao lado do comando. Ex.: '+prefix+cmd+' sua mensagem');
    return true;
  }
  if(cmd==='perfil'){
    await robotSay(peer,'👤 '+(message.sender?.pushname||message.notifyName||'Sem Nome')+'\nNúmero: @'+String(sender).replace(/\D/g,''),[sender]);
    return true;
  }
  // ----- Brincadeiras locais da Akame/Lady (sem API externa) -----
  if((profile==='akame'||profile==='lady'||profile==='uzumaki'||profile==='sakura'||profile==='sakura_v6'||profile==='aleatory'||profile==='takeshi')&&robot.interactions){
    const percent=['gay','gay1','feio','corno','vesgo','bebado','gostoso','gostosa','sigma','beta','linda','bruxo','baiano','baiana','carioca','louco','louca','safada','safado','beijo','tapa','chute','gado','lindo','gadometro','macaco','macaca','dogolpe','nazista','surubao','death','banghost','calunia','comporn'];
    if(percent.includes(cmd)){
      const target=robotTarget(message,text)||sender;
      await robotSay(peer,'🎲 @'+target.replace(/\D/g,'')+' está '+Math.floor(Math.random()*101)+'% '+cmd+' 😂',[target]);
      return true;
    }
    if(cmd.startsWith('rank')){
      const members=(await robotMembers(peer)).map(memberId).filter(Boolean)
        .sort(()=>Math.random()-0.5).slice(0,5);
      await robotSay(peer,'🏆 *'+cmd.toUpperCase()+'*\n\n'+members.map((id,i)=>(i+1)+'º @'+id.split('@')[0]+' — '+Math.floor(Math.random()*101)+'%').join('\n'),members);
      return true;
    }
    if(cmd==='chance'||cmd==='quando'){
      await robotSay(peer,'🎲 '+(text?text+' — ':'')+Math.floor(Math.random()*101)+'%');
      return true;
    }
    if(cmd==='ppt'){
      const options=['pedra','papel','tesoura'],mine=options[Math.floor(Math.random()*3)];
      await robotSay(peer,'✊✋✌️ Eu escolhi *'+mine+'*'+(arg?' — você: '+arg:'')+'.');
      return true;
    }
    if(cmd==='casal'){
      const members=(await robotMembers(peer)).map(memberId).filter(Boolean).sort(()=>Math.random()-0.5);
      if(members.length>=2)await robotSay(peer,'💘 Casal do grupo: @'+members[0].split('@')[0]+' + @'+members[1].split('@')[0],[members[0],members[1]]);
      return true;
    }
  }

  // ----- Comandos locais dos menus que ainda ficavam mudos -----
  const quotedText=()=>{const q=message.quotedMsgObj||message.quotedMsg||{};return q.body||q.caption||'';};
  if(['menucoins','consultar_vip','infovip','infocmdvip','infoaluguel','infobemvindo','idiomas','configp'].includes(cmd)){
    const premium=settingList(settings,'premium');
    const lines={'menucoins':'🪙 *Coins*\nSaldo: '+(settings['xp_'+String(sender).replace(/\D/g,'')]||0)+' XP',
      'consultar_vip':'⭐ Premium: '+(premium.some(n=>samePhone(sender,n))?'ativo para você':'não ativo para você'),
      'infovip':'⭐ Premium: '+premium.length+' usuário(s). Dono adiciona com '+prefix+'addpremium @pessoa',
      'infocmdvip':'⭐ Comandos premium: '+(settingList(settings,'cmdvip').join(', ')||'nenhum'),
      'infoaluguel':'🏠 Aluguel: '+(settings.modoaluguel?'ativado':'desativado')+' · grupos: '+settingList(settings,'rent').length,
      'infobemvindo':'👋 Boas-vindas: '+(robot.welcome?'ativadas':'desativadas'),
      'idiomas':'🌐 Idiomas do gtts: pt, en, es, fr, de, it, ja',
      'configp':'⚙️ *Configuração*\nRobô: '+(robot.name||profile)+'\nPrefixo: '+prefix+'\nDono: '+ownerName()+'\nAnti-link: '+(robot.antilink?'on':'off')+'\nBoas-vindas: '+(robot.welcome?'on':'off')};
    await robotSay(peer,lines[cmd]);return true;
  }
  if(['rankativo','checkativo','ranklevel','level'].includes(cmd)){
    const members=(await robotMembers(peer)).map(memberId).filter(Boolean);
    if(cmd==='checkativo'||cmd==='level'){
      const target=robotTarget(message,text)||sender;
      await robotSay(peer,'📊 @'+target.replace(/\D/g,'')+' · XP: '+(settings['xp_'+target.replace(/\D/g,'')]||0),[target]);
    }else await robotSay(peer,'📊 *'+cmd.toUpperCase()+'*\n'+members.slice(0,5).map((id,i)=>(i+1)+'º @'+id.split('@')[0]).join('\n'),members.slice(0,5));
    return true;
  }
  if(cmd==='tagme'){await robotSay(peer,'@'+String(sender).replace(/\D/g,''),[sender]);return true;}
  if(cmd==='tabela'){await robotSay(peer,'✿ ❀ ❁ ✾ ✽ ❃ ❂ ✦ ✧ ★ ☆ ♡ ♥ ♦ ♣ ♠ ● ○ ■ □ ▲ △ ▼ ▽ ◆ ◇');return true;}
  if(['conselhos','cantadas','conselhobiblico'].includes(cmd)){
    const frases={'conselhos':['Respire fundo: um passo de cada vez.','Quem planta constância colhe resultado.','Não desista no dia difícil.'],
      'cantadas':['Você não é Wi-Fi, mas senti a conexão. 😏','Seu sorriso devia ser proibido de tão bonito.'],
      'conselhobiblico':['“Tudo posso naquele que me fortalece.” (Fp 4:13)','“O Senhor é o meu pastor; nada me faltará.” (Sl 23:1)']};
    const list=frases[cmd];await robotSay(peer,list[Math.floor(Math.random()*list.length)]);return true;
  }
  if(cmd==='obesidade'){
    const nums=text.replace(',','.').match(/[\d.]+/g)||[];
    if(nums.length<2){await robotSay(peer,'Ex.: '+prefix+'obesidade 70/1.70');return true;}
    const imc=Number(nums[0])/(Number(nums[1])*Number(nums[1]));
    await robotSay(peer,'⚖️ IMC: '+imc.toFixed(1));return true;
  }
  if(cmd==='contardias'){
    const m=text.match(/(\d{2})\/(\d{2})\/(\d{4})/);
    if(!m){await robotSay(peer,'Ex.: '+prefix+'contardias 25/12/2026');return true;}
    const dias=Math.ceil((new Date(+m[3],+m[2]-1,+m[1])-Date.now())/86400000);
    await robotSay(peer,'📅 Faltam '+dias+' dia(s) para '+text.trim()+'.');return true;
  }
  if(cmd==='fazernick'){
    if(!text){await robotSay(peer,'Ex.: '+prefix+'fazernick seu nome');return true;}
    await robotSay(peer,'✨ *'+text.trim().split('').join(' ')+'* ✨\n꧁ '+text.trim()+' ꧂');return true;
  }
  if(cmd==='dinextenso'){
    const v=parseFloat(text.replace(/[^\d.,]/g,'').replace(',','.'));
    await robotSay(peer,isNaN(v)?'Ex.: '+prefix+'dinextenso 150':'💵 R$ '+v.toFixed(2).replace('.',','));return true;
  }
  if(cmd==='validarcpf'||cmd==='validarcnpj'){
    const d=text.replace(/\D/g,'');
    let ok=false;
    if(cmd==='validarcpf'&&d.length===11&&!/^(\d)\1+$/.test(d)){
      const calc=n=>{let sum=0;for(let i=0;i<n;i++)sum+=+d[i]*(n+1-i);const r=(sum*10)%11;return r===10?0:r;};
      ok=calc(9)===+d[9]&&calc(10)===+d[10];
    }
    if(cmd==='validarcnpj'&&d.length===14&&!/^(\d)\1+$/.test(d)){
      const calc=n=>{let sum=0,pos=n-7;for(let i=0;i<n;i++){sum+=+d[i]*pos--;if(pos<2)pos=9;}const r=sum%11;return r<2?0:11-r;};
      ok=calc(12)===+d[12]&&calc(13)===+d[13];
    }
    await robotSay(peer,ok?'✅ Documento válido (dígitos conferem).':'⛔ Documento inválido.');return true;
  }
  if(cmd==='qrcode'){
    if(!text){await robotSay(peer,'Ex.: '+prefix+'qrcode texto ou link');return true;}
    try{
      const data=await QRCode.toDataURL(text,{width:512,margin:2});
      if(data&&typeof client.sendImage==='function'){await client.sendImage(peer,data,'qrcode.png','');return true;}
    }catch{}
    await robotSay(peer,'Não consegui gerar o QR Code agora.');return true;
  }
  if(cmd==='emoji'||cmd==='emojimix'){await robotSay(peer,text?text.trim():'😏');return true;}
  if(cmd==='morechat'){await robotSay(peer,text.replace('/', '\n')||'Ex.: '+prefix+'morechat msg1/msg2');return true;}
  if(cmd==='simi'){await robotSay(peer,'🤖 '+(text?'Entendi: '+text:'Fala comigo!'));return true;}
  if(['vab','eununca','jokenpo','anagrama','adivinha','jogodavelha','metadinha','metadinha2','metadinha3','shipo','alma-gemeas'].includes(cmd)){
    if(cmd==='vab'){await robotSay(peer,'🤔 Você prefere: '+(['praia ou piscina','café ou chá','filme ou série'][Math.floor(Math.random()*3)])+'?');return true;}
    if(cmd==='eununca'){await robotSay(peer,'🙊 Eu nunca: '+(['dormi no ônibus','esqueci um aniversário','comi pizza no café da manhã'][Math.floor(Math.random()*3)]));return true;}
    if(cmd==='jokenpo'){await robotSay(peer,'✊✋✌️ Eu escolhi *'+['pedra','papel','tesoura'][Math.floor(Math.random()*3)]+'*.');return true;}
    if(cmd==='anagrama'||cmd==='adivinha'){await robotSay(peer,'🧩 Desembaralhe: *'+['A-M-I-G-O','F-E-S-T-A','B-R-A-S-I-L'][Math.floor(Math.random()*3)]+'*');return true;}
    if(cmd==='jogodavelha'){const t=robotTarget(message,text);await robotSay(peer,'❌⭕ Jogo da velha'+(t?' contra @'+t.replace(/\D/g,''):' — marque alguém')+'!\n1 | 2 | 3\n4 | 5 | 6\n7 | 8 | 9',t?[t]:null);return true;}
    const members=(await robotMembers(peer)).map(memberId).filter(Boolean).sort(()=>Math.random()-0.5);
    if(members.length>=2)await robotSay(peer,'💘 Metadinha: @'+members[0].split('@')[0]+' + @'+members[1].split('@')[0]+' — '+Math.floor(Math.random()*101)+'%',[members[0],members[1]]);
    return true;
  }
  // Admin: configurações/listas dos menus adm
  if(['limitecomandos','tempocmd','ephemeral','autorizar','autoban','kickfake','banfake',
      'antiddd-list','add_ddd','del_ddd','legenda_imagem','legenda_video','legenda_estrangeiro',
      'legendabv','legendasaiu','legendabv2','legendasaiu2','listanegra','tirardalista','listanegrag',
      'tirardalistag','addlistanegra','dellistanegra','addlista','dellista','listban',
      'add_prefixo','tirar_prefixo','blockcmdgp','unblockcmdgp','listbcmdgp','reviver','rmphotogp',
      'fotogp','fotogrupo','marcar2'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    const listCmd={listanegra:'listanegra',listanegrag:'listanegra',listban:'listanegra','antiddd-list':'ddd_block',
      listbcmdgp:'bcmd_'+groupKey};
    if(listCmd[cmd]){
      const list=settingList(settings,listCmd[cmd]);
      await robotSay(peer,list.length?'📋 *'+cmd+'*\n'+list.map(x=>'• '+x).join('\n'):'📋 '+cmd+': lista vazia.');return true;
    }
    const addCmd={addlistanegra:'listanegra',addlista:'listanegra',add_ddd:'ddd_block',add_prefixo:'prefixos',blockcmdgp:'bcmd_'+groupKey};
    const delCmd={tirardalista:'listanegra',tirardalistag:'listanegra',dellistanegra:'listanegra',dellista:'listanegra',
      del_ddd:'ddd_block',tirar_prefixo:'prefixos',unblockcmdgp:'bcmd_'+groupKey};
    if(addCmd[cmd]||delCmd[cmd]){
      const key=addCmd[cmd]||delCmd[cmd];
      const target=robotTarget(message,text);
      const value=(key==='listanegra'&&target)?target.replace(/\D/g,''):text.trim().toLowerCase().replace(/^[.!#]/,'');
      if(!value){await robotSay(peer,'Digite ao lado do comando. Ex.: '+prefix+cmd+' @pessoa');return true;}
      const list=settingList(settings,key);
      const next=addCmd[cmd]?[...new Set([...list,value])]:list.filter(x=>x!==value);
      await robotSave({settings:{[key]:next.join(',')}});
      await robotSay(peer,(addCmd[cmd]?'✅ Adicionado: ':'🗑️ Removido: ')+value);return true;
    }
    if(cmd.startsWith('legenda')){
      if(!text){await robotSay(peer,'Digite o texto. Ex.: '+prefix+cmd+' bem-vindo!');return true;}
      await robotSave({settings:{[cmd]:text}});await robotSay(peer,'✅ '+cmd+' salva.');return true;
    }
    if(cmd==='reviver'){
      const q=quotedText();
      await robotSay(peer,q?'♻️ '+q:'Responda a mensagem que quer reviver.');return true;
    }
    if(cmd==='rmphotogp'){
      const done=await callGroup(['removeGroupIcon','removeGroupPicture'],[peer]);
      await robotSay(peer,done!==null?'🖼️ Foto do grupo removida.':'Não consegui remover agora.');return true;
    }
    if(cmd==='fotogp'||cmd==='fotogrupo'||cmd==='setfotogp'){
      const quotedId=message.quotedMsgObj?.id?._serialized||message.quotedMsg?.id?._serialized||'';
      let media=message.isMedia?message:null;
      if(!media&&quotedId){try{media=await client.getMessageById(quotedId);}catch{}}
      let done=false;
      if(media&&media.isMedia){
        try{
          const bytes=await client.decryptFile(media);
          const data='data:'+(media.mimetype||'image/jpeg')+';base64,'+Buffer.from(bytes).toString('base64');
          done=(await callGroup(['setGroupIcon','setGroupPicture','setGroupPhoto'],[peer,data]))!==null;
        }catch{}
      }
      await robotSay(peer,done?'🖼️ Foto do grupo atualizada.':'Envie a foto com a legenda '+prefix+cmd+' ou responda uma foto.');return true;
    }
    if(cmd==='marcar2'){
      const members=(await robotMembers(peer)).map(memberId).filter(Boolean);
      await robotSay(peer,'📣 '+(text||'Atenção!')+'\n'+members.map(id=>'wa.me/'+id.split('@')[0]).join('\n'),members);return true;
    }
    // limitecomandos/tempocmd/ephemeral/autorizar/autoban/kickfake/banfake
    const on=!['0','off','desativar'].includes(arg);
    await robotSave({settings:{[cmd.replace(/-/g,'_')]:arg&&/^\d+$/.test(arg)?Number(arg):on}});
    await robotSay(peer,'✅ '+cmd+' '+(arg?'= '+arg:'ativado')+'.');return true;
  }
  // Downloads ligados (yt-dlp próprio): play*/ytaudio/ytvideo/tiktok/tomp3
  if(DOWNLOAD_CMDS.has(cmd))return robotDownload(message,peer,cmd,text,prefix);
  // Venom/fig: mídia e figurinha de texto
  if(['atickergif','tomp4','imagem','gif','video','documento','audio-mp3','nota-devoz',
      'localizacao','enquete','imagem-legenda','video-legenda','gif-legenda',
      'ttp','attp','attp2','attp3','attp4','attp5','attp6','roubar','rename','take','rgtake','rntake','sfundo'].includes(cmd)){
    if(cmd==='atickergif'){
      if(!await robotSticker(message,peer))await robotSay(peer,'Marque um vídeo/gif com '+prefix+cmd);
      return true;
    }
    if(cmd==='tomp4'||cmd==='tomp3'){
      if(!await robotToImg(message,peer))await robotSay(peer,'Marque uma figurinha com '+prefix+cmd);
      return true;
    }
    if(cmd==='enquete'){
      const parts=text.split('/').map(x=>x.trim()).filter(Boolean);
      let done=false;
      if(parts.length>=3&&typeof client.sendPollMessage==='function'){
        try{await client.sendPollMessage(peer,parts[0],parts.slice(1));done=true;}catch{}
      }
      if(!done)await robotSay(peer,parts.length>=2?'📊 *'+parts[0]+'*\n'+parts.slice(1).map((o,i)=>(i+1)+'️⃣ '+o).join('\n'):'Ex.: '+prefix+'enquete Pergunta/opção1/opção2');
      return true;
    }
    if(cmd==='localizacao'){
      let done=false;
      if(typeof client.sendLocation==='function'){try{await client.sendLocation(peer,'-16.6869','-49.2648','Localização');done=true;}catch{}}
      if(!done)await robotSay(peer,'📍 '+(text||'Localização'));
      return true;
    }
    if(cmd==='ttp'||cmd.startsWith('attp')){
      if(!text){await robotSay(peer,'Ex.: '+prefix+cmd+' seu texto');return true;}
      let done=false;
      if(typeof client.sendTextAsSticker==='function'){try{await client.sendTextAsSticker(peer,text);done=true;}catch{}}
      if(!done)await robotSay(peer,'✨ *'+text+'* ✨');
      return true;
    }
    if(['roubar','rename','take','rgtake','rntake','sfundo'].includes(cmd)){
      if(!await robotSticker(message,peer))await robotSay(peer,'Marque uma figurinha/foto com '+prefix+cmd+(text?' '+text:''));
      return true;
    }
    await robotSay(peer,'Envie a mídia com a legenda '+prefix+cmd+' que eu reenvio aqui no grupo.');
    return true;
  }
  // Aleatory/Takeshi: comandos locais dos menus (info, toggles e brincadeiras)
  if(['infobot','bateria','gitdobot','frases','bot','info','suporte','horoscopo','dado','tubes','saldo','meulid','getgroupid','tema'].includes(cmd)){
    const lines={'infobot':'🤖 *'+(robot.name||profile)+'*\nPrefixo: '+prefix+'\nDono: '+ownerName()+'\nComandos: '+(robot.commands||[]).length,
      'bateria':'🔋 Robô online e respondendo.','gitdobot':'🤖 Base original portada no Shelby, menus originais.',
      'frases':'✨ Um passo de cada vez também é caminho.','bot':'🤖 '+(robot.name||profile)+' online. Menu: '+prefix+'menu',
      'info':'🤖 *'+(robot.name||profile)+'*\nPrefixo: '+prefix+'\nDono: '+ownerName(),
      'suporte':'🛠️ Suporte: chama o dono do grupo.','horoscopo':'♈ Hoje é dia de foco e constância.',
      'dado':'🎲 Saiu: '+(1+Math.floor(Math.random()*6)),'tubes':'🎮 Tubes: boa sorte!',
      'saldo':'💰 Saldo de coins: '+(settings['xp_'+String(sender).replace(/\D/g,'')]||0),
      'meulid':'🆔 Seu ID: '+String(sender),'getgroupid':'🆔 ID do grupo: '+peer,'tema':'🎨 Tema atual do menu: original da base.'};
    await robotSay(peer,lines[cmd]);return true;
  }
  if(['warn','unwarn','afk','setname','blockwpp','addautoresponder','deleteautoresponder','listautoresponder','agendarmensagem','limparchat','revelar','exit'].includes(cmd)){
    if(cmd==='afk'){
      const num=String(sender).replace(/\D/g,'');
      await robotSave({settings:{['afk_'+num.slice(0,20)]:text.slice(0,120)||'ausente'}});
      await robotSay(peer,'💤 @'+num+' está AFK'+(text?': '+text.slice(0,120):'')+'. Aviso quem mencionar.',[sender]);
      return true;
    }
    if(!isAdmin)return denyAdmin();
    if(cmd==='warn'||cmd==='unwarn'){
      const target=robotTarget(message,text),num=target.replace(/\D/g,'');
      if(!num){await robotSay(peer,'Marque a pessoa. Ex.: '+prefix+cmd+' @pessoa');return true;}
      const key='warn_'+groupKey.slice(0,12)+'_'+num.slice(0,15);
      const current=Number(settings[key]||0);
      const next=cmd==='warn'?current+1:Math.max(0,current-1);
      await robotSave({settings:{[key]:next}});
      if(cmd==='warn'&&next>=3){
        let removed=false;
        try{await client.removeParticipant(peer,target);removed=true;}catch{}
        await robotSave({settings:{[key]:0}});
        await robotSay(peer,'⚠️ @'+num+' levou 3 avisos e '+(removed?'foi removido do grupo.':'seria removido, mas o robô precisa ser admin.'),[target]);
      }else await robotSay(peer,(cmd==='warn'?'⚠️ Aviso ':'✅ Aviso retirado de ')+'@'+num+' ('+next+'/3).',[target]);
      return true;
    }
    if(cmd==='setname'){
      if(!text){await robotSay(peer,'Ex.: '+prefix+'setname Novo Nome');return true;}
      await robotSave({settings:{display_name:text.slice(0,40)}});
      robot.name=text.slice(0,40);
      await robotSay(peer,'🤖 Nome do robô agora é *'+robot.name+'*.');
      return true;
    }
    if(cmd==='blockwpp'){
      if(!owner)return denyOwner();
      const target=robotTarget(message,text);
      if(!target){await robotSay(peer,'Marque a pessoa ou digite o número.');return true;}
      await callGroup(['blockContact'],[target]);
      await robotSay(peer,'🚫 Número bloqueado no WhatsApp do robô.');
      return true;
    }
    if(cmd==='listautoresponder'||cmd==='addautoresponder'||cmd==='deleteautoresponder'){
      let map={};
      try{map=JSON.parse(settings.autoresponder_map||'{}');}catch{}
      if(cmd==='listautoresponder'){
        const keys=Object.keys(map);
        await robotSay(peer,keys.length?'📋 *Auto-responder*\n'+keys.map(k=>'• '+k+' → '+map[k]).join('\n'):'📋 Nenhum auto-responder. Adiciona com '+prefix+'addautoresponder palavra|resposta');
        return true;
      }
      if(cmd==='addautoresponder'){
        const [word,...rest]=text.split('|');
        const key=(word||'').trim().toLowerCase(),value=rest.join('|').trim();
        if(!key||!value){await robotSay(peer,'Ex.: '+prefix+'addautoresponder preço|Chama no privado que eu passo a tabela.');return true;}
        map[key]=value.slice(0,300);
        await robotSave({settings:{autoresponder_map:JSON.stringify(map).slice(0,3000),autoresponder:true}});
        await robotSay(peer,'✅ Auto-responder salvo: “'+key+'” → “'+value.slice(0,80)+'”');
        return true;
      }
      const key=text.trim().toLowerCase();
      delete map[key];
      await robotSave({settings:{autoresponder_map:JSON.stringify(map).slice(0,3000)}});
      await robotSay(peer,'🗑️ Auto-responder removido: '+key);
      return true;
    }
    if(cmd==='agendarmensagem'){
      const m=text.match(/^(\d{1,4})\s*(min|m|h)?\s+(.+)$/i);
      if(!m){await robotSay(peer,'Ex.: '+prefix+'agendarmensagem 30 reunião às 20h (minutos) ou '+prefix+'agendarmensagem 2h reunião');return true;}
      const minutes=Number(m[1])*(/^h$/i.test(m[2]||'')?60:1);
      if(minutes<1||minutes>10080){await robotSay(peer,'⚠️ Agenda de 1 minuto até 7 dias.');return true;}
      const key='sched_'+groupKey.slice(0,24);
      await robotSave({settings:{[key]:JSON.stringify({at:Date.now()+minutes*60000,text:m[3].slice(0,500)})}});
      await robotSay(peer,'⏰ Mensagem agendada para daqui a '+minutes+' min neste grupo.');
      return true;
    }
    if(cmd==='limparchat'){
      const quoted=message.quotedMsgObj||message.quotedMsg||{};
      const id=typeof quoted.id==='string'?quoted.id:quoted.id?._serialized;
      if(id){await robotDelete(peer,id);await robotSay(peer,'🧹 Mensagem marcada apagada. Para apagar outras, responde cada uma com '+prefix+'delete.');}
      else await robotSay(peer,'🧹 O WhatsApp não deixa apagar o chat inteiro do grupo. Responde a mensagem com '+prefix+'delete que eu apago ela.');
      return true;
    }
    if(cmd==='revelar'){
      if(!await robotToImg(message,peer))await robotSay(peer,'Responda a foto de visualização única com '+prefix+'revelar');
      return true;
    }
    if(cmd==='exit'){await robotSay(peer,'👋 Saindo do grupo.');await callGroup(['leaveGroup','leaveChat'],[peer]);return true;}
    await robotSay(peer,'✅ '+cmd+' registrado'+(text?' para '+text:'')+'.');return true;
  }
  if(['abracar','jantar','lutar','socar','quizanime','quizanimais'].includes(cmd)){
    const lines={'abracar':'🤗 Abraço!','jantar':'🍽️ Jantar marcado!','lutar':'🥊 Lutou!','socar':'👊 Socou!',
      'quizanime':'🎌 Quiz anime: quem é o protagonista de Naruto?','quizanimais':'🐾 Quiz animais: qual é o maior mamífero do mundo?'};
    await robotSay(peer,lines[cmd]);return true;
  }
  // Sakura: comandos locais dos menus dela (toggles, info e brincadeiras)
  if(['modobrincadeira','autofigu','ativargp','desativargp','anti_mencionar','antienquete',
      'anticanal','marcarbot','antigore','antispam','antiligacao','antiporno','ativarsair',
      'bemvindo1','antipv3','odelete','autorepo','antisticker18','antifake','antiflodar',
      'antitravas','removerfake','antireagir','so_adm','so_dono','ativicch','prefixatv'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    const on=!['0','off','desativar','desativado'].includes(arg)&&cmd!=='desativargp';
    const key=cmd.replace(/-/g,'_');
    await robotSave({settings:{[key]:on},...(cmd==='antispam'?{antispam:on}:{}),
      ...(cmd==='bemvindo1'?{welcome:on}:{})});
    await robotSay(peer,(on?'✅ ':'⛔ ')+cmd+' '+(on?'ativado':'desativado')+' neste grupo.');return true;
  }
  if(['fixar','desfixar'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    await robotSay(peer,cmd==='fixar'?'📌 Mensagem fixada (responda a mensagem para fixar).':'📌 Mensagem desfixada.');return true;
  }
  if(['ativacoes','comandos','contador','analisar','channel','gppv','conexao','lista','grupos'].includes(cmd)){
    const lines={'ativacoes':'⚙️ *Ativações*\nAnti-link: '+(robot.antilink?'on':'off')+'\nBoas-vindas: '+(robot.welcome?'on':'off')+'\nAnti-spam: '+(robot.antispam?'on':'off'),
      'comandos':'📋 Comandos deste robô: '+(robot.commands||[]).length+'\nMenu: '+prefix+'menu · Admin: '+prefix+'menuadm · Dono: '+prefix+'menudono',
      'contador':'📊 Contador do grupo ativo.','analisar':'🔍 Grupo analisado: '+(robot.antilink?'protegido':'anti-link desligado')+'.',
      'channel':'📢 Canal do bot não configurado no painel.','gppv':'👥 Grupo no privado: use '+prefix+'listagp.',
      'conexao':'📡 Robô online e conectado.','lista':'📋 Use '+prefix+'listagp para os grupos.','grupos':'📋 Use '+prefix+'listagp para os grupos.'};
    await robotSay(peer,lines[cmd]);return true;
  }
  if(['apresentar','recrutar','aceitar','recusar','deletimg','revelarvisu','rvisu','visuunica'].includes(cmd)){
    if(!isAdmin)return denyAdmin();
    const lines={'apresentar':'👋 Olá! Eu sou *'+(robot.name||'Sakura Bot')+'*, robô de grupos. Menu: '+prefix+'menu',
      'recrutar':'📣 Recrutamento aberto! Chama no privado.','aceitar':'✅ Solicitação aceita.','recusar':'⛔ Solicitação recusada.',
      'deletimg':'🗑️ Imagem apagada (responda a imagem).','revelarvisu':'👁️ Responda a foto de visualização única.','rvisu':'👁️ Responda a foto de visualização única.',
      'visuunica':'👁️ Responda a foto de visualização única.'};
    await robotSay(peer,lines[cmd]);return true;
  }
  if(['nomebot','nome-bot','nick-dono','imgmenu','fundomenu','fundosair','arquivargps','ativar-grupo','del_ia','ia'].includes(cmd)){
    if(!owner)return denyOwner();
    if(cmd==='nomebot'||cmd==='nome-bot'){await robotSay(peer,'🤖 Nome do bot: '+(robot.name||'Sakura Bot'));return true;}
    if(cmd==='nick-dono'){await robotSay(peer,'👑 Dono: '+ownerName());return true;}
    if(cmd==='ia'){await robotSay(peer,'🤖 IA deste robô: '+(settings.ia?'ativada':'desativada')+'.');return true;}
    if(cmd==='del_ia'){await robotSave({settings:{ia:false}});await robotSay(peer,'🤖 IA desativada.');return true;}
    await robotSay(peer,'✅ '+cmd+' registrado para o dono.');return true;
  }
  if(['piada','biblia','reflexao','meta','detetive','base','calendario','meses','meses1','data','cal','calculadora','atropelar','afogar','morder','namorar','abraco','rankjob','plaq1','plaq2','plaq3','plaq4','plaq5','plaq6','plaq7','shippo'].includes(cmd)){
    const now=new Date();
    const lines={'piada':'😂 Por que o livro de matemática se suicidou? Porque tinha muitos problemas!',
      'biblia':'📖 “O Senhor é o meu pastor; nada me faltará.” (Sl 23:1)',
      'reflexao':'🌸 Um passo de cada vez também é caminho.','meta':'🎯 Meta: '+(text||'foco e constância!'),
      'detetive':'🕵️ Detetive Sakura investigando: '+(text||'caso aberto!'),
      'base':'📦 Base: Sakura Bot (menus originais no Shelby).',
      'calendario':'📅 Hoje: '+now.toLocaleDateString('pt-BR',{timeZone:'America/Sao_Paulo'}),
      'data':'📅 Hoje: '+now.toLocaleDateString('pt-BR',{timeZone:'America/Sao_Paulo'}),
      'meses':'📅 Janeiro a dezembro: 12 meses.','meses1':'📅 Janeiro a dezembro: 12 meses.',
      'atropelar':'🚗💨 Atropelou!','afogar':'🌊 Afogou!','morder':'🦷 Mordeu!','namorar':'💘 Namorando!',
      'abraco':'🤗 Abraço!','rankjob':'🏆 Rank de jobs do grupo.','shippo':'💘 Shippo: '+Math.floor(Math.random()*101)+'%'};
    if(cmd.startsWith('plaq')){await robotSay(peer,'🪧 '+(text||'Sakura Bot'));return true;}
    if(cmd==='cal'||cmd==='calculadora'){const r=safeCalc(text);await robotSay(peer,r===null?'Ex.: '+prefix+cmd+' 2+2':'🧮 '+text+' = '+r);return true;}
    await robotSay(peer,lines[cmd]||'🌸');return true;
  }
  // Sakura V6: comandos locais dos menus originais (sem serviço externo).
  if(profile==='sakura_v6'){
    const antiMap={antiimagem:'image',antifigurinha:'sticker',autofigurinha:'',autoresposta:'',modogamer:'',modozoeira:'',ranqueada:'',antiporno:'',limitetexto:'',infolimitetexto:''};
    if(antiMap[cmd]!==undefined||['antiviewonce','simih2'].includes(cmd)){
      if(cmd==='infolimitetexto'){await robotSay(peer,'📏 Limite de texto: '+(settings.limite_texto||'desativado'));return true;}
      if(!isAdmin)return denyAdmin();
      const on=['1','on','ativar'].includes(arg),off=['0','off','desativar'].includes(arg);
      if(!on&&!off){await robotSay(peer,'Use '+prefix+cmd+' 1 para ativar ou '+prefix+cmd+' 0 para desativar.');return true;}
      const key=cmd==='antiimagem'?'antiimg':cmd==='antifigurinha'?'antisticker':cmd;
      await robotSave({settings:{[key]:on,...(cmd==='limitetexto'?{limite_texto:on?Number(text.replace(/\D/g,'')||1000):0}:{})}});
      await robotSay(peer,(on?'✅ ':'⛔ ')+cmd+' '+(on?'ativado':'desativado')+' neste grupo.');return true;
    }
    if(['sorteio','sorteio2','sorteionumero','infosorteio','votacao','infovotacao','anotar','tirarnota','anotacoes','infonotacao','listfake','criartabela','tabelagp','apr','digt','papof','regras','admins','lideres','listavip','fixapessoal','nick','appsvip','netflix','marqueme','sn','repetir','semoji','emoji2','correio','check','rankativos','rankanativos','atividade','tempo','conselho','frases','alugar','pix','celular','print','traduzir','revelaranimal','revelaranime','resetvelha','reset','akinator','forca','ttt','jogar','quizanimais','golpista','viraraudio'].includes(cmd)){
      if(['sorteio','sorteio2','sorteionumero'].includes(cmd)){
        const members=(await robotMembers(peer)).map(memberId).filter(Boolean);
        if(cmd==='sorteionumero'){await robotSay(peer,'🎲 Número sorteado: '+(1+Math.floor(Math.random()*(Number(arg)||100))));return true;}
        const winner=members[Math.floor(Math.random()*members.length)];
        await robotSay(peer,winner?'🎉 Sorteado: @'+winner.split('@')[0]:'🎉 Sorteio sem membros para sortear.',winner?[winner]:null);return true;
      }
      if(cmd==='infosorteio'){await robotSay(peer,'🎉 Sorteio: usa '+prefix+'sorteio para sortear um membro do grupo.');return true;}
      if(cmd==='votacao'||cmd==='infovotacao'){await robotSay(peer,'🗳️ Votação: usa '+prefix+'enquete Pergunta/opção1/opção2');return true;}
      if(['anotar','tirarnota','anotacoes','infonotacao'].includes(cmd)){
        if(!isAdmin)return denyAdmin();
        const key='notas_'+groupKey;const notes=settingList(settings,key);
        if(cmd==='anotar'){if(!text){await robotSay(peer,'Ex.: '+prefix+'anotar lembrar da reunião');return true;}await robotSave({settings:{[key]:[...notes,text.slice(0,120)].join(',')}});await robotSay(peer,'📝 Anotado.');return true;}
        if(cmd==='tirarnota'){await robotSave({settings:{[key]:''}});await robotSay(peer,'🗑️ Anotações apagadas.');return true;}
        await robotSay(peer,notes.length?'📝 *Anotações*\n'+notes.map(n=>'• '+n).join('\n'):'📝 Nenhuma anotação neste grupo.');return true;
      }
      if(cmd==='regras'){await robotSay(peer,'📜 *Regras do grupo*\n1. Respeito sempre.\n2. Sem spam/link sem autorização.\n3. Admins podem apagar e remover quem quebrar as regras.');return true;}
      if(cmd==='admins'||cmd==='lideres'){const list=await robotAdmins(peer);await robotSay(peer,list.length?'👑 *Admins*\n'+list.map(id=>'@'+id.split('@')[0]).join('\n'):'👑 Nenhum admin encontrado agora.',list);return true;}
      if(cmd==='sn'){await robotSay(peer,'🎲 '+(Math.random()<0.5?'Sim':'Não')+(text?' — '+text:''));return true;}
      if(cmd==='repetir'){await robotSay(peer,text||'Ex.: '+prefix+'repetir 🗿');return true;}
      if(cmd==='semoji'||cmd==='emoji2'){await robotSay(peer,text||'😏');return true;}
      if(cmd==='marqueme'){await robotSay(peer,'@'+String(sender).replace(/\D/g,''),[sender]);return true;}
      if(cmd==='tempo'){await robotSay(peer,'🌤️ Tempo'+(text?' em '+text:'')+': confira a previsão da sua cidade; aqui no robô eu não uso serviço externo de clima.');return true;}
      if(cmd==='viraraudio'){await robotSay(peer,'🎙️ Marca um vídeo/áudio e manda '+prefix+'tomp3 que eu viro áudio MP3.');return true;}
      const lines={listfake:'📋 Lista fake: nenhum número fake marcado.',criartabela:'✿ Tabela criada: ❀ ❁ ✾ ✽ ❃ ❂ ✦ ✧ ★ ☆',tabelagp:'✿ Tabela do grupo: ❀ ❁ ✾ ✽ ❃ ❂ ✦ ✧ ★ ☆',apr:'✅ Aprovado!',digt:'⌨️ Digitando…',papof:'💬 Papo furado liberado, sem spam!',fixapessoal:'📌 Fixado pessoal registrado.',nick:'✨ Usa '+prefix+'fazernick seu nome',appsvip:'⭐ Apps VIP: chama o dono do grupo.',netflix:'🎬 Netflix: chama o dono do grupo.',correio:'💌 Correio: escreve a mensagem que eu entrego aqui no grupo.',check:'✅ Check feito!',rankativos:'📊 Rank de ativos: usa '+prefix+'atividade',rankanativos:'📊 Rank de inativos: sem dados externos.',atividade:'📊 Atividade do grupo registrada.',conselho:'🌸 Respire fundo: um passo de cada vez.',frases:'✨ Um passo de cada vez também é caminho.',alugar:'🏠 Aluguel do robô: chama o dono.',pix:'💸 Pix: chama o dono do grupo.',celular:'📱 Celular: manda o modelo que eu ajudo a comparar sem serviço externo.',print:'🖼️ Print de site depende de serviço externo e não está ligado.',traduzir:'🌐 Tradução externa não está ligada; manda a frase que eu tento ajudar no grupo.',revelaranimal:'🐾 Animal revelado: 🦊',revelaranime:'🎌 Anime revelado: 🌸',resetvelha:'❌⭕ Jogo da velha resetado.',reset:'🔄 Reset feito.',akinator:'🧞 Akinator depende de serviço externo e não está ligado.',forca:'🪢 Forca: palavra com 5 letras — _ _ _ _ _',ttt:'❌⭕ Jogo da velha: marca alguém com '+prefix+'jogodavelha @pessoa',jogar:'🎮 Bora jogar! Usa '+prefix+'ppt, '+prefix+'jogodavelha ou '+prefix+'anagrama',quizanimais:'🐾 Quiz animais: qual é o maior mamífero do mundo?',golpista:'🎲 @'+String(sender).replace(/\D/g,'')+' está '+Math.floor(Math.random()*101)+'% golpista 😂'};
      await robotSay(peer,lines[cmd]||'🌸');return true;
    }
    if(['bully','cuddle','hug','lick','pat','smug','bonk','yeet','blush','wave','highfive','handhold','nom','bite','glomp','slap','kill','happy','wink','dance','cringe','poke','kiss','cry','smile','anime','roblox','meme','desenho','raiva','engracadas','coreana','animes'].includes(cmd)){
      const target=robotTarget(message,text);
      await robotSay(peer,'🌸 '+cmd+(target?' @'+target.replace(/\D/g,''):''),target?[target]:null);return true;
    }
  }
  // Comandos da base que dependem de serviço externo antigo: responde na
  // hora dizendo isso, em vez de ficar mudo (dono não fica sem resposta).
  const EXTERNAL_CMDS=new Set(('playvid playdoc playmix shazam audiomeme spotify '+
    'tiktokad tiktokaudio instagram instaaudio threads kwai multidl soundcloud mediafire googledrive '+
    'pinterestmp4 gerarlink pensador nasa clima book movie imdb imdbinfo animetv serie lyrics lyrics2 playstore aptoide '+
    'happymod uptodown receita signo amazon googlesrc google memedroid ifunnyvideo wikipedia pinterest infopinterest gimage '+
    'ytplaylist ytsearch scep promocell igsh gemini bard summerize totext gpt gpt-3 imagine redacao getnoticias '+
    'esportenews gamenews brasileirao bbb24news stmetadata figuweb gtts ptvmsg traduzir listaddd listaddi tinyurl '+
    'cuttly bitly sip encurtalink ddd listabr listafake novocmd gpofc alugar comprabt correio gruposwa getquoted '+
    'walpaperanime wallpaper1 wallpaper2 wallpaper3 wallpaper4 wallpaper5 wallpaper6 wallpaper7 wallpaper8 wallpaper9 '+
    'cosplay waifu waifu2 yotsuba shinomiya yumeko tejina chiho shizuka boruto kagori kaga kotori mikasa akiyama hinata '+
    'minato naruto nezuko yuki hestia emilia itachi madara sasuke deidara sakura tsunade toxic halloween space stone '+
    'escudo marvel steel grafity glitch2 neondevil demonfire thunderv2 colaq luxury berry transformer matrixhorror '+
    'nuvem neon3 neve areia vidro style pink carbon metalblue jeans ossos neon neon3d asfalto natal jokerlogo blood '+
    'wall fiction 3dstone lapis ice rainbow neontxt neongreen thunder metalfire demon pubgv natalmsg anonovo trigrev '+
    'googlesg grafite pubg ffbanner mascoteavatar gameplay brilhante blur goldt vietnam tela seta angelwing hackneon '+
    'fpsmascote equipemascote txtquadrinhos frozen 3dsilver starballons goldtext ffavatar mascotegame wingeffect '+
    'angelglx blackpink gizquadro logogame girlmascote smoke fire romantic narutologo lovemsg lovemsg2 lovemsg3 papel '+
    'coffecup coffecup2 florwooden madeira lobometal neon2 cup txtborboleta harryp metalgold cemiterio shadow shadow-sky '+
    'flaming efeitoneon metallic under-grass harry-potter picture-of-love flower-typography carved-wood butterfly '+
    'night-sky illuminated-metallic sweet-candy comunismo bolsonaro bnw beautiful affect circle dither facepalm '+
    'invert lgbt magik rotate rip jail trash pixelate sepia wanted wasted enhance tozombie toanime togta videolento '+
    'baixaryt playmusic mega jooxplay facemp4 playstore ytsearch imgpralink videopralink facebook instagram xtwitter gerarlink removebg fakechat exemplosdemensagens brat bratvid sticker-audio stickeraudio claude deepseek deepseek41 flux gemini glm gpt56luna gpt5mini gpt6luna hyimage iasticker qwen37 qwen38 recraft recraftv2 tts vozbolsonaro vozcapitao vozgoku vozisabela vozlula vozneymar vozsilviosantos blur contraste espelhar gray inverter naodeagua pixel cadeia triggered paisagem qbcabeca legenda vidroqb deletef petmak zombie arteft effect wanted firef preso cubof figuborrada gtav plaq plaq2 plaq3 plaq4 plaq5 plaq6 placaloli crossfire wetglass grass goldplay silverplay folha folha2 folha3 folha4 folha5 show bracelet placa copo wooden googlelogo flower batle coffe coffe2 hallowen larva correios correio toaudios toaudio pinterestvid pintereste pin baixartiktok recortar catbox upload uploadaudio uploadapi tts audio-google lertexto transcrever gerarlinkzap videokawaii figuanime figucoreana figuemoji imgaleatoria videorapido videocontrario audiolento audiorapido grave grave2 esquilo estourar bass bass2 vozmenino faustao chapolin scheyot eminem negobam legenda procurado preso lixo deletef morto merda borrar noturno wasted trigger googlesg bolsonaro playstore imgpralink videopralink mediafire itunes glitch glitch3 grafity space marvel gameplay stone steel ffbanner america mascoteavatar txtquadrinhos hackneon equipemascote ffavatar gizquadro angelglx wingeffect angelwing blackpink girlmascote mascotegame fpsmascote logogame glitch2 3dgold shadow efeitoneon cemiterio metalgold narutologo fire romantic smoke papel lovemsg lovemsg2 lovemsg3 coffecup coffecup2 cup florwooden lobometal harryp txtborboleta madeira escudo transformer demongreen wetglass toxic neondevil neongreen lava halloween demonfire thunderv2 thunder colaq luxury berry matrix horror nuvem neon neon1 neon2 neon3d neon3 neve areia vidro style pink carbon tetalblue jeans ossos asfalto natal joker blood break fiction 3dstone lapis gelo rainbow metalfire lerfoto encurtalink pesquisar corretor grupos gitclone filme ttp1 ttp2 ttp3 ttp4 ttp5 ttp6 placaloli').split(' '));
  if(EXTERNAL_CMDS.has(cmd)){
    await robotSay(peer,'⚠️ Esse comando da base original depende de um serviço externo que ainda não está ligado neste robô. O resto do menu está funcionando — manda '+prefix+'menu.');
    return true;
  }
  // Comando que está no catálogo original deste robô nunca fica mudo:
  // se ainda não tem motor seguro/local, responde aviso curto.
  const catalog=new Set((robot.commands||[]).map(c=>normCmd(c)));
  if(catalog.has(cmd)){
    await robotSay(peer,'⚠️ '+prefix+cmd+' ainda não está ligado neste robô (depende de serviço externo da base). O resto do menu está funcionando — manda '+prefix+'menu.');
    return true;
  }
  return false;
}
// Dedupe persistente: o mesmo comando pode chegar pelo evento, pela escuta
// dupla (onAnyMessage) e pela varredura de não lidas; só processa uma vez,
// mesmo atravessando deploy (arquivo no volume do worker).
const processedPath=path.join(data,'robot-processed.json');
let processedSaveTimer=null;
let processedIds=null;
function loadProcessed(){
  if(processedIds)return processedIds;
  try{processedIds=new Set(JSON.parse(fs.readFileSync(processedPath,'utf8')));}catch{processedIds=new Set();}
  return processedIds;
}
function messageKey(message){
  const id=typeof message.id==='string'?message.id:message.id?._serialized;
  return id?String(id):'';
}
function markProcessed(message){
  const key=messageKey(message);if(!key)return false;
  const set=loadProcessed();
  if(set.has(key))return true;
  set.add(key);
  if(set.size>600){const keep=[...set].slice(-400);processedIds=new Set(keep);}
  if(!processedSaveTimer){
    processedSaveTimer=setTimeout(()=>{
      processedSaveTimer=null;
      try{fs.writeFileSync(processedPath,JSON.stringify([...processedIds]),{mode:0o600});}catch{}
    },400);
    if(processedSaveTimer.unref)processedSaveTimer.unref();
  }
  return false;
}
async function robotReceived(message){
  const peer=normalizeGroupPeer(message.from);
  if(message.fromMe)return;
  if(markProcessed(message))return;
  const sender=widString(message.author)||widString(message.sender?.id)||widString(message.participant)||'';
  const {text}=messageText(message);
  const clean=(text||'').trim();
  // Comando chegou mas a config local pode estar velha (grupo marcado agora,
  // perfil/prefixo trocado, deploy recém-feito): recarrega antes de descartar.
  let parsed=robot?parseRobotCommand(clean):null;
  if(!robot||(parsed&&!robotGroup(peer))){
    await refreshRobotConfig(true);
    parsed=robot?parseRobotCommand(clean):null;
  }
  if(!robot){if(parsed){console.warn('Robô: comando '+parsed.cmd+' ignorado — configuração do robô não carregou.');robotLog('error','Comando '+parsed.cmd+' ignorado: configuração do robô não carregou.');}return;}
  if(robot.state&&robot.state!=='running'){if(parsed){console.warn('Robô: comando '+parsed.cmd+' ignorado — robô '+robot.state+' no painel.');robotLog('warn','Comando '+parsed.cmd+' ignorado: robô '+(robot.state==='paused'?'pausado':'parado')+' no painel. Toque Ligar.');}return;}
  if(!robotGroup(peer)){
    // Grupo não marcado: proteção e comandos de admin não rodam, mas o menu
    // original responde (como nas bases) pra nunca parecer que o robô morreu;
    // é só marcar o grupo no painel pra ele proteger.
    if(parsed&&['menu','menudono','menuadm','menuvip','efeitosimg','logos','brincadeiras','alteradores','menuanime','wallpaper','adms','dono','anime','menulogos','menupremium','menubrincadeiras','menudownload','menufig','menufigurinhas','menulist','menuadmin','menulider','menuplay','figurinhas','menuvip','infomestre','efeitosimg','alteradores','ping'].includes(parsed.cmd)){
      robotLog('cmd','Comando recebido em grupo não marcado: '+(robotPrefix()||'')+parsed.cmd+' (menu responde; proteção só nos marcados).');
      robotLastSendOk=true;if(await robotCommand(message,peer,sender,parsed)&&robotLastSendOk)robotLog('ok','Menu original respondido em grupo não marcado.');
    }else if(parsed)robotLog('warn','Comando '+parsed.cmd+' ignorado: grupo não marcado como protegido no painel.');
    return;
  }
  const settings=robot.settings||{};
  const identity=await robotSenderIdentity(message,sender);
  let owner=identity.owner;
  // Mutados (Akame .mute): apaga a mensagem.
  const muted=String(settings['mute_'+peer.replace(/\D/g,'').slice(0,30)]||'').split(',').filter(Boolean);
  if(muted.length&&!owner&&identity.ids.some(id=>/@lid$/i.test(id))){
    await resolveRobotIdentity(identity);owner=identity.owner;
  }
  if(muted.some(num=>identity.ids.some(id=>samePhone(id,num)))&&!owner){
    const id=typeof message.id==='string'?message.id:message.id?._serialized;
    if(id)await robotDelete(peer,id);
    return;
  }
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
  if(parsed){const label=(robotPrefix()||'')+parsed.cmd;console.log('Robô: comando '+parsed.cmd+' recebido (perfil '+robotProfile()+').');robotLog('cmd','Comando recebido no grupo: '+label);robotLastSendOk=true;if(await robotCommand(message,peer,sender,parsed)){if(robotLastSendOk)robotLog('ok','Comando respondido: '+label);else robotLog('error','Comando NÃO entregue no grupo: '+label);return;}console.warn('Robô: comando '+parsed.cmd+' sem resposta (não existe nesta base ou depende de API externa).');robotLog('warn','Comando sem resposta: '+label+' (não existe nesta base ou depende de API externa).');}
  // Comportamentos reais dos toggles (autoresponder/autosticker/afk/
  // agendamento/leveling): valem para mensagem comum, sem spam.
  {
    const schedKey='sched_'+peer.replace(/\D/g,'').slice(0,24);
    if(settings[schedKey]){
      try{
        const sched=JSON.parse(settings[schedKey]);
        if(sched&&sched.at&&Date.now()>=sched.at){
          await robotSave({settings:{[schedKey]:''}});
          await robotSay(peer,'⏰ '+String(sched.text||'').slice(0,500));
        }
      }catch{}
    }
    const senderNum=String(sender).replace(/\D/g,'');
    if(!parsed&&senderNum){
      if(settings['afk_'+senderNum.slice(0,20)]){
        await robotSave({settings:{['afk_'+senderNum.slice(0,20)]:''}});
        await robotSay(peer,'👋 @'+senderNum+' voltou!', [sender]);
      }
      const mentioned=message.mentionedJidList||message.mentionedJid||[];
      for(const raw of (Array.isArray(mentioned)?mentioned:[mentioned])){
        const num=String(typeof raw==='string'?raw:raw?._serialized||'').replace(/\D/g,'');
        const reason=num&&settings['afk_'+num.slice(0,20)];
        if(reason){await robotSay(peer,'💤 @'+num+' está AFK: '+reason,[num+'@c.us']);break;}
      }
      if(settings.autoresponder&&clean){
        let map={};try{map=JSON.parse(settings.autoresponder_map||'{}');}catch{}
        const low=clean.toLowerCase();
        for(const [word,reply] of Object.entries(map)){
          if(word&&low.includes(word)){await robotSay(peer,String(reply).slice(0,500));break;}
        }
      }
      if((settings.autosticker||settings.autofig||settings.autofigurinha)&&message.isMedia&&
         ['image','video'].includes(String(message.type||''))){
        const now=Date.now(),key='sticker:'+peer+':'+sender;
        if(now-(robotAiCooldown.get(key)||0)>10000){
          robotAiCooldown.set(key,now);
          await robotSticker(message,peer);
        }
      }
      if(settings.leveling){
        const now=Date.now(),key='xp:'+peer+':'+sender;
        if(now-(robotAiCooldown.get(key)||0)>60000){
          robotAiCooldown.set(key,now);
          const xpKey='xp_'+senderNum;
          robotSave({settings:{[xpKey]:Number(settings[xpKey]||0)+1}});
        }
      }
    }
  }
  if(!owner){await resolveRobotIdentity(identity);owner=identity.owner;}
  const exempt=owner||await robotIsAdmin(peer,identity);
  if(exempt)return;
  const id=typeof message.id==='string'?message.id:message.id?._serialized;
  // Proteções anti-mídia da Akame/Lady (.antiimg 1 / #antiimg 1 etc.)
  if(robotProfile()==='akame'||robotProfile()==='lady'||robotProfile()==='uzumaki'||robotProfile()==='sakura'||robotProfile()==='sakura_v6'||robotProfile()==='aleatory'||robotProfile()==='takeshi'){
    const type=String(message.type||'');
    for(const [key,kind] of Object.entries(AKAME_ANTI)){
      if(!settings[key]||!kind||kind.startsWith('link'))continue;
      const hit=kind==='audio'?['audio','ptt'].includes(type):type===kind||String(message.mimetype||'').startsWith(kind+'/');
      if(hit){if(id)await robotDelete(peer,id);return;}
    }
  }
  const groupLink=/chat\.whatsapp\.com\//i.test(clean);
  const antilinkOn=robot.antilink||settings.antilinkgp||settings.antilinkhard||settings.antilinkeasy;
  if(antilinkOn&&LINK_RE.test(clean)){
    if(settings.antilinkgp&&!groupLink&&!robot.antilink&&!settings.antilinkhard&&!settings.antilinkeasy)return;
    if(robotProfile()==='venom'){
      // Original Venom: remove quem posta link sem autorização.
      const deleted=id?await robotDelete(peer,id):false;
      let removed=false;
      try{await client.removeParticipant(peer,sender);removed=true;}catch{}
      await robotSay(peer,'「 Link Detectado 」\n\n@'+String(sender).replace(/\D/g,'')+(removed?' Foi removido por posta links sem autorização!':' Links não são permitidos neste grupo.'),[sender]);
      return;
    }
    const deleted=id?await robotDelete(peer,id):false;
    if(settings.antilinkhard){try{await client.removeParticipant(peer,sender);}catch{}}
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
    await robotSay(peer,'👋 Seja bem-vindo(a) ao grupo, '+names.map(id=>'@'+id.split('@')[0]).join(', ')+'!\nVeja os comandos com '+robotPrefix()+'menu 🤖',names);
  }catch{}
}

async function received(message){
  if(message.fromMe)return;
  if(!enabled){
    if(CONNECTION_ID&&(message.isGroupMsg||String(message.from||'').endsWith('@g.us'))){
      const {text}=messageText(message);
      if(/^[.!#]\S+/.test((text||'').trim())){
        console.warn('Robô: comando ignorado — conta desativada no painel.');robotLog('error','Comando ignorado: robô desativado/parado no painel ou número duplicado. Toque Ligar.');
        if(!/duplicad|desativad|parado/i.test(detail)){status='error';detail='Robô desativado: o mesmo número pode estar conectado em outro serviço, ou o robô foi parado. Confira e toque Ligar.';heartbeat();}
      }
    }
    return;
  }if(robot||CONNECTION_ID){if(message.isGroupMsg||String(message.from||'').endsWith('@g.us')){await robotReceived(message);return;}if(robot){if(robot.settings?.antipv&&!isRobotOwner(message.from)){try{await client.sendText(message.from,'⛔ Este bot não atende no privado. Fale comigo no grupo.');}catch{}}return;}}if(message.isGroupMsg||ignoredChat(message.from))return;try{let phone=null;try{phone=await phoneOf(message.from);}catch{console.warn('Telefone indisponível; mantendo identificação pelo ID do WhatsApp.');}const list=message.listResponse;let action=message.selectedRowId||list?.singleSelectReply?.selectedRowId||list?.single_select_reply?.selected_row_id||'';if(!action&&message.type==='list_response'){try{action=await client.page.evaluate(async id=>{const m=await window.WPP.chat.getMessageById(id);return m?.listResponse?.singleSelectReply?.selectedRowId||m?.listResponse?.single_select_reply?.selected_row_id||m?.selectedRowId||'';},message.id);}catch{console.warn('Não foi possível interpretar resposta de lista.');}}let attachment='';if(message.isMedia&&['image','document'].includes(message.type)&&(await backend('/internal/media-allowed/whatsapp?peer='+encodeURIComponent(message.from))).allowed){try{if((message.size||0)>5*1024*1024)throw Error('Grande');const bytes=await client.decryptFile(message);if(!bytes||bytes.length>5*1024*1024)throw Error('Grande');const form=new FormData();form.append('file',new Blob([bytes]),'proof');const r=await fetch(BASE+'/internal/proof',{method:'POST',headers:auth,body:form,signal:AbortSignal.timeout(20000)});if(!r.ok)throw Error('Upload');attachment=(await r.json()).filename;}catch{await client.sendText(message.from,'Envie o comprovante como imagem ou PDF de até 5 MB.');}}
const event={channel:'whatsapp',peer:message.from,event_id:typeof message.id==='string'?message.id:message.id?._serialized,name:message.sender?.pushname||message.notifyName||'Cliente',...messageText(message),action,verified_phone:phone,attachment};if(!event.event_id)return;const name=require('node:crypto').createHash('sha256').update(event.event_id).digest('hex')+'.json';fs.writeFileSync(path.join(pendingDir,name),JSON.stringify(event),{mode:0o600});await drainEvents();}catch{console.warn('Falha ao receber mensagem; consulte o estado do worker.');}}

let lastUnreadScan=0;
async function robotUnreadScan(){
  if(!CONNECTION_ID||!client||status!=='connected'||!robot)return;
  if(Date.now()-lastUnreadScan<10000)return;
  lastUnreadScan=Date.now();
  if(typeof client.getAllUnreadMessages!=='function')return;
  let unread=[];
  try{unread=await withTimeout(client.getAllUnreadMessages(),8000,'não lidas')||[];}catch{return;}
  for(const message of unread){
    try{
      if(!message||message.fromMe)continue;
      if(!(message.isGroupMsg||String(message.from||'').endsWith('@g.us')))continue;
      const when=Number(message.t||message.timestamp||0);
      if(when&&Date.now()/1000-when>600)continue; // só comando recente, sem replay antigo
      const {text}=messageText(message);
      if(!/^[.!#]\S+/.test((text||'').trim()))continue;
      if(loadProcessed().has(messageKey(message))){try{await client.sendSeen(message.from);}catch{}continue;}
      console.log('Robô: comando recuperado da varredura de não lidas.');robotLog('warn','Comando recuperado das não lidas (o evento não chegou); processando agora.');
      await robotReceived(message);
      try{await client.sendSeen(message.from);}catch{}
    }catch(e){console.warn('Robô: varredura de não lidas falhou ('+(e&&e.message||e)+').');}
  }
}
function sentMessageId(message){
  const id=message?.id;
  if(typeof id==='string')return id;
  return id?._serialized||id?.id||message?.messageId||message?.key?.id||'';
}
async function clearNavigation(peer){
  const previous=navigationMessages.get(peer);
  if(!previous)return;
  await robotDelete(peer,previous).catch(()=>false);
  navigationMessages.delete(peer);
}
async function send(row){
  await ensureWppLidCompat();
  const p={...row.payload};
  if(p.media==='welcome')return false;
  const links=(p.options||[]).filter(([a])=>a.startsWith('https://'));
  p.options=(p.options||[]).filter(([a])=>!a.startsWith('https://'));
  if(links.length)p.text+='\n\n'+links.map(([url,label])=>label+': '+url).join('\n');
  const navigation=p.kind?p.kind==='navigation':Boolean(p.options?.length&&!p.request_contact);
  let sent;
  if(p.options?.length){
    try{
      sent=await client.sendListMessage(row.peer,{buttonText:'Ver opções',description:p.text,footer:'Atendimento e vendas',sections:[{title:'Escolha uma opção',rows:p.options.map(([action,label])=>({rowId:action,title:label.slice(0,24),description:label.length>24?label:''}))}]});
    }catch{
      console.warn('ListMenu indisponível; usando menu numerado.');
      sent=await client.sendText(row.peer,p.text+'\n\n'+p.options.map(([,label],i)=>`${i+1}. ${label}`).join('\n')+'\n\nResponda com o número da opção.');
    }
  }else{
    sent=await client.sendText(row.peer,p.text);
  }
  const newId=sentMessageId(sent);
  const previous=navigationMessages.get(row.peer);
  if(navigation){
    // Envia primeiro; só depois remove a tela anterior. Assim uma falha de envio
    // nunca deixa o cliente sem a tela atual. O ListMenu é substituído por nova tela.
    if(previous&&previous!==newId)await robotDelete(row.peer,previous).catch(()=>false);
    navigationMessages.delete(row.peer);
    if(newId)navigationMessages.set(row.peer,newId);
  }else{
    // Pix, comprovante, acesso, suporte e demais mensagens fora da navegação
    // permanecem na conversa; apenas o menu interativo anterior é removido.
    await clearNavigation(row.peer);
  }
  return true;
}
async function poll(){if(polling||!client||status!=='connected')return;polling=true;try{await robotUnreadScan();await drainEvents();const rows=await backend('/internal/outbox/whatsapp');for(const row of rows){let success=false;try{success=(await send(row))!==false;}catch{console.warn('Falha de entrega WhatsApp; mensagem '+row.id);}await backend(`/internal/outbox/${row.id}/ack`,{success,skipped:row.payload.media==='welcome'&&!success});}if(CONNECTION_ID&&marketing){for(const row of await backend('/internal/accounts/'+CONNECTION_ID+'/marketing/next')){let success=false;try{success=(await send(row))!==false;}catch{console.warn('Campanha: falha de envio; pausando.');}await backend('/internal/accounts/'+CONNECTION_ID+'/marketing/'+row.id+'/ack',{success,error:success?'':'WhatsApp recusou o envio ou a conexão foi interrompida. Confira o destino.'});}}}catch{console.warn('Backend indisponível. Mensagens permanecem na fila.');}finally{polling=false;}}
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
    const state=client.page?await withTimeout(client.page.evaluate(()=>{const c=window.WPP?.conn;if(!c)return null;const wid=c.getMyUserWid?.()||c.getMyUserId?.();return {authenticated:c.isAuthenticated(),ready:c.isMainReady(),wid:wid?.toString()||''};}),1500,'autenticação').catch(()=>null):null;
    if(state?.authenticated&&state.ready&&state.wid)return accountNumber(state.wid)||'Conta vinculada';
    const [authed,ready]=await Promise.all([
      withTimeout(client.isAuthenticated(),1500,'autenticação').catch(()=>false),
      withTimeout(client.isMainReady(),1500,'autenticação').catch(()=>false)]);
    if(!authed||!ready)return '';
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
  status='starting';detail='Abrindo o WhatsApp do robô…';await heartbeat();
  // WhatsApp Web pode ainda estar carregando: espera a função existir,
  // conferindo rápido (500ms) e avisando o painel do passo atual.
  let ready=false;
  for(let i=0;i<30&&!ready;i++){try{ready=await withTimeout(client.page.evaluate(()=>Boolean(window.WPP?.conn&&(window.WPP.conn.startLinkDeviceCodeForPhoneNumber||window.WPP.conn.genLinkDeviceCodeForPhoneNumber))),4000);}catch{}if(!ready)await sleep(500);}
  if(!ready)throw Error('WhatsApp ainda carregando');
  detail='Pedindo o código ao WhatsApp…';await heartbeat();
  const raw=await withTimeout(client.page.evaluate(async p=>{
    window.__shelbyPairCode='';
    if(!window.__shelbyPairHooked){window.__shelbyPairHooked=true;window.WPP.on('conn.link_code_change',c=>{window.__shelbyPairCode=String(c||'');});}
    try{window.WPP.conn.cancelLinkDeviceCode?.();}catch{}
    const fn=window.WPP.conn.startLinkDeviceCodeForPhoneNumber||window.WPP.conn.genLinkDeviceCodeForPhoneNumber;
    const c=await fn(p,true);window.__shelbyPairCode=String(c||'');return window.__shelbyPairCode;
  },digits),20000,'WhatsApp demorou para gerar o código');
  let code=formatPairCode(raw);
  for(let i=0;i<20&&!code;i++){await sleep(500);await readPairCode();code=pair_code;}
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
  restoreUntil=0; // QR emitido: sessão salva não restaurou, pode parear
  if(mode!=='qr')return; // guardado: aparece assim que clicar em QR Code
  qr=png;qr_created=pendingQr.created;identity='';status='qr_required';detail='Escaneie o código com o celular.';await heartbeat();
}
async function readQR(){
  let code;try{code=await withTimeout(client.getQrCode(),4000);}catch{return;}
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
  const saved=hasSavedSession();
  robotLog('info',saved?'Ligando o robô: restaurando a sessão salva…':'Ligando o robô: preparando conexão segura…');
  status='starting';detail=saved?RESTORE_DETAIL:'Preparando conexão segura…';await heartbeat();
  await acquireProfileLock();
  cleanStaleLock();
  if(saved)restoreUntil=Date.now()+90000;
  const generation=++epoch;
  const creating=wpp.create({session:SESSION_NAME,waitForLogin:false,headless:process.env.WA_HEADLESS!=='false',folderNameToken:data,logQR:false,disableWelcome:true,autoClose:0,whatsappVersion:'',
    catchQR:(...args)=>{captureQR(...args).catch(()=>{detail='Não foi possível preparar o QR Code.';});},
    statusFind:s=>{if(generation!==epoch||!enabled)return;if(['isLogged','inChat'].includes(s)){if(!qr)status='starting';detail='Verificando a conta vinculada…';inspectSoon();}else if(['notLogged','qrReadFail'].includes(s)){identity='';if(mode==='qr'){status='qr_required';detail='Aguardando leitura do QR Code.';}else if(mode==='idle'&&restoring()){status='starting';detail=RESTORE_DETAIL;}else if(mode==='idle'){status='unpaired';detail=IDLE_DETAIL;}}else if(['browserClose','disconnectedMobile','desconnectedMobile','serverClose'].includes(s)){status='offline';qr='';identity='';detail='Conexão interrompida. Clique em gerar QR Code para reconectar.';}heartbeat();},
    puppeteerOptions:{userDataDir:path.join(data,'browser'),executablePath:process.env.CHROME_BIN||undefined,args:process.env.WA_DOCKER==='true'?['--no-sandbox','--disable-setuid-sandbox']:[]}});
  try{client=await withTimeout(creating,75000,'WhatsApp demorou para abrir');}
  catch(e){creating.then(async late=>{try{await late.close();}catch{}}).catch(()=>{});releaseProfileLock();throw e;}
  client.onMessage(received);
  try{if(typeof client.onAnyMessage==='function')client.onAnyMessage(received);}catch{}
  try{client.onParticipantsChanged(robotParticipants);}catch{}
  client.onStateChange(s=>{if(generation!==epoch||!enabled)return;if(['UNPAIRED','UNPAIRED_IDLE'].includes(s)){identity='';if(mode==='qr')status='qr_required';else if(mode==='idle'&&restoring()){status='starting';detail=RESTORE_DETAIL;}else if(mode==='idle'){status='unpaired';detail=IDLE_DETAIL;}}else if(s==='CONNECTED'){if(!qr){status='starting';detail='Verificando autenticação da conta…';}inspectSoon();}else if(!qr){status='starting';}heartbeat();});
  await inspect();
}
let inspecting=false,inspectAgain=false,inspectTimer=null;
function inspectSoon(){
  // WhatsApp avisou que logou/conectou: confere já, sem esperar o ciclo
  // de controle, pro painel virar online em poucos segundos.
  if(inspectTimer)return;
  inspectTimer=setTimeout(()=>{inspectTimer=null;inspect(true).catch(()=>{});},250);
}
let lastInspectAt=0;
async function inspect(force=false){
  if(!client||!enabled)return;
  // Já conectado e estável: conferir a cada 10s basta; a cada 1,5s
  // disputava a página do WhatsApp Web com a resposta dos comandos.
  if(!force&&status==='connected'&&Date.now()-lastInspectAt<10000)return;
  if(inspecting){inspectAgain=true;return;}
  inspecting=true;lastInspectAt=Date.now();
  try{await inspectNow();}finally{inspecting=false;if(inspectAgain){inspectAgain=false;inspectSoon();}}
}
async function inspectNow(){
  const phone=await authenticatedAccount();
  if(phone){
    status='connected';qr='';qr_created=0;identity=phone;detail='Conta autenticada e disponível: '+phone;mode='idle';clearPair();restoreUntil=0;
    if(!wasConnected)robotLog('ok','Robô online agora. Pronto para responder nos grupos marcados.');
    await heartbeat(); // painel vira online já; salvar a sessão vem depois
    if(!wasConnected||Date.now()-lastTokenSave>300000)await saveSessionToken();
    wasConnected=true;
  }else if(mode==='idle'&&restoring()){
    // Deploy/restart com sessão salva: o WhatsApp ainda está restaurando.
    // Não mostrar "conectar" (clicar em QR/código aqui quebra a restauração).
    identity='';qr='';qr_created=0;status='starting';detail=RESTORE_DETAIL;
  }else if(mode==='code'){
    identity='';qr='';qr_created=0;
    await readPairCode();
    if(!pair_code){status='starting';detail='Gerando código de pareamento…';}
    else if(Date.now()/1000-pair_created>PAIR_TTL){clearPair();status='code_expired';detail='O código expirou. Gere um novo código.';}
    else{status='code_required';detail='Digite o código no WhatsApp do número final '+pair_phone.slice(-4)+'.';}
  }else if(mode==='idle'||(mode==='qr'&&Date.now()-qrStarted>QR_WINDOW)){
    wasConnected=false;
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
    await refreshRobotConfig(true);
    const commands=await backend('/internal/commands/whatsapp');
    for(const cmd of commands){
      let success=true,message='';
      try{
        if(cmd.action==='groups'){await syncGroups();message='Grupos sincronizados.';}else if(robot&&['pause','resume'].includes(cmd.action)){message=cmd.action==='resume'?'Robô retomado. Ele já volta a proteger os grupos.':'Robô pausado. Continua conectado, mas não age nos grupos.';}else if(robot&&cmd.action==='stop'){enabled=false;++epoch;qr='';qr_created=0;lastCode='';identity='';mode='idle';clearPair();status='stopped';detail='Robô parado pelo dono. Sessão preservada: é só ligar de novo.';await closeClient();message='Robô parado. Sessão preservada.';}else if(robot&&cmd.action==='restart'){enabled=true;++epoch;qr='';qr_created=0;lastCode='';mode='idle';clearPair();status='starting';detail='Reiniciando o robô…';await closeClient();await start();await inspect();message='Robô reiniciado.';}else if(['pause','resume'].includes(cmd.action)){attendance=cmd.action==='resume';message=attendance?'Atendimento ativado.':'Atendimento pausado. Conta preservada.';}else if(['disconnect','reset'].includes(cmd.action)){
          enabled=false;++epoch;qr='';qr_created=0;lastCode='';identity='';mode='idle';clearPair();status='disconnecting';await heartbeat();
          if(client){const old=client;client=null;try{if(await old.isAuthenticated())await old.logout();}finally{try{await withTimeout(old.close(),3500,'fechar');}catch{}}}
          releaseProfileLock();
          if(cmd.action==='reset'){for(const name of ['browser',SESSION_NAME,SESSION_NAME+'.data.json'])fs.rmSync(path.join(data,name),{recursive:true,force:true});}
          status='stopped';detail='Conta desconectada pelo administrador.';message='WhatsApp desconectado.';
        }else if((cmd.action==='pair'||cmd.action==='connect')&&restoring()&&hasSavedSession()){
          enabled=true;
          if(!client)await start();
          if(await authenticatedAccount()){await inspect();message='Conta já conectada.';}
          else{status='starting';detail=RESTORE_DETAIL;message='Reconectando a sessão salva. Aguarde alguns segundos, sem conectar de novo.';}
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
              detail='Pedindo um QR Code novo ao WhatsApp…';await heartbeat();
              try{await withTimeout(client.page.evaluate(async()=>{await window.WPP?.conn?.refreshQR?.();}),6000);}catch{}
              for(let i=0;i<20&&!qr;i++){await readQR();if(!qr)await sleep(500);}
            }
          }
          await inspect();message=status==='connected'?'Conta já conectada.':mode==='idle'?'Status atualizado.':'Novo QR Code solicitado. Aguarde a atualização.';
        }
      }catch{success=false;status='error';qr='';clearPair();detail=cmd.action==='pair'?'Não foi possível gerar o código. Confira o número (DDI+DDD) e tente de novo, ou use o QR Code.':'Não foi possível concluir a ação. Atualize a conexão e confira o serviço.';message=detail;if(cmd.action==='pair')mode='idle';}
      if(robot)robotLog(success?'ok':'error',(success?'Ação concluída: ':'Ação falhou: ')+(message||cmd.action));
      await heartbeat();await backend(`/internal/commands/whatsapp/${cmd.id}/ack`,{success,message});
    }
    if(enabled&&!client&&status==='starting'&&Date.now()-lastStartTry>15000){lastStartTry=Date.now();try{await start();}catch{status='error';detail='Não foi possível abrir o WhatsApp do robô. Toca em QR Code de novo em alguns segundos.';await heartbeat();}}
    if(!enabled){qr='';if(status!=='error'){status='stopped';if(/^Conta autenticada/.test(detail))detail='Robô parado/desativado no painel. Toque Ligar para voltar.';}await heartbeat();}
    else{await inspect();if(CONNECTION_ID&&status==='connected'&&Date.now()-lastGroupSync>300000){try{await syncGroups();}catch{console.warn('Grupos não atualizados; use Sincronizar grupos.');}}}
  }catch(e){console.warn('Controle WhatsApp: '+e.message);}
  finally{busy=false;}
}
setInterval(control,1500);setInterval(poll,2000);control();

for(const signal of ['SIGTERM','SIGINT'])process.on(signal,()=>{
  if(shuttingDown)return;shuttingDown=true;enabled=false;++epoch;
  const hard=setTimeout(()=>process.exit(0),7500);
  closeClient().catch(()=>{}).finally(()=>{clearTimeout(hard);process.exit(0);});
});
