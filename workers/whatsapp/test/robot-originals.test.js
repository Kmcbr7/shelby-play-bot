const test=require('node:test'),assert=require('node:assert'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),vm=require('node:vm');
function harness(robot,opts={}){
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-robots-')),sent=[],calls=[],unread=[],files=[],voices=[];
  const source=fs.readFileSync(path.join(__dirname,'../index.js'),'utf8')
    .replace(/setInterval\(control,\d+\);setInterval\(poll,2000\);control\(\);/,'')
    +'\nmodule.exports={robotReceived,robotUnreadScan,received,setup:(c,r)=>{client=c;robot=r;enabled=true;status="connected";}};';
  const sandbox={module:{exports:{}},require:n=>n==='qrcode'?{toDataURL:async()=>''}
    :n==='@wppconnect-team/wppconnect'?{}:n==='dotenv'?{config:()=>{}}
    :n==='./robot-originals'?require('../robot-originals')
    :n==='./downloads'?{...require('../downloads'),
      downloadMedia:async plan=>({buffer:Buffer.from('midia-'+plan.kind),size:11,
        filename:plan.kind==='audio'?'audio.mp3':'video.mp4',
        mime:plan.kind==='audio'?'audio/mpeg':'video/mp4'}),
      convertToMp3:async()=>({buffer:Buffer.from('mp3'),size:3,filename:'audio.mp3',mime:'audio/mpeg'}),
      searchYoutube:async q=>[{title:'Video '+q,url:'https://youtu.be/abc',duration:'3:00'}],
      synthesizeSpeech:async (text,opts)=>({buffer:Buffer.from('voz:'+((opts&&opts.profile)||'padrao')+':'+text),size:10,filename:'falar.ogg',mime:'audio/ogg'})}
    :require(n),
    process:{env:{WORKER_DATA:tmp,CONNECTION_ID:'9'},on:()=>{}},__dirname:path.join(__dirname,'..'),
    console,AbortSignal,Date,Buffer,setInterval:()=>{},setTimeout,clearTimeout,
    fetch:async(url,options)=>{
      const u=String(url);
      if(u.includes('/robot-ai')){
        const body=JSON.parse(options.body||'{}');
        return {ok:true,json:async()=>({ok:true,code:'ok',
          text:body.task==='transcribe'?'texto do audio':body.task==='ocr'?'texto da imagem':'resposta da IA: '+body.text})};
      }
      if(u.includes('geocoding-api'))return {ok:true,json:async()=>({results:[{name:'Goiania',admin1:'Goias',latitude:-16.68,longitude:-49.25}]})};
      if(u.includes('api.open-meteo'))return {ok:true,json:async()=>({current:{temperature_2m:31,relative_humidity_2m:40,weather_code:0,wind_speed_10m:10}})};
      if(u.includes('wikipedia'))return {ok:true,json:async()=>({title:'Brasil',extract:'Pais da America do Sul.',content_urls:{desktop:{page:'https://pt.wikipedia.org/wiki/Brasil'}}})};
      return {ok:true,json:async()=>({ok:true,config:{}})};
    }};
  vm.runInNewContext(source,sandbox);
  const client={
    sendText:async(peer,text,opts)=>{sent.push({peer,text,opts});},
    getGroupMembers:async()=>opts.members||[
      {id:{_serialized:'5562000000001@c.us'},isAdmin:true},
      {id:{_serialized:'5562000000002@c.us'}},
      {id:{_serialized:'5562000000003@c.us'}}],
    getPnLidEntry:async lid=>({phoneNumber:{_serialized:(opts.lidPhones||{})[lid]+'@c.us'}}),
    deleteMessage:async(peer,id)=>{calls.push(['delete',peer,id]);},
    removeParticipant:async(peer,target)=>{calls.push(['remove',peer,target]);},
    addParticipant:async(peer,target)=>{calls.push(['add',peer,target]);},
    setGroupProperty:async(peer,prop,value)=>{calls.push(['announcement',peer,value]);},
    getGroupInviteLink:async()=>'https://chat.whatsapp.com/ABC123',
    getAllUnreadMessages:async()=>unread,
    sendSeen:async(peer)=>{calls.push(['seen',peer]);},
    sendFile:async(peer,data,filename,caption)=>{files.push({peer,data,filename,caption});},
    sendVoice:async(peer,data)=>{voices.push({peer,data});},
    getMessageById:async id=>opts.quoted||null,
    decryptFile:async media=>(media&&media.bytes)||Buffer.from('video-bytes'),
    sendImage:async(peer,data,filename,caption)=>{files.push({peer,data,filename,caption});},
    sendImageAsSticker:async(peer,data)=>{files.push({peer,data,filename:'sticker.webp'});},
    sendVideoAsSticker:async(peer,data)=>{files.push({peer,data,filename:'sticker-video.webp'});},
    sendLocation:async(peer,lat,lon,title)=>{calls.push(['location',peer,lat,lon,title]);},
  };
  sandbox.module.exports.setup(client,robot);
  const msg=(body,extra={})=>({from:'120363000000000001@g.us',author:'5562000000001@c.us',
    body,type:'chat',isGroupMsg:true,id:{_serialized:'m'+Math.random()},
    sender:{pushname:'Dono',id:{_serialized:'5562000000001@c.us'}},...extra});
  return {api:sandbox.module.exports,sent,calls,unread,files,voices,msg,client,cleanup:()=>fs.rmSync(tmp,{recursive:true,force:true})};
}
const base={groups:['120363000000000001@g.us'],state:'running',antilink:true,welcome:true,
  antispam:false,interactions:true,owner_number:'5562000000001',settings:{}};

test('Akame responde o menu original com prefixo . (e ! continua valendo)',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    const firstParts=h.sent.length;
    assert.equal(firstParts,1,'menu original em um balão só');
    assert.match(h.sent.map(x=>x.text).join('\n'),/Menudono/);
    assert.match(h.sent.map(x=>x.text).join('\n'),/\.Menudono/);
    assert.doesNotMatch(h.sent.map(x=>x.text).join('\n'),/Shelby/);
    await h.api.robotReceived(h.msg('!menu'));
    assert.ok(h.sent.length>firstParts); // !menu também responde (não é a resposta anterior)
    assert.match(h.sent.slice(firstParts).map(x=>x.text).join('\n'),/\.Menudono/);
    const admStart=h.sent.length;
    await h.api.robotReceived(h.msg('.menuadm'));
    assert.match(h.sent.slice(admStart).map(x=>x.text).join('\n'),/Antiimg/);
    await h.api.robotReceived(h.msg('.grupo fechar'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',true]);
    await h.api.robotReceived(h.msg('.ban 5562000000002'));
    assert.equal(h.calls.at(-1)[0],'remove');
    await h.api.robotReceived(h.msg('.linkgp'));
    assert.match(h.sent.at(-1).text,/chat\.whatsapp\.com\/ABC123/);
  }finally{h.cleanup();}
});

