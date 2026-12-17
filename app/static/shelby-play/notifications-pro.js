/* SHELBY SYSTEMS — sino de notificações: lista própria, sempre abre. */
(function(){
  var bell=document.getElementById('notifications');
  if(!bell)return;
  var backdrop=document.createElement('div');
  backdrop.className='sino-backdrop';backdrop.hidden=true;
  var panel=document.createElement('aside');
  panel.className='sino-panel';panel.hidden=true;
  panel.setAttribute('role','dialog');panel.setAttribute('aria-label','Notificações');
  panel.innerHTML='<div class="sino-head"><div><h3>Notificações</h3><small id="sino-count"></small></div><button type="button" id="sino-close" aria-label="Fechar notificações">×</button></div><button type="button" id="sino-read-all" class="sino-read-all">Marcar todas como lidas</button><div id="sino-list" class="sino-list"></div>';
  document.body.append(backdrop,panel);
  var items=[];
  function esc(v){return String(v==null?'':v).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function when(ts){if(!ts)return'';var d=new Date(ts*1000),now=new Date(),min=Math.floor((now-d)/60000);
    if(min<1)return'agora';if(min<60)return'há '+min+' min';var h=Math.floor(min/60);
    if(h<24)return'há '+h+' h';return d.toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'});}
  var icons={ticket:'🛠️',pix:'💠',alert:'⚠️'};
  function render(data){
    items=data.items||[];
    var unread=data.unread||0;
    panel.querySelector('#sino-count').textContent=unread?unread+(unread===1?' não lida':' não lidas'):'Tudo em dia';
    panel.querySelector('#sino-read-all').hidden=!unread;
    panel.querySelector('#sino-list').innerHTML=items.length?items.map(function(r){
      return '<button type="button" class="sino-item'+(r.read?'':' unread')+'" data-key="'+esc(r.key)+'">'
        +'<span class="sino-icon">'+(icons[r.kind]||'🔔')+'</span>'
        +'<span class="sino-text"><strong>'+esc(r.title)+'</strong><small>'+esc(r.detail)+'</small></span>'
        +'<span class="sino-when">'+esc(when(r.created))+(r.read?'':'<i></i>')+'</span></button>';
    }).join(''):'<div class="sino-empty"><strong>Tudo em dia ✨</strong><small>Nenhuma pendência para mostrar.</small></div>';
  }
  async function load(){
    panel.querySelector('#sino-list').innerHTML='<div class="sino-empty"><small>Carregando…</small></div>';
    try{render(await api('/api/ui/notifications'));}
    catch(e){panel.querySelector('#sino-list').innerHTML='<div class="sino-empty"><strong>Não foi possível carregar</strong><small>'+esc(e.message)+'</small></div>';}
  }
  function open(){backdrop.hidden=false;panel.hidden=false;bell.setAttribute('aria-expanded','true');load();}
  function close(){backdrop.hidden=true;panel.hidden=true;bell.setAttribute('aria-expanded','false');}
  bell.setAttribute('aria-haspopup','dialog');bell.setAttribute('aria-expanded','false');
  bell.addEventListener('click',function(e){
    e.preventDefault();e.stopImmediatePropagation();
    panel.hidden?open():close();
  },true);
  backdrop.addEventListener('click',close);
  panel.querySelector('#sino-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!panel.hidden)close();});
  panel.querySelector('#sino-read-all').addEventListener('click',async function(){
    var keys=items.filter(function(x){return!x.read;}).map(function(x){return x.key;});
    if(!keys.length)return;
    try{await api('/api/ui/notifications/read','POST',{keys:keys});await load();
      if(typeof updateNotifications==='function')updateNotifications();
    }catch(e){toast(e.message);}
  });
  panel.querySelector('#sino-list').addEventListener('click',async function(e){
    var b=e.target.closest('[data-key]');if(!b)return;
    var item=items.find(function(x){return x.key===b.dataset.key;});if(!item)return;
    close();
    try{
      await api('/api/ui/notifications/read','POST',{keys:[item.key]});
      if(typeof updateNotifications==='function')updateNotifications();
      if(item.page==='orders'&&typeof openOrder==='function')await openOrder(item.id);
      else if(item.page==='tickets'){await navigate('tickets');if(typeof openTicket==='function')await openTicket(item.id);}
      else await navigate(item.page);
    }catch(err){toast(err.message);}
  });
})();
