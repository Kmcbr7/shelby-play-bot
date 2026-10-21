const test=require('node:test');const assert=require('node:assert');const fs=require('node:fs');const path=require('node:path');const os=require('node:os');const vm=require('node:vm');
// v2.5.4: canais/newsletter, transmissões, status e grupos são ignorados; mídia nunca vai como base64 no texto.
function harness(){const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-received-'));const routes=[];const source=fs.readFileSync(path.join(__dirname,'../index.js'),'utf8').replace('setInterval(control,3000);setInterval(poll,2000);control();','')+'\nmodule.exports={received,ignoredChat,messageText,setup:c=>{client=c;enabled=true;}};';const sandbox={module:{exports:{}},require:n=>n==='qrcode'?{}:n==='@wppconnect-team/wppconnect'?{}:n==='dotenv'?{config:()=>{}}:require(n),process:{env:{WORKER_DATA:tmp},on:()=>{}},__dirname:path.join(__dirname,'..'),console,AbortSignal,Date,setInterval:()=>{},FormData,Blob,fetch:async(url,options)=>{routes.push({url,body:options&&options.body?JSON.parse(options.body):null});return {ok:true,json:async()=>({allowed:false})}}};vm.runInNewContext(source,sandbox);const api=sandbox.module.exports;api.setup({});return {api,routes,cleanup:()=>fs.rmSync(tmp,{recursive:true,force:true})};}
test('ignora newsletter, broadcast, status e grupos',async()=>{const h=harness();try{
 for(const id of ['120363337605066160@newsletter','status@broadcast','123@broadcast','5562@g.us'])assert.equal(h.api.ignoredChat(id),true);
 assert.equal(h.api.ignoredChat('5562999998888@c.us'),false);
 await h.api.received({from:'120363337605066160@newsletter',id:'n1',body:'Novidade',type:'chat'});
 assert.equal(h.routes.filter(r=>r.url.endsWith('/internal/events')).length,0);
}finally{h.cleanup();}});
test('mídia envia legenda e tipo, nunca o base64',async()=>{const h=harness();try{
 const blob='/9j/'+'A'.repeat(5000);
 assert.deepEqual(JSON.parse(JSON.stringify(h.api.messageText({type:'image',isMedia:true,body:blob,caption:'meu erro'}))),{text:'meu erro',media:'image'});
 assert.deepEqual(JSON.parse(JSON.stringify(h.api.messageText({type:'ptt',isMedia:true,body:'T2dnUw'+'A'.repeat(900)}))),{text:'',media:'audio'});
 assert.deepEqual(JSON.parse(JSON.stringify(h.api.messageText({type:'chat',body:'Olá'}))),{text:'Olá',media:''});
 await h.api.received({from:'5562999998888@c.us',id:'m1',body:blob,type:'image',isMedia:true});
 const ev=h.routes.find(r=>r.url.endsWith('/internal/events'));
 assert.ok(ev);assert.equal(ev.body.text,'');assert.equal(ev.body.media,'image');assert.ok(!JSON.stringify(ev.body).includes('/9j/'));
}finally{h.cleanup();}});
