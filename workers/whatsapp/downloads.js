'use strict';
// Downloads dos robôs (play/play2/.../tiktok/tomp3) com serviço próprio
// e gratuito: yt-dlp (pip, sem chave/API da base antiga) + ffmpeg.
// Limites pensados para o WhatsApp e para o servidor pequeno:
// áudio/vídeo até 16 MB, áudio até 15 min, vídeo até 10 min (480p),
// um download por vez no worker e prazo total de 2 minutos.
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {spawn}=require('node:child_process');

const MAX_BYTES=16*1024*1024;
const AUDIO_CMDS=new Set(['play','play2','play3','play4','playmp3','ytaudio','playaudio','ytmp3','tiktokaudio','playvoz','buscar','busque','itunes','tiktok_audio','instagram_audio','instaaudio','facebook_audio','twitter_audio']);
const VIDEO_CMDS=new Set(['playmp4','ytvideo','tiktok','tiktokvd','playvideo','ytmp4','tiktokvideo','tiktok_video','instagram_video','instavideo','facebook_video','twitter_video']);
const DOWNLOAD_CMDS=new Set([...AUDIO_CMDS,...VIDEO_CMDS,'tomp3']);
const YT_HOSTS=new Set(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtu.be','www.youtu.be']);
const TT_HOSTS=new Set(['tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','m.tiktok.com']);
const SOCIAL_HOSTS={
 instagram:new Set(['instagram.com','www.instagram.com']),
 facebook:new Set(['facebook.com','www.facebook.com','m.facebook.com','fb.watch']),
 twitter:new Set(['twitter.com','www.twitter.com','x.com','www.x.com']),
};
const SOCIAL_CMDS={instagram_video:'instagram',instagram_audio:'instagram',instavideo:'instagram',instaaudio:'instagram',facebook_video:'facebook',facebook_audio:'facebook',twitter_video:'twitter',twitter_audio:'twitter'};

function firstUrl(text){
  const m=String(text||'').match(/https?:\/\/[^\s]+/i);
  return m?m[0].replace(/[)>.,]+$/,''):'';
}
function hostOf(url){
  try{return new URL(url).hostname.toLowerCase();}catch{return '';}
}
// Monta o plano do comando ou devolve {error:'usage'|'host'} para o
// worker responder com exemplo, sem chamar serviço nenhum.
function planDownload(cmd,text){
  cmd=String(cmd||'').toLowerCase();
  if(!DOWNLOAD_CMDS.has(cmd))return null;
  const clean=String(text||'').trim();
  const url=firstUrl(clean);
  const kind=AUDIO_CMDS.has(cmd)||cmd==='tomp3'?'audio':'video';
  if(cmd==='tiktok'||cmd==='tiktokvd'||cmd==='tiktokaudio'||cmd==='tiktokvideo'||cmd==='tiktok_video'||cmd==='tiktok_audio'){
    if(!url)return {error:'usage',kind};
    if(!TT_HOSTS.has(hostOf(url)))return {error:'host',kind};
    return {cmd,kind,source:url,search:false};
  }
  if(SOCIAL_CMDS[cmd]){
    if(!url)return {error:'usage',kind};
    if(!SOCIAL_HOSTS[SOCIAL_CMDS[cmd]].has(hostOf(url)))return {error:'host',kind};
    return {cmd,kind,source:url,search:false};
  }
  if(url){
    const host=hostOf(url);
    if(!YT_HOSTS.has(host)&&!TT_HOSTS.has(host)&&!Object.values(SOCIAL_HOSTS).some(h=>h.has(host)))return {error:'host',kind};
    return {cmd,kind,source:url,search:false};
  }
  if(!clean)return {error:'usage',kind};
  // play/ytaudio/ytvideo aceitam nome da música/vídeo (busca no YouTube).
  return {cmd,kind,source:'ytsearch1:'+clean.slice(0,120),search:true,query:clean.slice(0,120)};
}
function ytDlpArgs(plan,outTemplate){
  const maxDuration=plan.kind==='audio'?900:600;
  const args=['--no-playlist','--no-warnings','--no-progress',
    '--socket-timeout','15','--retries','2','--fragment-retries','2',
    '--js-runtimes','node',
    '--max-filesize',String(MAX_BYTES),
    '--match-filter','duration <= '+maxDuration,
    '-o',outTemplate];
  if(plan.kind==='audio'){
    args.push('-f','bestaudio/best','-x','--audio-format','mp3','--audio-quality','128K');
  }else{
    args.push('-f','bv*[height<=480][ext=mp4]+ba[ext=m4a]/b[height<=480][ext=mp4]/b[height<=480]/b',
      '--merge-output-format','mp4');
  }
  args.push(plan.source);
  return args;
}
function runProcess(command,args,timeoutMs,spawnImpl,input){
  return new Promise((resolve,reject)=>{
    let child;
    try{child=(spawnImpl||spawn)(command,args,{stdio:[input===undefined?'ignore':'pipe','pipe','pipe']});if(input!==undefined&&child.stdin){child.stdin.end(input);}}
    catch(e){reject(e);return;}
    let out='',err='',done=false;
    const timer=setTimeout(()=>{
      if(done)return;done=true;
      try{child.kill('SIGKILL');}catch{}
      reject(Object.assign(Error('timeout'),{code:'timeout'}));
    },timeoutMs);
    if(timer.unref)timer.unref();
    child.stdout&&child.stdout.on('data',d=>{out=(out+d).slice(-4000);});
    child.stderr&&child.stderr.on('data',d=>{err=(err+d).slice(-4000);});
    child.on('error',e=>{if(done)return;done=true;clearTimeout(timer);reject(e);});
    child.on('close',code=>{
      if(done)return;done=true;clearTimeout(timer);
      if(code===0)resolve({out,err});
      else reject(Object.assign(Error('exit '+code),{code:'exit',stderr:err,stdout:out}));
    });
  });
}
// Baixa com yt-dlp para pasta temporária e devolve {buffer,filename,mime}.
// spawnImpl é injetável para teste; em produção usa o yt-dlp do venv
// (python -m yt_dlp) ou o binário yt-dlp, o que existir.
async function downloadMedia(plan,opts={}){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-dl-'));
  try{
    const template=path.join(dir,'media.%(ext)s');
    const args=ytDlpArgs(plan,template);
    const runners=opts.runners||[['yt-dlp',args],['python3',['-m','yt_dlp',...args]],['python',['-m','yt_dlp',...args]]];
    let lastErr=null;
    for(const [command,cmdArgs] of runners){
      try{await runProcess(command,cmdArgs,opts.timeoutMs||120000,opts.spawnImpl);lastErr=null;break;}
      catch(e){
        lastErr=e;
        if(e&&e.code!=='ENOENT')break; // achou o programa; erro é do download
      }
    }
    if(lastErr)throw lastErr;
    const files=fs.readdirSync(dir).filter(f=>f.startsWith('media.'));
    if(!files.length)throw Object.assign(Error('empty'),{code:'empty'});
    const file=path.join(dir,files[0]);
    const stat=fs.statSync(file);
    if(stat.size>MAX_BYTES)throw Object.assign(Error('too-big'),{code:'too-big'});
    if(stat.size<1024)throw Object.assign(Error('empty'),{code:'empty'});
    const ext=path.extname(files[0]).toLowerCase();
    return {buffer:fs.readFileSync(file),size:stat.size,
      filename:plan.kind==='audio'?'audio.mp3':'video'+(ext||'.mp4'),
      mime:plan.kind==='audio'?'audio/mpeg':'video/mp4'};
  }finally{
    try{fs.rmSync(dir,{recursive:true,force:true});}catch{}
  }
}
// tomp3 marcando vídeo/áudio: converte com ffmpeg (sem serviço externo).
async function convertToMp3(buffer,opts={}){
  if(!buffer||buffer.length>64*1024*1024)throw Object.assign(Error('too-big'),{code:'too-big'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-mp3-'));
  try{
    const input=path.join(dir,'input.bin'),output=path.join(dir,'audio.mp3');
    fs.writeFileSync(input,buffer);
    await runProcess(opts.ffmpeg||'ffmpeg',
      ['-y','-i',input,'-vn','-codec:a','libmp3lame','-b:a','128k','-fs',String(MAX_BYTES),output],
      opts.timeoutMs||60000,opts.spawnImpl);
    const stat=fs.statSync(output);
    if(stat.size<1024)throw Object.assign(Error('empty'),{code:'empty'});
    return {buffer:fs.readFileSync(output),size:stat.size,filename:'audio.mp3',mime:'audio/mpeg'};
  }finally{
    try{fs.rmSync(dir,{recursive:true,force:true});}catch{}
  }
}

// Falar (Sakura V6 !falar pt texto): voz local com espeak-ng + ffmpeg,
// sem API/chave externa. Texto vai por stdin (nunca vira argumento/comando).
const TTS_VOICES={pt:'pt-br',en:'en-us',es:'es',fr:'fr',de:'de',it:'it',ja:'ja'};
function parseSpeech(text){
  const clean=String(text||'').trim().replace(/^["“]|["”]$/g,'').trim();
  const m=clean.match(/^(pt|en|es|fr|de|it|ja)\b[\s:,-]*(.*)$/i);
  const lang=m?m[1].toLowerCase():'pt';
  const spoken=(m?m[2]:clean).trim().replace(/^["“]|["”]$/g,'').trim().slice(0,300);
  return {lang,voice:TTS_VOICES[lang],text:spoken};
}
async function synthesizeSpeech(text,opts={}){
  const parsed=parseSpeech(text);
  if(!parsed.text)throw Object.assign(Error('usage'),{code:'usage'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-tts-'));
  try{
    const wav=path.join(dir,'fala.wav'),mp3=path.join(dir,'fala.mp3');
    try{
      await runProcess(opts.espeak||'espeak-ng',
        ['-v',parsed.voice,'-s','165','-p','55','-w',wav,'--stdin'],
        opts.timeoutMs||30000,opts.spawnImpl,parsed.text);
    }catch(e){
      if(e&&e.code==='ENOENT')throw Object.assign(Error('tts-unavailable'),{code:'tts-unavailable'});
      throw e;
    }
    await runProcess(opts.ffmpeg||'ffmpeg',
      ['-y','-i',wav,'-vn','-codec:a','libmp3lame','-b:a','96k','-fs',String(MAX_BYTES),mp3],
      opts.timeoutMs||30000,opts.spawnImpl);
    const stat=fs.statSync(mp3);
    if(stat.size<512)throw Object.assign(Error('empty'),{code:'empty'});
    return {buffer:fs.readFileSync(mp3),size:stat.size,filename:'fala.mp3',mime:'audio/mpeg',lang:parsed.lang,text:parsed.text};
  }finally{try{fs.rmSync(dir,{recursive:true,force:true});}catch{}}
}
module.exports={DOWNLOAD_CMDS,AUDIO_CMDS,VIDEO_CMDS,MAX_BYTES,planDownload,ytDlpArgs,downloadMedia,convertToMp3,firstUrl,parseSpeech,synthesizeSpeech,TTS_VOICES};
