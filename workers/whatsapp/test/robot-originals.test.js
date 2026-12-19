const test=require('node:test'),assert=require('node:assert'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),vm=require('node:vm');
function harness(robot){
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-robots-')),sent=[],calls=[];
  const source=fs.readFileSync(path.join(__dirname,'../index.js'),'utf8')
    .replace(/setInterval\(control,\d+\);setInterval\(poll,2000\);control\(\);/,'')
    +'\nmodule.exports={robotReceived,setup:(c,r)=>{client=c;robot=r;enabled=true;}};';
  const sandbox={module:{exports:{}},require:n=>n==='qrcode'?{toDataURL:async()=>''}
    :n==='@wppconnect-team/wppconnect'?{}:n==='dotenv'?{config:()=>{}}
    :n==='./robot-originals'?require('../robot-originals'):require(n),
    process:{env:{WORKER_DATA:tmp,CONNECTION_ID:'9'},on:()=>{}},__dirname:path.join(__dirname,'..'),
    console,AbortSignal,Date,setInterval:()=>{},
    fetch:async(url,options)=>({ok:true,json:async()=>({ok:true,config:{}})})};
  vm.runInNewContext(source,sandbox);
  const client={
    sendText:async(peer,text,opts)=>{sent.push({peer,text,opts});},
    getGroupMembers:async()=>[
      {id:{_serialized:'5562000000001@c.us'},isAdmin:true},
      {id:{_serialized:'5562000000002@c.us'}},
      {id:{_serialized:'5562000000003@c.us'}}],
    deleteMessage:async(peer,id)=>{calls.push(['delete',peer,id]);},
    removeParticipant:async(peer,target)=>{calls.push(['remove',peer,target]);},
    addParticipant:async(peer,target)=>{calls.push(['add',peer,target]);},
    setGroupProperty:async(peer,prop,value)=>{calls.push(['announcement',peer,value]);},
    getGroupInviteLink:async()=>'https://chat.whatsapp.com/ABC123',
  };
  sandbox.module.exports.setup(client,robot);
  const msg=(body,extra={})=>({from:'120363000000000001@g.us',author:'5562000000001@c.us',
    body,type:'chat',isGroupMsg:true,id:{_serialized:'m'+Math.random()},
    sender:{pushname:'Dono',id:{_serialized:'5562000000001@c.us'}},...extra});
  return {api:sandbox.module.exports,sent,calls,msg,cleanup:()=>fs.rmSync(tmp,{recursive:true,force:true})};
}
const base={groups:['120363000000000001@g.us'],state:'running',antilink:true,welcome:true,
  antispam:false,interactions:true,owner_number:'5562000000001',settings:{}};

test('Akame responde o menu original com prefixo . (e ! continua valendo)',async()=>{
  const h=harness({...base,profile:'akame',name:'Akame',prefix:'.'});
  try{
    await h.api.robotReceived(h.msg('.menu'));
    assert.equal(h.sent.length,1);
    assert.match(h.sent.at(-1).text,/Menudono/);
    assert.match(h.sent.at(-1).text,/\.Menudono/);
    assert.doesNotMatch(h.sent.at(-1).text,/Shelby/);
    await h.api.robotReceived(h.msg('!menu'));
    assert.equal(h.sent.length,2); // !menu também responde (não é a resposta anterior)
    assert.match(h.sent.at(-1).text,/\.Menudono/);
    await h.api.robotReceived(h.msg('.menuadm'));
    assert.match(h.sent.at(-1).text,/Antiimg/);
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
    assert.match(h.sent.at(-1).text,/Venom Base V4/);
    assert.match(h.sent.at(-1).text,/Menu Grupos/);
    assert.doesNotMatch(h.sent.at(-1).text,/Travas|trava1|Shelby/);
    await h.api.robotReceived(h.msg('#menu'));
    assert.match(h.sent.at(-1).text,/Venom Base V4/);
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
    assert.equal(h.sent.length,1);
    assert.match(h.sent.at(-1).text,/Menudono/);
    assert.doesNotMatch(h.sent.at(-1).text,/Robô de grupos Shelby/);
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
    assert.equal(h.sent.length,1);
    assert.match(h.sent.at(-1).text,/Menudono/);
  }finally{h.cleanup();}
});