test('Venom responde o menu original sem travas e comandos originais',async()=>{
  const h=harness({...base,profile:'venom',name:'Venom base',prefix:'!'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.match(h.sent.map(x=>x.text).join('\n'),/Venom Base V4/);
    assert.match(h.sent.map(x=>x.text).join('\n'),/Menu Grupos/);
    assert.doesNotMatch(h.sent.map(x=>x.text).join('\n'),/Travas|trava1|Shelby/);
    const venomParts=h.sent.length;
    await h.api.robotReceived(h.msg('#menu'));
    assert.match(h.sent.slice(venomParts).map(x=>x.text).join('\n'),/Venom Base V4/);
    await h.api.robotReceived(h.msg('!grupo abrir'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',false]);
    await h.api.robotReceived(h.msg('!calcular 2 + 2'));
    assert.match(h.sent.at(-1).text,/Resultado :\* 4/);
    // Anti-link original da Venom remove quem posta link sem ser admin.
    await h.api.robotReceived(h.msg('entra https://exemplo.com',{author:'5562000000002@c.us',
      sender:{pushname:'Membro',id:{_serialized:'5562000000002@c.us'}}}));
    assert.ok(h.calls.some(c=>c[0]==='remove'&&c[2]==='5562000000002@c.us'));
    assert.match(h.sent.at(-1).text,/Link Detectado/);
  }finally{h.cleanup();}
});

test('Akame antiga/custom e grupo não marcado: .menu responde o menu original',async()=>{
  // Perfil salvo como custom + prefixo antigo ! + grupo fora da lista:
  // era exatamente o silêncio do .menu em produção.
  const h=harness({...base,profile:'custom',name:'Akame',source_name:'AkameV10-Ofc.zip',
    prefix:'!',groups:['120363999999999999@g.us']});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    assert.ok(h.sent.length>=1);
    assert.match(h.sent.map(x=>x.text).join('\n'),/Menudono/);
    assert.doesNotMatch(h.sent.map(x=>x.text).join('\n'),/Robô de grupos Shelby/);
    // Comando de admin em grupo não marcado continua sem rodar.
    await h.api.robotReceived(h.msg('.grupo fechar'));
    assert.equal(h.calls.length,0);
  }finally{h.cleanup();}
});

test('Grupo marcado com ID em outro formato e admins travando: .menu responde',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'!',
    groups:['120363000000000001:12@g.us']});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    assert.ok(h.sent.length>=1);
    assert.match(h.sent.map(x=>x.text).join('\n'),/Menudono/);
  }finally{h.cleanup();}
});

test('Comando duplicado (evento + escuta dupla) responde uma vez só',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    const m=h.msg('.menu');
    await h.api.robotReceived(m);
    await h.api.robotReceived(m); // mesmo id: onAnyMessage repetindo
    const starts=h.sent.filter(x=>/AKAME|Menudono/.test(x.text));
    assert.ok(starts.length>=1);
    const partsOnce=h.sent.length;
    await h.api.robotReceived(m);
    assert.equal(h.sent.length,partsOnce);
    // menu longo vai em um balão só, dentro do limite seguro
    assert.equal(h.sent.length,1);
    assert.ok(h.sent[0].text.length<=20000);
    assert.ok(Buffer.byteLength(h.sent[0].text,'utf8')<=40000);
  }finally{h.cleanup();}
});

test('Texto em content (formato novo) e varredura de não lidas recuperam o comando',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    const m=h.msg('',{content:'.ping'});
    await h.api.robotReceived(m);
    assert.match(h.sent.at(-1).text,/Pong/);
  }finally{h.cleanup();}
});

test('Varredura de não lidas responde comando cujo evento não chegou',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    h.unread.push(h.msg('.ping',{t:Math.floor(Date.now()/1000)}));
    await h.api.robotUnreadScan();
    assert.match(h.sent.at(-1).text,/Pong/);
    assert.ok(h.calls.some(c=>c[0]==='seen'));
    // segunda varredura não repete (dedupe)
    const before=h.sent.length;
    await h.api.robotUnreadScan();
    assert.equal(h.sent.length,before);
  }finally{h.cleanup();}
});

test('WhatsApp recusa balão único: reserva em partes menores entrega o menu',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    // Reproduz a produção: robô online/admin, comando recebido, mas o
    // WhatsApp Web recusava cada parte de ~6 KB do menu original.
    h.client.sendText=async(peer,text,opts)=>{
      if(Buffer.byteLength(text,'utf8')>2400)throw Error('message too long');
      h.sent.push({peer,text,opts});
    };
    h.client.page={evaluate:async()=>{throw Error('WPP recusou');}};
    await h.api.robotReceived(h.msg('.menu'));
    assert.ok(h.sent.length>=5,'menu dividido em várias partes: '+h.sent.length);
    assert.ok(h.sent.every(x=>Buffer.byteLength(x.text,'utf8')<=2400));
    const joined=h.sent.map(x=>x.text).join('\n');
    assert.match(joined,/Menudono/);
    assert.match(joined,/Menucoins|Brincadeiras/);
  }finally{h.cleanup();}
});

test('Parte recusada é dividida e reenviada; fallback WPP também tenta',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    let wppTried=false;
    h.client.sendText=async(peer,text,opts)=>{
      if(text.length>500)throw Error('sendText recusou parte');
      h.sent.push({peer,text,opts});
    };
    h.client.page={evaluate:async(fn,peer,text)=>{
      wppTried=true;
      if(text.length>500)throw Error('WPP recusou parte');
      h.sent.push({peer,text,opts:undefined});
    }};
    await h.api.robotReceived(h.msg('.menuadm'));
    assert.ok(wppTried,'fallback WPP.chat foi tentado');
    assert.ok(h.sent.length>=3);
    assert.ok(h.sent.every(x=>x.text.length<=500));
    assert.match(h.sent.map(x=>x.text).join('\n'),/Antiimg/);
  }finally{h.cleanup();}
});

test('Erro getMeLidUserOrThrow (WA Web novo x WA-JS antigo): shim e .menu entrega',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  const previousWindow=global.window;
  try{
    // Reproduz produção 01:39: robô online/admin, comando recebido, envio
    // morria em UserPrefs.getMeLidUserOrThrow (removido do WhatsApp Web).
    const prefs={getMaybeMeLidUser:()=>({_serialized:'123456789012345@lid'})};
    global.window={WPP:{whatsapp:{UserPrefs:prefs}}};
    h.client.page={evaluate:async fn=>Function('window','return ('+fn.toString()+')()')(global.window)};
    let attempts=0;
    h.client.sendText=async(peer,text,opts)=>{
      attempts++;
      if(typeof prefs.getMeLidUserOrThrow!=='function')
        throw Error('n.UserPrefs.getMeLidUserOrThrow is not a function t.getMyUserLid');
      assert.equal(prefs.getMeLidUserOrThrow()._serialized,'123456789012345@lid');
      h.sent.push({peer,text,opts});
    };
    await h.api.robotReceived(h.msg('.menu'));
    assert.equal(h.sent.length,1,'menu original entregue em um balão só');
    assert.match(h.sent.map(x=>x.text).join('\n'),/Menudono/);
    assert.equal(typeof prefs.getMeLidUserOrThrow,'function');
    assert.ok(attempts>=h.sent.length);
  }finally{
    if(previousWindow===undefined)delete global.window;else global.window=previousWindow;
    h.cleanup();
  }
});

