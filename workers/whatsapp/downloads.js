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
const AUDIO_CMDS=new Set(['play','play2','play3','play4','playmp3','ytaudio','playaudio','play_audio','ytmp3','tiktokaudio','tiktokaud','playvoz','buscar','busque','itunes','tiktok_audio','instagram_audio','instaaudio','facebook_audio','twitter_audio','playmix','audiomeme','baixaryt','playmusic','playdoc','soundcloud','threads_audio','kwai_audio']);
const VIDEO_CMDS=new Set(['playmp4','ytvideo','tiktok','tiktokvd','playvideo','play_video','playvd','ytmp4','tiktokvideo','tiktok_video','instagram_video','instavideo','facebook_video','twitter_video','playvid','facebook','instagram','xtwitter','twitter','pinterest','pinterestvid','pintereste','baixartiktok','facemp4','threads','kwai','multidl','videourl','mediafire','googledrive','mega','tiktokad']);
const DOWNLOAD_CMDS=new Set([...AUDIO_CMDS,...VIDEO_CMDS,'tomp3']);
const YT_HOSTS=new Set(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtu.be','www.youtu.be']);
const TT_HOSTS=new Set(['tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','m.tiktok.com']);
// Redes sociais: só link público colado no comando, sem login/cookie de
// conta e sem burlar privado/pago. Se a rede exigir login ou bloquear,
// o erro vira aviso claro no grupo (classifyDownloadError).
const D=(a,b)=>a+'.'+b;
const SOCIAL_HOSTS={
 instagram:[D('instagram','com')],facebook:[D('facebook','com'),D('fb','watch'),D('fb','com')],
 twitter:[D('twitter','com'),D('x','com')],pinterest:[D('pinterest','com'),D('pin','it')],
 tiktok:[D('tiktok','com')],threads:[D('threads','net'),D('threads','com')],
 kwai:[D('kwai','com'),D('kw','ai')],soundcloud:[D('soundcloud','com')],
 mediafire:[D('mediafire','com')],googledrive:['drive.'+D('google','com')],
 mega:[D('mega','nz')],
};
function hostMatches(host,bases){return bases.some(b=>host===b||host.endsWith('.'+b));}
function classifyDownloadError(e){
  const raw=String((e&&e.stderr)||(e&&e.stdout)||(e&&e.message)||e||'').toLowerCase();
  if(e&&e.code==='timeout')return 'timeout';
  if(/does not pass filter/.test(raw))return 'too-long';
  if(/file is larger|max-filesize|too large/.test(raw))return 'too-big';
  if(/requested format is not available|no video formats|format is not available|impersonate/.test(raw))return 'format';
  if(/private|privado|login required|log in|sign in|cookies|authentication|age-restricted|not available|unavailable/.test(raw))return 'login';
  if(/certificate|ssl|timed out|timeout|connection|network|eof occurred|403|forbidden|rate.?limit|too many requests|blocked/.test(raw))return 'network';
  return (e&&e.code)||'exit';
}
// Limpa rastreio do link sem quebrar o código do post/reel/share.
function normalizeSocialUrl(platform,url){
  try{
    const u=new URL(url);
    if(platform==='instagram'){
      u.protocol='https:';u.hostname='www.'+D('instagram','com');
      u.pathname=u.pathname.replace(/\/+$/,'')+'/';u.search='';u.hash='';
      return u.toString();
    }
    for(const k of [...u.searchParams.keys()])
      if(/^(utm_|igsh|fbclid|gclid|si$|feature$|_rdr|_t$)/.test(k))u.searchParams.delete(k);
    u.hash='';
    return u.toString();
  }catch{return url;}
}
const SOCIAL_CMDS={instagram:'instagram',instagram_video:'instagram',instagram_audio:'instagram',instavideo:'instagram',instaaudio:'instagram',facebook:'facebook',facebook_video:'facebook',facebook_audio:'facebook',xtwitter:'twitter',twitter:'twitter',twitter_video:'twitter',twitter_audio:'twitter',pinterest:'pinterest',pinterestvid:'pinterest',pintereste:'pinterest',threads:'threads',threads_audio:'threads',kwai:'kwai',kwai_audio:'kwai',soundcloud:'soundcloud',mediafire:'mediafire',googledrive:'googledrive',mega:'mega'};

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
  if(['tiktok','tiktokvd','tiktokaudio','tiktokvideo','tiktok_video','tiktok_audio','tiktokad','baixartiktok'].includes(cmd)){
    if(!url)return {error:'usage',kind,platform:'tiktok'};
    if(!hostMatches(hostOf(url),SOCIAL_HOSTS.tiktok))return {error:'host',kind,platform:'tiktok'};
    return {cmd,kind,source:normalizeSocialUrl('tiktok',url),search:false,platform:'tiktok'};
  }
  if(SOCIAL_CMDS[cmd]){
    const platform=SOCIAL_CMDS[cmd];
    if(!url)return {error:'usage',kind,platform};
    if(!hostMatches(hostOf(url),SOCIAL_HOSTS[platform]))return {error:'host',kind,platform};
    return {cmd,kind,source:normalizeSocialUrl(platform,url),search:false,platform};
  }
  if(cmd==='multidl'){
    if(!url)return {error:'usage',kind,platform:'social'};
    const host=hostOf(url);
    const platform=Object.keys(SOCIAL_HOSTS).find(k=>hostMatches(host,SOCIAL_HOSTS[k]));
    if(!platform&&!YT_HOSTS.has(host))return {error:'host',kind,platform:'social'};
    return {cmd,kind,source:normalizeSocialUrl(platform||'youtube',url),search:false,platform:platform||'youtube'};
  }
  if(url){
    const host=hostOf(url);
    const platform=Object.keys(SOCIAL_HOSTS).find(k=>hostMatches(host,SOCIAL_HOSTS[k]));
    if(!YT_HOSTS.has(host)&&!platform)return {error:'host',kind,platform:'youtube'};
    return {cmd,kind,source:normalizeSocialUrl(platform||'youtube',url),search:false,platform:platform||'youtube'};
  }
  if(!clean)return {error:'usage',kind};
  // play/ytaudio/ytvideo aceitam nome da música/vídeo (busca no YouTube).
  return {cmd,kind,source:'ytsearch1:'+clean.slice(0,120),search:true,query:clean.slice(0,120)};
}
const BROWSER_UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
function ytDlpArgs(plan,outTemplate,variant='fit',opts={}){
  const maxDuration=plan.kind==='audio'?900:600;
  const social=plan.platform&&plan.platform!=='youtube';
  const args=['--no-playlist','--no-warnings','--no-progress','--no-mtime',
    '--socket-timeout','20','--retries','3','--fragment-retries','3',
    '--concurrent-fragments','1','--js-runtimes','node',
    '--max-filesize',String(variant==='any'?64*1024*1024:MAX_BYTES),
    '-o',outTemplate];
  // Rede social (Instagram/Facebook/X/...): o metadado muitas vezes vem
  // SEM duration e o --match-filter rejeita o vídeo (yt-dlp sai 0 sem
  // baixar nada). Duração é conferida depois, com ffprobe.
  if(!social)args.push('--match-filter','duration <= '+maxDuration);
  if(social){
    args.push('--user-agent',BROWSER_UA,
      '--add-header','Accept-Language:pt-BR,pt;q=0.9,en;q=0.8');
    const root={instagram:'https://www.'+D('instagram','com')+'/',facebook:'https://www.'+D('facebook','com')+'/'};
    if(root[plan.platform])args.push('--add-header','Referer:'+root[plan.platform]);
    if(opts.impersonate)args.push('--impersonate','chrome');
  }
  if(plan.kind==='audio'){
    args.push('-f',variant==='small'?'worstaudio/bestaudio/best':'bestaudio/best',
      '-x','--audio-format','mp3','--audio-quality','128K');
  }else if(variant==='small'){
    // Reel vertical: largura é a medida certa (720x1280 tem height 1280).
    args.push('-f','b[ext=mp4][width<=480]/b[ext=mp4][height<=480]/bv*[width<=480][ext=mp4]+ba[ext=m4a]/worst[ext=mp4]/worst',
      '--merge-output-format','mp4');
  }else if(variant==='any'){
    args.push('-f','b[ext=mp4]/b/worst[ext=mp4]/worst','--merge-output-format','mp4');
  }else{
    args.push('-f','b[ext=mp4][vcodec^=avc1][width<=720]/b[ext=mp4][vcodec^=avc1]/b[ext=mp4][width<=720]/b[ext=mp4][height<=720]/b[ext=mp4]/bv*[width<=720][ext=mp4]+ba[ext=m4a]/bv*[height<=720][ext=mp4]+ba[ext=m4a]/b',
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
async function probeMedia(file,opts={}){
  try{
    const {out}=await runProcess(opts.ffprobe||'ffprobe',
      ['-v','error','-select_streams','v:0','-show_entries','stream=codec_name',
       '-show_entries','format=duration','-of','csv=p=0',file],15000,opts.spawnImpl);
    const parts=out.trim().split(/\s+/);
    const d=parseFloat(parts[parts.length-1]);
    return {duration:Number.isFinite(d)?d:0,codec:parts[0]||''};
  }catch{return {duration:0,codec:''};}
}
async function downloadMedia(plan,opts={}){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-dl-'));
  try{
    const template=path.join(dir,'media.%(ext)s');
    // Tentativas progressivas: formato que cabe -> menor -> qualquer um
    // (transcodifica pra caber). Instagram/Facebook tentam impersonate
    // de navegador primeiro; se não estiver disponível, cai pro normal.
    const attempts=[];
    if(plan.platform==='instagram'||plan.platform==='facebook')
      attempts.push({variant:'fit',impersonate:true});
    attempts.push({variant:'fit'},{variant:'small'});
    if(plan.kind==='video')attempts.push({variant:'any'});
    let lastErr=null,file=null;
    for(const att of attempts){
      for(const f of fs.readdirSync(dir))try{fs.rmSync(path.join(dir,f),{force:true});}catch{}
      const args=ytDlpArgs(plan,template,att.variant,att);
      const runners=opts.runners||[['yt-dlp',args],['python3',['-m','yt_dlp',...args]],['python',['-m','yt_dlp',...args]]];
      let err=null,stdout='';
      for(const [command,cmdArgs] of runners){
        try{const r=await runProcess(command,cmdArgs,opts.timeoutMs||120000,opts.spawnImpl);stdout=(r&&r.out)||'';err=null;break;}
        catch(e){err=e;if(e&&e.code!=='ENOENT')break;}
      }
      if(!err){
        const files=fs.readdirSync(dir).filter(f=>f.startsWith('media.')&&!f.endsWith('.part'));
        if(files.length){file=path.join(dir,files.sort()[0]);lastErr=null;break;}
        // yt-dlp sai 0 sem baixar quando o filtro de duração rejeita.
        err=Object.assign(Error('empty'),{code:'empty',stdout});
      }
      lastErr=Object.assign(err,{code:classifyDownloadError(err)});
      if(lastErr.code==='too-long')break;
      if(lastErr.code==='login'&&!att.impersonate)break; // privado/login: não adianta insistir
      if(lastErr.code==='timeout')break;
    }
    if(!file)throw lastErr||Object.assign(Error('empty'),{code:'empty'});
    let stat=fs.statSync(file);
    if(stat.size<1024)throw Object.assign(Error('empty'),{code:'empty'});
    const {duration,codec}=await probeMedia(file,opts);
    const maxDuration=plan.kind==='audio'?900:600;
    if(duration>maxDuration)throw Object.assign(Error('too-long'),{code:'too-long'});
    let ext=path.extname(file).toLowerCase();
    if(plan.kind==='video'&&(stat.size>MAX_BYTES||ext!=='.mp4'||(codec&&codec!=='h264'))){
      // Transcodifica pra MP4 H.264 que o WhatsApp aceita e que caiba.
      const out=path.join(dir,'video.mp4');
      try{
        await runProcess(opts.ffmpeg||'ffmpeg',
          ['-y','-i',file,'-vf',"scale='trunc(min(720,iw)/2)*2':-2",
           '-c:v','libx264','-preset','veryfast','-crf','28',
           '-c:a','aac','-b:a','96k','-fs',String(MAX_BYTES),
           '-movflags','+faststart',out],opts.timeoutMs||120000,opts.spawnImpl);
        const st=fs.statSync(out);
        if(st.size>=1024&&st.size<=MAX_BYTES){file=out;stat=st;ext='.mp4';}
      }catch{}
    }
    if(stat.size>MAX_BYTES)throw Object.assign(Error('too-big'),{code:'too-big'});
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
const VOICE_PROFILES={
  grave:{pitch:25,speed:145,variant:'m1'},locutor:{pitch:35,speed:155,variant:'m2'},
  firme:{pitch:40,speed:160,variant:'m3'},jovem:{pitch:75,speed:175,variant:'m4'},
  animado:{pitch:85,speed:185,variant:'m5'},feminina:{pitch:80,speed:165,variant:'f2'},
  menino:{pitch:95,speed:180,variant:'f4'},padrao:{pitch:55,speed:165,variant:''},
};
async function synthesizeSpeech(text,opts={}){
  const parsed=parseSpeech(text);
  const profile=VOICE_PROFILES[opts.profile]||VOICE_PROFILES.padrao;
  if(!parsed.text)throw Object.assign(Error('usage'),{code:'usage'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-tts-'));
  try{
    const wav=path.join(dir,'fala.wav'),mp3=path.join(dir,'fala.mp3');
    try{
      await runProcess(opts.espeak||'espeak-ng',
        ['-v',parsed.voice+(profile.variant?'+'+profile.variant:''),'-s',String(profile.speed),'-p',String(profile.pitch),'-w',wav,'--stdin'],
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

// ===== Motor local compartilhado (todos os robôs) =====
// Canvas/efeitos/logos/figurinha de texto/efeitos de áudio e vídeo com
// ffmpeg local: sem API da base, sem token, sem serviço pago. Entrada
// limitada e um processo por vez no worker (fila fica no index.js).
const FONT_CANDIDATES=[
  '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
  '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
];
function fontFile(){
  for(const f of FONT_CANDIDATES){try{if(fs.existsSync(f))return f;}catch{}}
  return '';
}
function wrapText(text,width){
  const words=String(text||'').trim().split(/\s+/).filter(Boolean);
  const lines=[];let line='';
  for(const w of words){
    if(line&&line.length+1+w.length>width){lines.push(line);line=w;}
    else line=line?line+' '+w:w;
    while(line.length>width){lines.push(line.slice(0,width));line=line.slice(width);}
  }
  if(line)lines.push(line);
  return lines.slice(0,6).join('\n')||'Shelby';
}
async function ffmpegBuffer(buffer,args,outputName,mime,opts={}){
  if(buffer&&buffer.length>32*1024*1024)throw Object.assign(Error('too-big'),{code:'too-big'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-fx-'));
  try{
    const input=path.join(dir,'input.bin'),output=path.join(dir,outputName);
    if(buffer)fs.writeFileSync(input,buffer);
    const finalArgs=args.map(a=>a==='{input}'?input:a==='{output}'?output:a==='{dir}'?dir:a);
    await runProcess(opts.ffmpeg||'ffmpeg',finalArgs,opts.timeoutMs||60000,opts.spawnImpl);
    const stat=fs.statSync(output);
    if(stat.size<256)throw Object.assign(Error('empty'),{code:'empty'});
    if(stat.size>MAX_BYTES)throw Object.assign(Error('too-big'),{code:'too-big'});
    return {buffer:fs.readFileSync(output),size:stat.size,filename:outputName,mime};
  }finally{try{fs.rmSync(dir,{recursive:true,force:true});}catch{}}
}
function drawTextFilter(textFile,opts={}){
  const font=fontFile();
  return "drawtext="+(font?"fontfile='"+font+"':":'')+
    "textfile='"+textFile+"':expansion=none:fontcolor="+(opts.color||'white')+
    ":fontsize="+(opts.size||64)+":x=(w-text_w)/2:y="+(opts.y||'(h-text_h)/2')+
    ":shadowcolor=black@0.7:shadowx=3:shadowy=3:line_spacing=10";
}
// Efeitos de imagem (canvas) marcando uma foto/figurinha.
const IMAGE_EFFECTS={
  blur:'boxblur=12:2',figuborrada:'boxblur=8:2',borrar:'boxblur=10:2',
  contraste:'eq=contrast=1.6:saturation=1.3',espelhar:'hflip',gray:'format=gray',
  bnw:'format=gray',inverter:'negate',invert:'negate',pixel:'pixelize=w=24:h=24',
  pixelate:'pixelize=w=24:h=24',sepia:'colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131',
  paisagem:'eq=saturation=1.7:contrast=1.15:brightness=0.04',enhance:'eq=contrast=1.25:saturation=1.35,unsharp=5:5:1.0',
  circle:'crop=min(iw\\,ih):min(iw\\,ih),format=rgba,geq=r=r(X\\,Y):g=g(X\\,Y):b=b(X\\,Y):a=if(lte(hypot(X-W/2\\,Y-H/2)\\,W/2)\\,255\\,0)',
  dither:'format=gray,edgedetect=low=0.1:high=0.4',facepalm:'eq=saturation=0.4:contrast=1.2,vignette',
  magik:'scale=iw*0.65:ih*1.35,eq=saturation=1.6',rotate:'transpose=1',beautiful:'eq=brightness=0.08:saturation=1.5:contrast=1.1',
  affect:'hue=h=25:s=1.8',tozombie:'hue=h=90:s=0.7,eq=contrast=1.3:brightness=-0.08',
  toanime:'eq=saturation=1.9:contrast=1.35,unsharp=7:7:1.4',togta:'eq=contrast=1.45:saturation=0.75,vignette',
  naodeagua:'eq=brightness=0.05:saturation=0.55,hue=h=-15',noturno:'eq=brightness=-0.25:contrast=1.2,hue=h=200:s=0.5',
  triggered:'crop=iw*0.8:ih*0.8,scale=iw*1.25:ih*1.25,eq=saturation=2.2:contrast=1.4,colorbalance=rs=0.5:gs=-0.3:bs=-0.3',
  rip:'format=gray,eq=brightness=-0.12:contrast=1.25,vignette',
  cadeia:'format=gray,drawgrid=w=iw/6:h=ih:color=black@0.85:thickness=14',
  jail:'format=gray,drawgrid=w=iw/6:h=ih:color=black@0.85:thickness=14',
  wanted:'sepia_placeholder',wasted:'format=gray,eq=contrast=1.35:brightness=-0.1,vignette',
  trash:'eq=saturation=0.35:contrast=1.2,hue=h=40',lixo:'eq=saturation=0.35:contrast=1.2,hue=h=40',
  zombie:'hue=h=90:s=0.7,eq=contrast=1.3:brightness=-0.08',morto:'format=gray,eq=brightness=-0.2,vignette',
  merda:'colorbalance=rs=0.25:gs=0.05:bs=-0.35,eq=saturation=0.7',deletef:'format=gray,boxblur=4:1',
  preso:'format=gray,drawgrid=w=iw/6:h=ih:color=black@0.85:thickness=14',
  procurado:'colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,eq=contrast=1.25',
  petmak:'eq=saturation=1.6:brightness=0.06',arteft:'edgedetect=low=0.08:high=0.35,negate',
  effect:'hue=h=60:s=1.6,eq=contrast=1.3',cubof:'crop=iw*0.9:ih*0.9,pad=iw/0.9:ih/0.9:(ow-iw)/2:(oh-ih)/2:color=black,eq=contrast=1.25',
  gtav:'eq=contrast=1.45:saturation=0.75,vignette',crossfire:'eq=contrast=1.4:saturation=0.8,colorbalance=rs=0.3',
  wetglass:'boxblur=6:2,eq=brightness=0.08:saturation=1.3',grass:'hue=h=35:s=1.5',
  qbcabeca:'crop=iw:ih*0.55:0:0,scale=iw:ih*1.8',vidroqb:'boxblur=3:1,eq=brightness=0.12:saturation=1.2',
  bolsonaro:'colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,eq=contrast=1.2',
  lgbt:'hue=h=45:s=1.8',comunismo:'colorbalance=rs=0.55:gs=-0.35:bs=-0.35,eq=contrast=1.3',
};
IMAGE_EFFECTS.wanted='colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,eq=contrast=1.3,vignette';
const IMAGE_OVERLAY={rip:'R.I.P',wasted:'WASTED',wanted:'PROCURADO',procurado:'PROCURADO',
  preso:'PRESO',triggered:'TRIGGERED',morto:'R.I.P',deletef:'DELETADO',trash:'LIXO',lixo:'LIXO'};
async function transformImage(buffer,cmd,text,opts={}){
  cmd=String(cmd||'').toLowerCase();
  let filter=IMAGE_EFFECTS[cmd];
  if(!filter&&cmd==='legenda')filter='null';
  if(!filter)throw Object.assign(Error('unknown-effect'),{code:'unknown-effect'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-txt-'));
  try{
    const parts=['scale=min(1024\\,iw):-2',filter];
    const overlay=cmd==='legenda'?String(text||'').slice(0,80):IMAGE_OVERLAY[cmd];
    if(overlay){
      const tf=path.join(dir,'overlay.txt');
      fs.writeFileSync(tf,wrapText(overlay,22));
      parts.push(drawTextFilter(tf,{size:cmd==='legenda'?44:72,y:'h-text_h-36'}));
    }
    return await ffmpegBuffer(buffer,
      ['-y','-i','{input}','-frames:v','1','-vf',parts.join(','),'-q:v','3','{output}'],
      'efeito.jpg','image/jpeg',opts);
  }finally{try{fs.rmSync(dir,{recursive:true,force:true});}catch{}}
}
// Arte de texto local: logos dos menus, ttp/attp, brat, fakechat, qc.
const LOGO_STYLES=[
  ['0x0b1026','0x7dd3fc'],['0x1a0533','0xf0abfc'],['0x052e16','0x86efac'],
  ['0x2b0a0a','0xfca5a5'],['0x111827','0xfbbf24'],['0x082f2e','0x5eead4'],
  ['0x2e1065','0xc4b5fd'],['0x3b0764','0xf9a8d4'],
];
function styleFor(cmd){
  let h=0;for(const ch of String(cmd))h=(h*31+ch.charCodeAt(0))>>>0;
  return LOGO_STYLES[h%LOGO_STYLES.length];
}
async function generateTextArt(text,cmd,opts={}){
  cmd=String(cmd||'logo').toLowerCase();
  const clean=String(text||'').trim().slice(0,120);
  if(!clean)throw Object.assign(Error('usage'),{code:'usage'});
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shelby-art-'));
  try{
    const tf=path.join(dir,'texto.txt');
    const animated=cmd.startsWith('attp')||cmd==='bratvid';
    const brat=cmd==='brat'||cmd==='bratvid';
    const fake=cmd==='fakechat'||cmd==='qc';
    fs.writeFileSync(tf,wrapText(clean,brat?14:fake?24:16));
    const [bg,fg]=brat?['0xf2f2f2','0x111111']:fake?['0x0b141a','0xe9edef']:styleFor(cmd);
    const size=brat?72:fake?40:clean.length>24?54:76;
    const draw=drawTextFilter(tf,{color:fg.replace('0x','#'),size});
    if(animated){
      const filter=draw+',hue=H=2*PI*t/2';
      return await ffmpegBuffer(null,
        ['-y','-f','lavfi','-i','color=c='+bg+':s=512x512:d=2:r=12',
         '-vf',filter,'-c:v','libwebp_anim','-loop','0','-lossless','0','-q:v','70','{output}'],
        'figurinha.webp','image/webp',opts);
    }
    const border=fake?'':',drawbox=x=24:y=24:w=iw-48:h=ih-48:color='+fg.replace('0x','#')+'@0.8:t=4';
    return await ffmpegBuffer(null,
      ['-y','-f','lavfi','-i','color=c='+bg+':s=1024x1024:d=1',
       '-frames:v','1','-vf',draw+border,'-q:v','3','{output}'],
      'arte.jpg','image/jpeg',opts);
  }finally{try{fs.rmSync(dir,{recursive:true,force:true});}catch{}}
}
// Efeitos de áudio marcando áudio/vídeo.
const AUDIO_EFFECTS={
  grave:'asetrate=44100*0.72,aresample=44100,atempo=1.18',grave2:'asetrate=44100*0.6,aresample=44100,atempo=1.3',
  bass:'bass=g=18:f=90',bass2:'bass=g=24:f=70,volume=0.8',bass3:'bass=g=28:f=60,volume=0.7',estourar:'volume=6,alimiter=limit=0.95',
  estourar2:'volume=9,alimiter=limit=0.95',earrape:'volume=10,alimiter=limit=0.95',
  esquilo:'asetrate=44100*1.7,aresample=44100,atempo=0.82',vozmenino:'asetrate=44100*1.45,aresample=44100,atempo=0.9',
  tupai:'asetrate=44100*1.8,aresample=44100,atempo=0.8',robot:'afftfilt=real=hypot(re\\,im):imag=0,volume=1.4',
  deep:'asetrate=44100*0.65,aresample=44100,atempo=1.25',fat:'asetrate=44100*0.8,aresample=44100,atempo=1.1',
  reverse:'areverse',fast:'atempo=1.6',audiorapido:'atempo=1.5',audiolento:'atempo=0.65',
  toaudios:'anull',toaudio:'anull',viraraudio:'anull',
};
async function transformAudio(buffer,cmd,opts={}){
  const filter=AUDIO_EFFECTS[String(cmd||'').toLowerCase()];
  if(!filter)throw Object.assign(Error('unknown-effect'),{code:'unknown-effect'});
  return ffmpegBuffer(buffer,
    ['-y','-i','{input}','-vn','-af',filter,'-codec:a','libmp3lame','-b:a','128k','-fs',String(MAX_BYTES),'{output}'],
    'audio.mp3','audio/mpeg',opts);
}
// Vídeo: togif/tomp4 e velocidade/reverso.
async function transformVideo(buffer,cmd,opts={}){
  cmd=String(cmd||'').toLowerCase();
  const filters={
    togif:'fps=15,scale=512:-2',tomp4:'scale=min(854\\,iw):-2',
    videolento:'setpts=1.8*PTS',videorapido:'setpts=0.55*PTS',videocontrario:'reverse',
    triggered:'crop=iw*0.8:ih*0.8,scale=iw*1.25:ih*1.25,eq=saturation=2.2:contrast=1.4',
  };
  const filter=filters[cmd];
  if(!filter)throw Object.assign(Error('unknown-effect'),{code:'unknown-effect'});
  const audio=cmd==='videolento'?['-af','atempo=0.6']:cmd==='videorapido'?['-af','atempo=1.7']:
    cmd==='videocontrario'?['-af','areverse']:['-c:a','aac','-b:a','96k'];
  return ffmpegBuffer(buffer,
    ['-y','-i','{input}','-vf',filter,'-c:v','libx264','-preset','veryfast','-crf','28',
     ...audio,'-fs',String(MAX_BYTES),'-movflags','+faststart','{output}'],
    'video.mp4','video/mp4',opts);
}
// Busca no YouTube (ytsearch): lista real de resultados, sem baixar.
async function searchYoutube(query,opts={}){
  const clean=String(query||'').trim().slice(0,120);
  if(!clean)throw Object.assign(Error('usage'),{code:'usage'});
  const args=['--no-playlist','--no-warnings','--flat-playlist','--socket-timeout','15',
    '--print','%(title)s\t%(webpage_url)s\t%(duration_string)s','ytsearch5:'+clean];
  const runners=opts.runners||[['yt-dlp',args],['python3',['-m','yt_dlp',...args]],['python',['-m','yt_dlp',...args]]];
  let lastErr=null;
  for(const [command,cmdArgs] of runners){
    try{
      const {out}=await runProcess(command,cmdArgs,opts.timeoutMs||45000,opts.spawnImpl);
      return out.trim().split('\n').filter(Boolean).slice(0,5).map(line=>{
        const [title,url,duration]=line.split('\t');
        return {title:title||'Vídeo',url:url||'',duration:duration||''};
      });
    }catch(e){lastErr=e;if(e&&e.code!=='ENOENT')break;}
  }
  throw lastErr||Object.assign(Error('empty'),{code:'empty'});
}

module.exports={normalizeSocialUrl,DOWNLOAD_CMDS,AUDIO_CMDS,VIDEO_CMDS,MAX_BYTES,planDownload,ytDlpArgs,downloadMedia,convertToMp3,firstUrl,parseSpeech,synthesizeSpeech,TTS_VOICES,VOICE_PROFILES,IMAGE_EFFECTS,AUDIO_EFFECTS,transformImage,transformAudio,transformVideo,generateTextArt,searchYoutube,wrapText,SOCIAL_CMDS,classifyDownloadError};
