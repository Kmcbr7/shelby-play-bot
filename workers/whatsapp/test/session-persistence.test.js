const test=require('node:test'),assert=require('node:assert'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),vm=require('node:vm');

// Deploy não pode derrubar a sessão: perfil + token ficam no WORKER_DATA
// (volume), o token é regravado fresco, a volta mostra "reconecando a
// sessão salva" em vez de pedir QR, e fechar salva antes de fechar.
function harness({savedToken=true}={}){
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-session-'));
  const tokenPath=path.join(tmp,'shelby-account-9.data.json');
  if(savedToken)fs.writeFileSync(tokenPath,JSON.stringify({WABrowserId:'velho'}));
  const reports=[],handlers={};let auth=null,closed=false,exits=0,createOptions=null;
  const fakeClient={
    onMessage:()=>{},onParticipantsChanged:()=>{},onStateChange:()=>{},
    page:{evaluate:async()=>auth,isClosed:()=>false},
    isAuthenticated:async()=>Boolean(auth&&auth.authenticated),
    isMainReady:async()=>Boolean(auth&&auth.ready),
    getWid:async()=>auth&&auth.wid,
    getQrCode:async()=>null,
    getSessionTokenBrowser:async()=>({WABrowserId:'novo',WASecretBundle:'segredo',WAToken1:'a',WAToken2:'b'}),
    close:async()=>{closed=true;},
  };
  const source=fs.readFileSync(path.join(__dirname,'../index.js'),'utf8')
    .replace(/setInterval\(control,\d+\);setInterval\(poll,2000\);control\(\);/,'')
    +'\nmodule.exports={start,inspect,closeClient,saveSessionToken,hasSavedSession,captureQR,state:()=>({status,detail,restoring:restoring()})};';
  const sandbox={module:{exports:{}},require:n=>n==='qrcode'?{toDataURL:async()=>'data:image/png;base64,aGVsbG8='}
    :n==='@wppconnect-team/wppconnect'?{create:async options=>{createOptions=options;return fakeClient;}}
    :n==='dotenv'?{config:()=>{}}
    :n==='./robot-originals'?require('../robot-originals'):n==='./downloads'?require('../downloads'):require(n),
    process:{env:{WORKER_DATA:tmp,CONNECTION_ID:'9',WA_SESSION:'shelby-account-9'},
      on:(signal,fn)=>{handlers[signal]=fn;},exit:()=>{exits++;},pid:12345},
    __dirname:path.join(__dirname,'..'),console,AbortSignal,Date,
    setInterval:()=>({unref(){}}),clearInterval:()=>{},setTimeout,clearTimeout,
    fetch:async(url,options)=>{if(options&&options.body)reports.push(JSON.parse(options.body));
      return {ok:true,json:async()=>({enabled:true,attendance:false,marketing:false,purpose:'robots',robot:{groups:[]}})};}};
  vm.runInNewContext(source,sandbox);
  return {api:sandbox.module.exports,tmp,tokenPath,reports,handlers,
    setAuth:v=>{auth=v;},closed:()=>closed,exits:()=>exits,options:()=>createOptions,
    cleanup:()=>fs.rmSync(tmp,{recursive:true,force:true})};
}
const tick=()=>new Promise(r=>setTimeout(r,30));

test('sessão salva no volume: volta do deploy reconecta sem pedir QR e regrava o token',async()=>{
  const h=harness();
  try{
    assert.equal(h.api.hasSavedSession(),true);
    await h.api.start(); // WhatsApp ainda restaurando, sem autenticação ainda
    assert.equal(h.options().session,'shelby-account-9');
    assert.equal(h.options().folderNameToken,h.tmp); // token dentro do volume
    assert.equal(h.options().puppeteerOptions.userDataDir,path.join(h.tmp,'browser'));
    let state=h.api.state();
    assert.equal(state.status,'starting');
    assert.match(state.detail,/Reconectando a sessão salva/);
    // Restauração conclui: conecta sozinho e o token velho é substituído.
    h.setAuth({authenticated:true,ready:true,wid:'5562000000009@c.us'});
    await h.api.inspect();
    state=h.api.state();
    assert.equal(state.status,'connected');
    const token=JSON.parse(fs.readFileSync(h.tokenPath,'utf8'));
    assert.equal(token.WABrowserId,'novo');
    assert.equal(fs.statSync(h.tokenPath).mode&0o777,0o600);
  }finally{h.cleanup();}
});

test('QR emitido durante a restauração encerra a espera (sessão realmente caiu)',async()=>{
  const h=harness();
  try{
    await h.api.start();
    assert.equal(h.api.state().restoring,true);
    await h.api.captureQR('','','0','2@qr-code-emitido-pelo-whatsapp');
    assert.equal(h.api.state().restoring,false);
    await h.api.inspect();
    assert.equal(h.api.state().status,'unpaired');
  }finally{h.cleanup();}
});

test('fechar (stop/deploy) salva o token fresco antes de fechar e solta a trava do perfil',async()=>{
  const h=harness();
  try{
    await h.api.start();
    h.setAuth({authenticated:true,ready:true,wid:'5562000000009@c.us'});
    await h.api.inspect();
    fs.writeFileSync(h.tokenPath,JSON.stringify({WABrowserId:'velho'}));
    await h.api.closeClient();
    assert.equal(h.closed(),true);
    assert.equal(JSON.parse(fs.readFileSync(h.tokenPath,'utf8')).WABrowserId,'novo');
    assert.equal(fs.existsSync(path.join(h.tmp,'.browser-lock')),false);
  }finally{h.cleanup();}
});

test('SIGTERM do deploy salva a sessão, fecha e sai sem esperar o SIGKILL',async()=>{
  const h=harness();
  try{
    await h.api.start();
    h.setAuth({authenticated:true,ready:true,wid:'5562000000009@c.us'});
    await h.api.inspect();
    fs.writeFileSync(h.tokenPath,JSON.stringify({WABrowserId:'velho'}));
    h.handlers.SIGTERM();
    await tick();await tick();
    assert.equal(JSON.parse(fs.readFileSync(h.tokenPath,'utf8')).WABrowserId,'novo');
    assert.equal(h.closed(),true);
    assert.equal(h.exits(),1);
  }finally{h.cleanup();}
});

test('trava de perfil velha (container anterior morto) não bloqueia a volta',async()=>{
  const h=harness();
  try{
    const lock=path.join(h.tmp,'.browser-lock');
    fs.mkdirSync(lock);
    const beat=path.join(lock,'heartbeat');
    fs.writeFileSync(beat,'1');
    const old=new Date(Date.now()-60000);
    fs.utimesSync(beat,old,old);
    await h.api.start();
    assert.equal(h.api.state().status,'starting');
    await h.api.closeClient();
  }finally{h.cleanup();}
});

test('WhatsApp avisou que logou: vira connected sozinho, sem esperar o ciclo',async()=>{
  const h=harness();
  try{
    await h.api.start();
    assert.equal(h.api.state().status,'starting');
    // Dono digitou o código no celular: o WhatsApp avisa isLogged e o
    // worker confere na hora (inspectSoon), sem ninguém apertar atualizar.
    h.setAuth({authenticated:true,ready:true,wid:'5562000000009@c.us'});
    h.options().statusFind('isLogged');
    await new Promise(r=>setTimeout(r,600));
    assert.equal(h.api.state().status,'connected');
    assert.ok(h.reports.some(r=>r.status==='connected'));
  }finally{h.cleanup();}
});