test('Dependência WPPConnect fixada em versão com WA-JS corrigido (nunca 2.4.1)',()=>{
  const pkg=require('../package.json');
  const version=pkg.dependencies['@wppconnect-team/wppconnect'];
  assert.notEqual(version,'2.4.1'); // versão comprometida (malware)
  const [major,minor,patch]=version.split('.').map(Number);
  assert.ok(major>2||(major===2&&(minor>4||(minor===4&&patch>=6))),
    'WPPConnect >= 2.4.6 (WA-JS >= 4.8.2, fallback getMaybeMeLidUser): '+version);
});

test('Lady V2 responde menus originais com prefixo # em balão único, sem +18',async()=>{
  const h=harness({...base,profile:'lady',name:'Lady V2',prefix:'#'});
  try{
    await h.api.robotReceived(h.msg('#menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Lady V2/);
    assert.match(h.sent[0].text,/#Menuadm/);
    assert.doesNotMatch(h.sent[0].text,/gerarcpf|cassino|Shelby/i);
    const admStart=h.sent.length;
    await h.api.robotReceived(h.msg('#menuadm'));
    assert.match(h.sent.slice(admStart).map(x=>x.text).join('\n'),/#antilink 1\/0/);
    const animeStart=h.sent.length;
    await h.api.robotReceived(h.msg('#menuanime'));
    const anime=h.sent.slice(animeStart).map(x=>x.text).join('\n');
    assert.match(anime,/#cosplay/);
    assert.doesNotMatch(anime,/Hentai|ahegao|pussy/i);
    await h.api.robotReceived(h.msg('#fechagp'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',true]);
    await h.api.robotReceived(h.msg('#abrirgp'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',false]);
    await h.api.robotReceived(h.msg('#antilink 0'));
    assert.match(h.sent.at(-1).text,/desativado/);
    await h.api.robotReceived(h.msg('#ban 5562000000002'));
    assert.equal(h.calls.at(-1)[0],'remove');
  }finally{h.cleanup();}
});

test('Lady antiga/custom: #menu responde o menu original dela, não o da Akame',async()=>{
  const h=harness({...base,profile:'custom',name:'Lady V2',source_name:'ladyv2.zip',
    prefix:'!',groups:['120363999999999999@g.us']});
  try{
    await h.api.robotReceived(h.msg('#menu'));
    assert.equal(h.sent.length,1);
    assert.match(h.sent[0].text,/Lady V2/);
    assert.doesNotMatch(h.sent[0].text,/Menudono.*Menuvip|Robô de grupos Shelby/);
  }finally{h.cleanup();}
});

test('Uzumaki V2 responde menus originais com prefixo ! em balão único',async()=>{
  const h=harness({...base,profile:'uzumaki',name:'Uzumaki V2',prefix:'!'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Uzumaki V2/);
    assert.match(h.sent[0].text,/!Menuadm/);
    assert.doesNotMatch(h.sent[0].text,/gerarcpf|cassino|Shelby/i);
    const admStart=h.sent.length;
    await h.api.robotReceived(h.msg('!menuadm'));
    assert.match(h.sent.slice(admStart).map(x=>x.text).join('\n'),/!antilink 1\/0/);
    const logosStart=h.sent.length;
    await h.api.robotReceived(h.msg('!menulogos'));
    assert.match(h.sent.slice(logosStart).map(x=>x.text).join('\n'),/MENU-LOGOS/);
    await h.api.robotReceived(h.msg('!fechagp'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',true]);
    await h.api.robotReceived(h.msg('!abrirgp'));
    assert.deepEqual(h.calls.at(-1),['announcement','120363000000000001@g.us',false]);
    await h.api.robotReceived(h.msg('!antilink 0'));
    assert.match(h.sent.at(-1).text,/desativado/);
    await h.api.robotReceived(h.msg('!ban 5562000000002'));
    assert.equal(h.calls.at(-1)[0],'remove');
  }finally{h.cleanup();}
});

test('Uzumaki antiga/custom: !menu responde o menu original dela, não o da Akame',async()=>{
  const h=harness({...base,profile:'custom',name:'Uzumaki V2',source_name:'UZUMAKI-V2.zip',
    prefix:'!',groups:['120363999999999999@g.us']});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,1);
    assert.match(h.sent[0].text,/Uzumaki V2/);
    assert.doesNotMatch(h.sent[0].text,/Menuvip|Robô de grupos Shelby/);
  }finally{h.cleanup();}
});

test('Dono/admin via LID: !antilink 1 da Uzumaki não é negado',async()=>{
  // Produção: dono admin do grupo, número dele configurado no painel, mas o
  // WhatsApp entrega o autor como LID e o robô respondia "só administradores".
  const lidPhones={'111111111111111@lid':'5562000000001',
    '222222222222222@lid':'5562000000002','333333333333333@lid':'5562000000003'};
  const members=[
    {id:{_serialized:'5562000000001@c.us'},isAdmin:true},
    {id:{_serialized:'5562000000002@c.us'},isAdmin:true},
    {id:{_serialized:'5562000000003@c.us'}}];
  // Dono cadastrado sem o 9: mesmo assim reconhece.
  const robot={...base,profile:'uzumaki',name:'Uzumaki V2',prefix:'!',
    antilink:false,owner_number:'556200000001'};
  const h=harness(robot,{members,lidPhones});
  try{
    const asLid=(lid,name)=>({author:lid,sender:{pushname:name,id:{_serialized:lid}}});
    await h.api.robotReceived(h.msg('!antilink 1',asLid('111111111111111@lid','Dono')));
    assert.match(h.sent.at(-1).text,/ativado/);
    assert.doesNotMatch(h.sent.at(-1).text,/administradores/);
    // Admin que não é o dono, também via LID.
    await h.api.robotReceived(h.msg('!antilink 1',asLid('222222222222222@lid','Admin')));
    assert.doesNotMatch(h.sent.at(-1).text,/só para administradores/);
    // Membro comum via LID continua negado.
    await h.api.robotReceived(h.msg('!antilink 1',asLid('333333333333333@lid','Membro')));
    assert.match(h.sent.at(-1).text,/só para administradores/);
    // Link do dono (LID) não é apagado pela proteção.
    robot.antilink=true;
    const before=h.calls.length;
    await h.api.robotReceived(h.msg('olha https://exemplo.com',asLid('111111111111111@lid','Dono')));
    assert.equal(h.calls.length,before);
  }finally{h.cleanup();}
});

test('Nome do dono configurado aparece nos menus e no infodono',async()=>{
  const h=harness({...base,profile:'venom',name:'Venom base',prefix:'!',owner_name:'Káryston'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.match(h.sent.at(-1).text,/Dono\s+: Káryston/);
    await h.api.robotReceived(h.msg('!infodono'));
    assert.match(h.sent.at(-1).text,/Dono do bot: Káryston/);
  }finally{h.cleanup();}
  const h2=harness({...base,profile:'lady',name:'Lady V2',prefix:'#',owner_name:'Káryston'});
  try{
    await h2.api.robotReceived(h2.msg('#menu'));
    assert.match(h2.sent.at(-1).text,/Káryston/);
    assert.doesNotMatch(h2.sent.at(-1).text,/\{owner\}/);
  }finally{h2.cleanup();}
});

test('Menu dono Uzumaki/Lady: antipv, fotobot e comandos legítimos respondem',async()=>{
  for(const [profile,prefix,name] of [['uzumaki','!','Uzumaki V2'],['lady','#','Lady V2']]){
    const robot={...base,profile,name,prefix,settings:{}};
    const h=harness(robot);
    try{
      h.client.decryptFile=async()=>Buffer.from([1,2,3]);
      h.client.setProfilePic=async()=>{h.calls.push(['profilepic']);};
      await h.api.robotReceived(h.msg(prefix+'antipv 1'));
      assert.match(h.sent.at(-1).text,/Antipv ativado/);
      assert.equal(robot.settings.antipv,true);
      await h.api.robotReceived(h.msg('',{caption:prefix+'fotobot',isMedia:true,type:'image',mimetype:'image/jpeg'}));
      assert.match(h.sent.at(-1).text,/Foto do bot atualizada/);
      assert.ok(h.calls.some(c=>c[0]==='profilepic'));
      await h.api.robotReceived(h.msg(prefix+'addpremium 5562000000002'));
      assert.match(h.sent.at(-1).text,/Adicionado/);
      await h.api.robotReceived(h.msg(prefix+'premiumlist'));
      assert.match(h.sent.at(-1).text,/5562000000002/);
      await h.api.robotReceived(h.msg(prefix+'delpremium 5562000000002'));
      await h.api.robotReceived(h.msg(prefix+'premiumlist'));
      assert.match(h.sent.at(-1).text,/vazia/);
      await h.api.robotReceived(h.msg(prefix+'listagp'));
      assert.match(h.sent.at(-1).text,/Grupos protegidos: 1/);
      await h.api.robotReceived(h.msg(prefix+'serpremium'));
      assert.match(h.sent.at(-1).text,/Premium ativado/);
      await h.api.robotReceived(h.msg(prefix+'bangp'));
      assert.match(h.sent.at(-1).text,/Grupo banido/);
      await h.api.robotReceived(h.msg(prefix+'ping'));
      assert.match(h.sent.at(-1).text,/Grupo banido/);
      await h.api.robotReceived(h.msg(prefix+'unbangp'));
      assert.match(h.sent.at(-1).text,/Grupo liberado/);
      // membro comum não usa menu dono
      await h.api.robotReceived(h.msg(prefix+'antipv 0',{author:'5562000000002@c.us',
        sender:{pushname:'Membro',id:{_serialized:'5562000000002@c.us'}}}));
      assert.match(h.sent.at(-1).text,/só do dono/);
    }finally{h.cleanup();}
  }
});

test('Menu dono Venom/Akame: fotobot e comandos legítimos respondem',async()=>{
  const venom={...base,profile:'venom',name:'Venom base',prefix:'!',settings:{}};
  const h=harness(venom);
  try{
    h.client.decryptFile=async()=>Buffer.from([1]);
    h.client.setProfilePic=async()=>{h.calls.push(['profilepic']);};
    await h.api.robotReceived(h.msg('',{caption:'!fotobot',isMedia:true,type:'image',mimetype:'image/jpeg'}));
    assert.match(h.sent.at(-1).text,/Foto do bot atualizada/);
    await h.api.robotReceived(h.msg('!privado'));
    assert.match(h.sent.at(-1).text,/privado/);
    await h.api.robotReceived(h.msg('!publico'));
    assert.match(h.sent.at(-1).text,/público/);
  }finally{h.cleanup();}
  const akame={...base,profile:'akame',name:'Akame',prefix:'.',settings:{}};
  const h2=harness(akame);
  try{
    await h2.api.robotReceived(h2.msg('.antiligar 1'));
    assert.match(h2.sent.at(-1).text,/antiligar ativado/);
    await h2.api.robotReceived(h2.msg('.blockcmdg ping'));
    assert.match(h2.sent.at(-1).text,/Comando bloqueado/);
    await h2.api.robotReceived(h2.msg('.listbcmdglobal'));
    assert.match(h2.sent.at(-1).text,/ping/);
    await h2.api.robotReceived(h2.msg('.unblockcmdg ping'));
    assert.match(h2.sent.at(-1).text,/Comando liberado/);
    await h2.api.robotReceived(h2.msg('.addvip 5562000000002'));
    await h2.api.robotReceived(h2.msg('.viplist'));
    assert.match(h2.sent.at(-1).text,/5562000000002/);
  }finally{h2.cleanup();}
});

test('Admin autorizado (aluguel) usa comandos sem ser admin do grupo',async()=>{
  const robot={...base,profile:'uzumaki',name:'Uzumaki V2',prefix:'!',antilink:false,
    authorized_admins:[{name:'Cliente',number:'5562000000007'}]};
  const h=harness(robot,{members:[{id:{_serialized:'5562000000001@c.us'},isAdmin:true}]});
  try{
    const as=(num,name)=>({author:num+'@c.us',sender:{pushname:name,id:{_serialized:num+'@c.us'}}});
    await h.api.robotReceived(h.msg('!antilink 1',as('5562000000007','Cliente')));
    assert.match(h.sent.at(-1).text,/ativado/);
    await h.api.robotReceived(h.msg('!antipv 1',as('5562000000007','Cliente')));
    assert.match(h.sent.at(-1).text,/Antipv ativado/);
    await h.api.robotReceived(h.msg('!antilink 1',as('5562000000008','Membro')));
    assert.match(h.sent.at(-1).text,/só para administradores/);
  }finally{h.cleanup();}
});

test('Velocidade: dono não consulta membros e lista de membros tem cache',async()=>{
  const h=harness({...base,profile:'uzumaki',name:'Uzumaki V2',prefix:'!'});
  try{
    let memberCalls=0;const original=h.client.getGroupMembers;
    h.client.getGroupMembers=async(...a)=>{memberCalls++;return original(...a);};
    await h.api.robotReceived(h.msg('!antilink 0')); // dono: sem getGroupMembers
    assert.match(h.sent.at(-1).text,/desativado/i);
    assert.equal(memberCalls,0,'comando do dono não pode esperar a lista de membros');
    const member={author:'5562000000002@c.us',sender:{pushname:'Membro',id:{_serialized:'5562000000002@c.us'}}};
    await h.api.robotReceived(h.msg('!listanegra',member)); // negado p/ membro
    assert.match(h.sent.at(-1).text,/administradores/i);
    await h.api.robotReceived(h.msg('!listban',member));
    assert.equal(memberCalls,1,'segundo comando usa o cache de membros');
    // Comandos locais que ficavam mudos agora respondem na hora.
    await h.api.robotReceived(h.msg('!configp'));
    assert.match(h.sent.at(-1).text,/Configuração/);
    await h.api.robotReceived(h.msg('!validarcpf 529.982.247-25'));
    assert.match(h.sent.at(-1).text,/válido/);
    await h.api.robotReceived(h.msg('!fazernick Shelby'));
    assert.match(h.sent.at(-1).text,/Shelby/);
    await h.api.robotReceived(h.msg('!addlistanegra 5562000000002'));
    assert.match(h.sent.at(-1).text,/Adicionado/);
    await h.api.robotReceived(h.msg('!listanegra'));
    assert.match(h.sent.at(-1).text,/5562000000002/);
    await h.api.robotReceived(h.msg('!play alguma musica')); // download ligado
    assert.match(h.sent.at(-1).text,/Baixando o áudio/);
    assert.equal(h.files.at(-1).filename,'audio.mp3');
  }finally{h.cleanup();}
});

test('Downloads: plano, limites e comandos play/tiktok/tomp3 ligados',async()=>{
  const dl=require('../downloads');
  assert.equal(dl.planDownload('play2','https://youtu.be/caBnnAcSqqA').kind,'audio');
  assert.equal(dl.planDownload('play','nome da musica').search,true);
  assert.equal(dl.planDownload('ytvideo','nome do video').kind,'video');
  assert.equal(dl.planDownload('tiktok','https://vm.tiktok.com/abc/').kind,'video');
  assert.equal(dl.planDownload('tiktok','sem link').error,'usage');
  assert.equal(dl.planDownload('playmp3','https://exemplo.com/x.mp3').error,'host');
  const args=dl.ytDlpArgs(dl.planDownload('play','musica'),'/tmp/media.%(ext)s');
  assert.ok(args.includes('--max-filesize')&&args.includes(String(dl.MAX_BYTES)));
  assert.ok(args.some(a=>/duration <= 900/.test(a)));
  assert.ok(args.includes('--audio-format')&&args.includes('mp3'));
  const vargs=dl.ytDlpArgs(dl.planDownload('tiktokvd','https://www.tiktok.com/@a/video/1'),'/tmp/media.%(ext)s');
  // Rede social sem duration no metadado: nada de --match-filter
  // (era ele que rejeitava reel do Instagram e saía sem baixar).
  assert.ok(!vargs.some(a=>/duration <=/.test(a)));
  assert.ok(vargs.some(a=>/width<=720/.test(a)));
  // downloadMedia com processo falso que cria o arquivo de saída
  const {EventEmitter}=require('node:events');
  const fakeSpawn=(command,cmdArgs)=>{
    const child=new EventEmitter();child.stdout=new EventEmitter();child.stderr=new EventEmitter();
    const template=cmdArgs[cmdArgs.indexOf('-o')+1];
    fs.writeFileSync(template.replace('%(ext)s','mp3'),Buffer.alloc(2048,1));
    setImmediate(()=>child.emit('close',0));
    return child;
  };
  const media=await dl.downloadMedia(dl.planDownload('play','musica'),{spawnImpl:fakeSpawn});
  assert.equal(media.filename,'audio.mp3');assert.equal(media.size,2048);
  // No grupo: play2 com link entrega áudio; tiktok sem link mostra exemplo;
  // tomp3 marcando vídeo converte e entrega MP3.
  const quoted={isMedia:true,type:'video',mimetype:'video/mp4'};
  const h=harness({...base,profile:'uzumaki',name:'Uzumaki V2',prefix:'!'},{quoted});
  try{
    await h.api.robotReceived(h.msg('!play2 https://youtu.be/caBnnAcSqqA'));
    assert.match(h.sent.at(-1).text,/Baixando o áudio/);
    assert.equal(h.files.at(-1).filename,'audio.mp3');
    assert.match(h.files.at(-1).data,/^data:audio\/mpeg;base64,/);
    await h.api.robotReceived(h.msg('!tiktokvd https://vm.tiktok.com/abc/'));
    assert.equal(h.files.at(-1).filename,'video.mp4');
    await h.api.robotReceived(h.msg('!tiktok'));
    assert.match(h.sent.at(-1).text,/link público do TikTok/);
    await h.api.robotReceived(h.msg('!tomp3',{quotedMsgObj:{id:{_serialized:'q1'}}}));
    assert.match(h.sent.at(-1).text,/Convertendo para MP3/);
    assert.equal(h.files.at(-1).filename,'audio.mp3');
  }finally{h.cleanup();}
});

test('Sakura Bot responde menus originais com prefixo . em balão único e rápido',async()=>{
  const h=harness({...base,profile:'sakura',name:'Sakura Bot',prefix:'.',owner_name:'Dono Teste'});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Sakura Bot/);
    assert.match(h.sent[0].text,/\.menuadm/);
    assert.doesNotMatch(h.sent[0].text,/vidporno|seradm|Shelby/i);
    await h.api.robotReceived(h.msg('.menuadm'));
    assert.match(h.sent.at(-1).text,/\.antilink/);
    await h.api.robotReceived(h.msg('.brincadeiras'));
    assert.match(h.sent.at(-1).text,/atropelar/);
    assert.doesNotMatch(h.sent.at(-1).text,/mamar|gozar/i);
    await h.api.robotReceived(h.msg('.antilink 1'));
    assert.match(h.sent.at(-1).text,/ativado/);
    await h.api.robotReceived(h.msg('.kick 5562000000002'));
    assert.equal(h.calls.at(-1)[0],'remove');
    await h.api.robotReceived(h.msg('.mutar 5562000000002'));
    assert.match(h.sent.at(-1).text,/mutado/);
    await h.api.robotReceived(h.msg('.piada'));
    assert.match(h.sent.at(-1).text,/matemática/);
    await h.api.robotReceived(h.msg('.baixaryt teste'));
    assert.match(h.sent.at(-1).text,/Baixando o áudio/);
  }finally{h.cleanup();}
});

test('Sakura antiga/custom: .menu responde o menu original dela',async()=>{
  const h=harness({...base,profile:'custom',name:'Sakura Bot',source_name:'SAKURA-BOT.zip',
    prefix:'!',groups:['120363999999999999@g.us']});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    assert.equal(h.sent.length,1);
    assert.match(h.sent[0].text,/Sakura Bot/);
    assert.doesNotMatch(h.sent[0].text,/Menuvip|Robô de grupos Shelby/);
  }finally{h.cleanup();}
});

test('Aleatory responde menus originais com prefixo ! em balão único',async()=>{
  const h=harness({...base,profile:'aleatory',name:'Aleatory Bot',prefix:'!',owner_name:'Dono Teste'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Aleatory Bot/);
    assert.match(h.sent[0].text,/!menuadm/);
    assert.doesNotMatch(h.sent[0].text,/transmitir|gerarcpf|cassino|Shelby/i);
    await h.api.robotReceived(h.msg('!menuadm'));
    assert.match(h.sent.at(-1).text,/!antilink/);
    await h.api.robotReceived(h.msg('!menudono'));
    assert.match(h.sent.at(-1).text,/!antipv/);
    assert.doesNotMatch(h.sent.at(-1).text,/transmitir|bcgp/);
    await h.api.robotReceived(h.msg('!antilink 1'));
    assert.match(h.sent.at(-1).text,/ativado/);
    await h.api.robotReceived(h.msg('!grupo f'));
    assert.match(h.sent.at(-1).text,/fechado/);
    await h.api.robotReceived(h.msg('!bateria'));
    assert.match(h.sent.at(-1).text,/online/);
    await h.api.robotReceived(h.msg('!playstore teste'));
    assert.match(h.sent.at(-1).text,/resposta da IA/);
  }finally{h.cleanup();}
});

test('Takeshi responde menus originais com prefixo / em balão único',async()=>{
  const h=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'/',owner_name:'Dono Teste'});
  try{
    await h.api.robotReceived(h.msg('/menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Takeshi Bot/);
    assert.match(h.sent[0].text,/\/menuadmin/);
    assert.doesNotMatch(h.sent[0].text,/\/exec|\/cep|setspiderapitoken|Shelby/i);
    await h.api.robotReceived(h.msg('/menuadmin'));
    assert.match(h.sent.at(-1).text,/\/antilink/);
    await h.api.robotReceived(h.msg('/antilink 1'));
    assert.match(h.sent.at(-1).text,/ativado/);
    await h.api.robotReceived(h.msg('/fechar'));
    assert.match(h.sent.at(-1).text,/fechado/);
    await h.api.robotReceived(h.msg('/abrir'));
    assert.match(h.sent.at(-1).text,/aberto/);
    await h.api.robotReceived(h.msg('/dado'));
    assert.match(h.sent.at(-1).text,/Saiu/);
    await h.api.robotReceived(h.msg('/gemini teste'));
    assert.match(h.sent.at(-1).text,/resposta da IA: teste/);
  }finally{h.cleanup();}
});

test('Aleatory/Takeshi antigos/custom respondem o menu original',async()=>{
  const a=harness({...base,profile:'custom',name:'Aleatory Bot',source_name:'aleatory.zip',prefix:'!'});
  try{await a.api.robotReceived(a.msg('!menu'));assert.match(a.sent[0].text,/Aleatory Bot/);}finally{a.cleanup();}
  const t=harness({...base,profile:'custom',name:'Takeshi Bot',source_name:'takeshi-bot.zip',prefix:'!'});
  try{await t.api.robotReceived(t.msg('/menu'));assert.match(t.sent[0].text,/Takeshi Bot/);}finally{t.cleanup();}
});


test('Sakura Bot V6 original responde menus ! em balão único, falar em áudio e sakura conversando',async()=>{
  const h=harness({...base,profile:'sakura_v6',name:'Sakura Bot V6',prefix:'!',owner_name:'Dono Teste',owner_number:'5562000000001'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,1,'menu original em um balão só');
    assert.match(h.sent[0].text,/Sakura Bot V6|SAKURA/i);
    assert.match(h.sent[0].text,/!falar/);
    assert.match(h.sent[0].text,/!sakura/);
    assert.doesNotMatch(h.sent[0].text,/cassino|pornhub|seradm|transmitir|puxadados|gerarcpf|hentai|Shelby/i);
    await h.api.robotReceived(h.msg('!menuadm'));
    assert.match(h.sent.at(-1).text,/!antilink/);
    await h.api.robotReceived(h.msg('!menulider'));
    assert.match(h.sent.at(-1).text,/!servip|!addvip|!numero-dono/i);
    assert.doesNotMatch(h.sent.at(-1).text,/transmitir|bcgp|seradm/i);
    await h.api.robotReceived(h.msg('!menuplay'));
    assert.match(h.sent.at(-1).text,/play|download/i);
    await h.api.robotReceived(h.msg('!figurinhas'));
    assert.match(h.sent.at(-1).text,/figurinha|sticker/i);
    await h.api.robotReceived(h.msg('!menulogos'));
    assert.match(h.sent.at(-1).text,/logo/i);
    await h.api.robotReceived(h.msg('!menuvip'));
    assert.match(h.sent.at(-1).text,/!Delete|!Lerfoto|!ping/i); assert.doesNotMatch(h.sent.at(-1).text,/!roubar/i);
    await h.api.robotReceived(h.msg('!antilink 1'));
    assert.match(h.sent.at(-1).text,/ativado|Ja esta ativado/i);
    await h.api.robotReceived(h.msg('!falar pt oi, tudo bem?'));
    assert.equal(h.voices.length,1,'falar soltou áudio de voz');
    assert.match(h.voices[0].data,/^data:audio\/ogg;base64,/);
    await h.api.robotReceived(h.msg('!sakura oi'));
    assert.match(h.sent.at(-1).text,/Sakura|menu/i);
    await h.api.robotReceived(h.msg('!playvoz teste'));
    assert.match(h.sent.at(-1).text,/Baixando|áudio|audio/i);
    assert.equal(h.files.at(-1).filename,'audio.mp3');
  }finally{h.cleanup();}
});

test('Sakura V6 antiga/custom do Scheyot responde o menu original dela',async()=>{
  const h=harness({...base,profile:'custom',name:'Sakura Bot V6',source_name:'sakura-botv6.9.5.zip',prefix:'!'});
  try{
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,1);
    assert.match(h.sent[0].text,/!falar|!menulider|SAKURA/i);
    assert.doesNotMatch(h.sent[0].text,/modobrincadeira|Robô de grupos Shelby/i);
  }finally{h.cleanup();}
});

test('Sakura V6 !divug: só o dono divulga (admin, autorizado e membro não)',async()=>{
  const members=[
    {id:{_serialized:'5562000000001@c.us'},isAdmin:true},
    {id:{_serialized:'5562000000002@c.us'}},
    {id:{_serialized:'5562000000004@c.us'},isAdmin:true},
    {id:{_serialized:'5562000000007@c.us'}}];
  const h=harness({...base,profile:'sakura_v6',name:'Sakura Bot V6',prefix:'!',
    owner_number:'5562000000001',settings:{},
    authorized_admins:[{name:'Cliente',number:'5562000000007'}]},{members});
  const as=(num,name)=>({author:num+'@c.us',sender:{pushname:name,id:{_serialized:num+'@c.us'}}});
  try{
    // Dono manda !divug sozinho: status + como ele usa, sem liberação
    // para membros nem pedido/aprovação.
    await h.api.robotReceived(h.msg('!divug'));
    assert.match(h.sent.at(-1).text,/Divulgação do grupo/);
    assert.match(h.sent.at(-1).text,/Só o dono divulga/);
    assert.doesNotMatch(h.sent.at(-1).text,/divug 1|aprovar|liberada para os membros/);
    // Membro, admin comum e admin autorizado tentando divulgar ou
    // configurar: aviso curto, nada é postado nem salvo.
    for(const [num,name] of [['5562000000002','Membro'],['5562000000004','Admin'],['5562000000007','Cliente']]){
      await h.api.robotReceived(h.msg('!divug meu canal https://exemplo.com',as(num,name)));
      assert.match(h.sent.at(-1).text,/Só o dono divulga/);
      await h.api.robotReceived(h.msg('!divug 1',as(num,name)));
      assert.match(h.sent.at(-1).text,/Só o dono divulga/);
      await h.api.robotReceived(h.msg('!divug apagar',as(num,name)));
      assert.match(h.sent.at(-1).text,/Só o dono divulga/);
    }
    assert.ok(!h.sent.some(x=>/DIVULGAÇÃO/.test(x.text)),'ninguém além do dono postou divulgação');
    // Dono salva texto oficial e posta; gpnovo posta com link do grupo.
    await h.api.robotReceived(h.msg('!divug Grupo novo de vendas, entra aí!'));
    assert.match(h.sent.at(-1).text,/DIVULGAÇÃO/);
    assert.match(h.sent.at(-1).text,/Grupo novo de vendas/);
    await h.api.robotReceived(h.msg('!divug gpnovo'));
    assert.match(h.sent.at(-1).text,/Grupo novo de vendas/);
    assert.match(h.sent.at(-1).text,/chat\.whatsapp\.com\/ABC123/);
    // 1/0/aprovar/recusar do dono não liberam ninguém: só status.
    for(const arg of ['1','0','aprovar','recusar']){
      await h.api.robotReceived(h.msg('!divug '+arg));
      assert.match(h.sent.at(-1).text,/Só o dono divulga/);
      assert.doesNotMatch(h.sent.at(-1).text,/liberada|Pedido de divulgação/);
    }
    // Mesmo depois disso, membro continua sem divulgar.
    await h.api.robotReceived(h.msg('!divug minha loja',as('5562000000002','Membro')));
    assert.match(h.sent.at(-1).text,/Só o dono divulga/);
    // Status mostra o texto oficial salvo; dono apaga e limpa.
    await h.api.robotReceived(h.msg('!divug',as('5562000000002','Membro')));
    assert.match(h.sent.at(-1).text,/Grupo novo de vendas/);
    await h.api.robotReceived(h.msg('!divug apagar'));
    assert.match(h.sent.at(-1).text,/apagada/);
    await h.api.robotReceived(h.msg('!divug'));
    assert.match(h.sent.at(-1).text,/nenhum salvo ainda/);
  }finally{h.cleanup();}
});

test('Motor compartilhado: IA, voz genérica, transcrever/OCR e avisos honestos (Takeshi .)',async()=>{
  const audio={isMedia:true,type:'audio',mimetype:'audio/ogg',bytes:Buffer.from('audio-bytes')};
  const h=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'.'},{quoted:audio});
  try{
    for(const cmd of ['claude','deepseek','gemini','gpt5mini','qwen37']){
      await h.api.robotReceived(h.msg('.'+cmd+' qual a capital do Brasil?'));
      assert.match(h.sent.at(-1).text,/resposta da IA: qual a capital/);
    }
    await h.api.robotReceived(h.msg('.transcrever',{quotedMsgObj:{id:{_serialized:'q1'}}}));
    assert.match(h.sent.at(-1).text,/Transcrição[\s\S]*texto do audio/);
    await h.api.robotReceived(h.msg('.flux um gato astronauta'));
    assert.match(h.sent.at(-1).text,/Geração de imagem por IA ainda não está ligada/);
    await h.api.robotReceived(h.msg('.removebg'));
    assert.match(h.sent.at(-1).text,/Tirar fundo/);
    await h.api.robotReceived(h.msg('.vozbolsonaro oi pessoal'));
    await h.api.robotReceived(h.msg('.vozisabela oi pessoal'));
    const voices=h.voices.map(v=>Buffer.from(v.data.split(',')[1],'base64').toString());
    assert.ok(voices.some(v=>v.includes('grave:oi pessoal')),'voz grave genérica');
    assert.ok(voices.some(v=>v.includes('feminina:oi pessoal')),'voz feminina genérica');
    await h.api.robotReceived(h.msg('.tts oi, tudo bem?'));
    assert.ok(h.voices.length>=3);
  }finally{h.cleanup();}
});

test('Motor compartilhado: canvas, logo, brat/ttp, sticker e pesquisas',async()=>{
  const {execFileSync}=require('node:child_process');
  const img=execFileSync('ffmpeg',['-y','-f','lavfi','-i','testsrc=s=320x240:d=1','-frames:v','1','-f','image2pipe','-vcodec','mjpeg','-'],{maxBuffer:1e7,stdio:['ignore','pipe','ignore']});
  const quoted={isMedia:true,type:'image',mimetype:'image/jpeg',bytes:img};
  const h=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'.'},{quoted});
  try{
    await h.api.robotReceived(h.msg('.blur',{quotedMsgObj:{id:{_serialized:'q1'}}}));
    assert.equal(h.files.at(-1).filename,'efeito.jpg');
    await h.api.robotReceived(h.msg('.rip',{quotedMsgObj:{id:{_serialized:'q1'}}}));
    assert.equal(h.files.at(-1).filename,'efeito.jpg');
    await h.api.robotReceived(h.msg('.lerfoto',{quotedMsgObj:{id:{_serialized:'q1'}}}));
    assert.match(h.sent.at(-1).text,/Texto da imagem[\s\S]*texto da imagem/);
    await h.api.robotReceived(h.msg('.brat Shelby'));
    assert.equal(h.files.at(-1).filename,'sticker.webp');
    await h.api.robotReceived(h.msg('.ttp Shelby'));
    assert.equal(h.files.at(-1).filename,'sticker.webp');
    await h.api.robotReceived(h.msg('.fakechat oi gente'));
    assert.equal(h.files.at(-1).filename,'arte.jpg');
    await h.api.robotReceived(h.msg('.iasticker Shelby'));
    assert.equal(h.files.at(-1).filename,'sticker.webp');
    await h.api.robotReceived(h.msg('.clima Goiania'));
    assert.match(h.sent.at(-1).text,/31°C/);
    await h.api.robotReceived(h.msg('.wikipedia Brasil'));
    assert.match(h.sent.at(-1).text,/America do Sul/);
    await h.api.robotReceived(h.msg('.ytsearch musica teste'));
    assert.match(h.sent.at(-1).text,/Video musica teste/);
    await h.api.robotReceived(h.msg('.ddd 62'));
    assert.match(h.sent.at(-1).text,/Goiania|Goiânia/);
    await h.api.robotReceived(h.msg('.horoscopo leao'));
    assert.match(h.sent.at(-1).text,/Leão|leao/);
  }finally{h.cleanup();}
});

test('Downloads sociais: Facebook, Instagram, TikTok, X, Pinterest (link público)',async()=>{
  const dl=require('../downloads');
  const u=host=>'https://'+host;
  assert.equal(dl.planDownload('facebook',u('www.'+['facebook','com'].join('.')+'/watch/?v=1')).platform,'facebook');
  assert.equal(dl.planDownload('instagram',u('www.'+['instagram','com'].join('.')+'/reel/abc/')).kind,'video');
  assert.equal(dl.planDownload('instagram_audio',u(['instagram','com'].join('.')+'/reel/abc/')).kind,'audio');
  assert.equal(dl.planDownload('xtwitter',u(['x','com'].join('.')+'/a/status/1')).platform,'twitter');
  assert.equal(dl.planDownload('pinterest',u('br.'+['pinterest','com'].join('.')+'/pin/1/')).platform,'pinterest');
  assert.equal(dl.planDownload('tiktokaudio',u('vm.'+['tiktok','com'].join('.')+'/abc/')).kind,'audio');
  assert.equal(dl.planDownload('facebook','sem link').error,'usage');
  assert.equal(dl.planDownload('facebook',u(['instagram','com'].join('.')+'/reel/abc/')).error,'host');
  assert.equal(dl.classifyDownloadError({stderr:'ERROR: login required, use cookies'}),'login');
  assert.equal(dl.classifyDownloadError({stderr:'ERROR: This account is private'}),'login');
  assert.equal(dl.classifyDownloadError({stderr:'ERROR: Requested format is not available'}),'format');
  assert.equal(dl.classifyDownloadError({stderr:'ERROR: File is larger than max-filesize'}),'too-big');
  // Instagram: reel/post/tv/share, rastreio fora, shortcode intacto.
  const ig=host=>u(host);
  assert.equal(dl.planDownload('instagram',ig('www.'+['instagram','com'].join('.')+'/reel/ABC123/?igsh=xyz&utm_source=share')).source,
    ig('www.'+['instagram','com'].join('.')+'/reel/ABC123/'));
  assert.equal(dl.planDownload('instavideo',ig(['instagram','com'].join('.')+'/share/rXYZ/')).platform,'instagram');
  assert.equal(dl.planDownload('instagram',ig('www.'+['instagram','com'].join('.')+'/p/ABC/')).kind,'video');
  const igArgs=dl.ytDlpArgs(dl.planDownload('instagram',ig('www.'+['instagram','com'].join('.')+'/reel/ABC/')),'/tmp/media.%(ext)s','fit',{impersonate:true});
  assert.ok(!igArgs.some(a=>/duration <=/.test(a)));
  assert.ok(igArgs.includes('--impersonate')&&igArgs.includes('--user-agent'));
  assert.ok(igArgs.some(a=>/width<=720/.test(a)&&/avc1/.test(a)));
  const smallArgs=dl.ytDlpArgs(dl.planDownload('instagram',ig('www.'+['instagram','com'].join('.')+'/reel/ABC/')),'/tmp/media.%(ext)s','small');
  assert.ok(smallArgs.some(a=>/width<=480/.test(a)));
  // Retry: formato grande demais -> tenta menor e entrega.
  const {EventEmitter}=require('node:events');let tries=0;
  const retrySpawn=(command,cmdArgs)=>{
    const child=new EventEmitter();child.stdout=new EventEmitter();child.stderr=new EventEmitter();
    tries++;
    if(cmdArgs[0]==='-v'){setImmediate(()=>{child.stdout.emit('data','30\n');child.emit('close',0);});return child;}
    if(tries===1){setImmediate(()=>{child.stderr.emit('data','ERROR: File is larger than max-filesize');child.emit('close',1);});return child;}
    const template=cmdArgs[cmdArgs.indexOf('-o')+1];
    fs.writeFileSync(template.replace('%(ext)s','mp4'),Buffer.alloc(4096,2));
    setImmediate(()=>child.emit('close',0));return child;
  };
  const retried=await dl.downloadMedia(dl.planDownload('instagram',ig('www.'+['instagram','com'].join('.')+'/reel/ABC/')),{spawnImpl:retrySpawn});
  assert.equal(retried.filename,'video.mp4');assert.ok(tries>=2);
  const h=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'.'});
  try{
    await h.api.robotReceived(h.msg('.facebook '+u('www.'+['facebook','com'].join('.')+'/watch/?v=1')));
    assert.equal(h.files.at(-1).filename,'video.mp4');
    await h.api.robotReceived(h.msg('.instagram '+u('www.'+['instagram','com'].join('.')+'/reel/abc/')));
    assert.equal(h.files.at(-1).filename,'video.mp4');
    await h.api.robotReceived(h.msg('.xtwitter '+u(['x','com'].join('.')+'/a/status/1')));
    assert.equal(h.files.at(-1).filename,'video.mp4');
    await h.api.robotReceived(h.msg('.pinterest '+u('br.'+['pinterest','com'].join('.')+'/pin/1/')));
    assert.equal(h.files.at(-1).filename,'video.mp4');
    await h.api.robotReceived(h.msg('.instagram'));
    assert.match(h.sent.at(-1).text,/link público do Instagram/);
    await h.api.robotReceived(h.msg('.facebook '+u(['instagram','com'].join('.')+'/reel/abc/')));
    assert.match(h.sent.at(-1).text,/não é do Facebook/);
  }finally{h.cleanup();}
});

test('Mesmo motor em outros robôs e fallback sem ficar mudo',async()=>{
  const akame=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    await akame.api.robotReceived(akame.msg('.gemini oi'));
    assert.match(akame.sent.at(-1).text,/resposta da IA: oi/);
    await akame.api.robotReceived(akame.msg('.scep 74000000'));
    assert.match(akame.sent.at(-1).text,/consulta de dados/);
  }finally{akame.cleanup();}
  const lady=harness({...base,profile:'lady',name:'Lady V2',prefix:'#'});
  try{
    await lady.api.robotReceived(lady.msg('#clima Goiania'));
    assert.match(lady.sent.at(-1).text,/31°C/);
    await lady.api.robotReceived(lady.msg('#cosplay'));
    assert.match(lady.sent.at(-1).text,/Banco de imagens/);
  }finally{lady.cleanup();}
  const sakura=harness({...base,profile:'sakura_v6',name:'Sakura Bot V6',prefix:'!'});
  try{
    await sakura.api.robotReceived(sakura.msg('!traduzir hello world'));
    assert.match(sakura.sent.at(-1).text,/resposta da IA: hello world/);
    await sakura.api.robotReceived(sakura.msg('!sakura qual a capital do Brasil?'));
    assert.match(sakura.sent.at(-1).text,/resposta da IA/);
  }finally{sakura.cleanup();}
  const fallback=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'.',commands:['comandoexterno']});
  try{
    await fallback.api.robotReceived(fallback.msg('.comandoexterno'));
    assert.match(fallback.sent.at(-1).text,/ainda não está ligado/);
  }finally{fallback.cleanup();}
});

test('Takeshi admin: warn, afk, autoresponder, agendar e setname',async()=>{
  const h=harness({...base,profile:'takeshi',name:'Takeshi Bot',prefix:'.'});
  try{
    await h.api.robotReceived(h.msg('.warn 5562000000002'));
    assert.match(h.sent.at(-1).text,/Aviso.*\(1\/3\)/);
    await h.api.robotReceived(h.msg('.unwarn 5562000000002'));
    assert.match(h.sent.at(-1).text,/\(0\/3\)/);
    await h.api.robotReceived(h.msg('.addautoresponder preco|Chama no privado'));
    assert.match(h.sent.at(-1).text,/Auto-responder salvo/);
    await h.api.robotReceived(h.msg('qual o preco disso?',{author:'5562000000002@c.us',
      sender:{pushname:'Membro',id:{_serialized:'5562000000002@c.us'}}}));
    assert.ok(h.sent.some(x=>/Chama no privado/.test(x.text)));
    await h.api.robotReceived(h.msg('.afk almoco'));
    assert.match(h.sent.at(-1).text,/está AFK/);
    await h.api.robotReceived(h.msg('cade voce?',{author:'5562000000002@c.us',
      sender:{pushname:'Membro',id:{_serialized:'5562000000002@c.us'}},
      mentionedJidList:['5562000000001@c.us']}));
    assert.ok(h.sent.some(x=>/está AFK: almoco/.test(x.text)));
    await h.api.robotReceived(h.msg('.agendarmensagem 30 reuniao as 20h'));
    assert.match(h.sent.at(-1).text,/agendada para daqui a 30 min/);
    await h.api.robotReceived(h.msg('.setname Takeshi Premium'));
    assert.match(h.sent.at(-1).text,/Takeshi Premium/);
  }finally{h.cleanup();}
});
