/* Tutoriais 3.0.0 · biblioteca de vídeos por links aprovados.
   Só links https cadastrados aqui podem ser citados pela IA/suporte.
   Página própria no painel, sem alterar o fluxo do cliente. */
(function(){
  const TOPICS={instalar:'Instalar / começar',entrar:'Entrar com acesso',usar:'Como usar',travamento:'Problema / travamento',renovar:'Renovar / validade',teste:'Teste gratuito',entrega:'Entrega / baixar arquivo',outro:'Outro assunto'};
  const KINDS={video:'🎬 Vídeo por link',texto:'📋 Texto passo a passo',ambos:'🎬📋 Vídeo + texto'};
  const CATEGORIES={tv:'TV e planos',app_tv:'App TV',apps_modificados:'Apps modificados',fluxos:'Fluxos prontos',cursos_ebooks:'Cursos e eBooks',prompts:'Prompts para IA',scripts:'Scripts',programacao:'Programação',desenvolvimento:'Desenvolvimento',web_design:'Web Design',bots_automacoes:'Bots e automações',manutencao:'Assistência Técnica',outro_servico:'Outro serviço',geral:'Geral / todos'};
  let items=[];

  function field(label,name,value,opts={}){
    return `<label class="tut-field ${opts.wide?'tut-wide':''}"><span>${label}</span>`+
      `<input data-tut="${name}" value="${esc(value||'')}" placeholder="${esc(opts.ph||'')}" ${opts.type?`type="${opts.type}"`:''} ${opts.min!==undefined?`min="${opts.min}" max="${opts.max}"`:''} spellcheck="false">`+
      `${opts.help?`<small>${opts.help}</small>`:''}</label>`;
  }
  function formHtml(item={}){
    return `<form id="tut-form" class="tut-form">
      <input type="hidden" data-tut="id" value="${item.id||''}">
      ${field('Nome do tutorial','title',item.title,{wide:true,ph:'Ex.: Como instalar e entrar (vídeo da Shelby)'})}
      <label class="tut-field tut-wide"><span>Tipo de tutorial</span><select data-tut="kind">${Object.entries(KINDS).map(([k,v])=>`<option value="${k}" ${(item.kind||'video')===k?'selected':''}>${v}</option>`).join('')}</select></label>
      ${field('Link do vídeo (https)','url',item.url,{wide:true,ph:'https://www.youtube.com/watch?v=...',help:'Obrigatório em vídeo/ambos. Cole só o link aprovado; nada é baixado.'})}
      <label class="tut-field tut-wide"><span>Passo a passo em texto aprovado</span><textarea data-tut="content" rows="6" maxlength="4000" placeholder="1) Abra...&#10;2) Toque em...&#10;3) Entre com...">${esc(item.content||'')}</textarea><small>Obrigatório em texto/ambos. A IA segue e envia este passo a passo sem inventar.</small></label>
      ${field('Aparelho / marca','device',item.device,{ph:'Ex.: Smart TV Samsung, Fire TV, celular Android'})}
      ${field('Aplicativo','app',item.app,{ph:'Ex.: nome do aplicativo'})}
      <label class="tut-field"><span>Categoria</span><select data-tut="category">${Object.entries(CATEGORIES).map(([k,v])=>`<option value="${k}" ${(item.category||'geral')===k?'selected':''}>${v}</option>`).join('')}</select></label>
      <label class="tut-field"><span>Assunto</span><select data-tut="topic">${Object.entries(TOPICS).map(([k,v])=>`<option value="${k}" ${item.topic===k?'selected':''}>${v}</option>`).join('')}</select></label>
      ${field('Ordem na lista','sort_order',item.sort_order??0,{type:'number',min:-999,max:999,help:'Menor aparece primeiro.'})}
      ${field('Palavras-chave','keywords',item.keywords,{wide:true,ph:'Ex.: samsung tizen instalar loja',help:'Ajudam a IA a escolher o vídeo certo.'})}
      <label class="tut-check"><input type="checkbox" data-tut="active" ${item.active===0?'':'checked'}> Tutorial ativo (a IA pode mandar este link)</label>
      <p class="tut-msg" id="tut-msg" hidden></p>
      <div class="tut-actions"><button type="submit" class="gold">${item.id?'Salvar tutorial':'Adicionar tutorial'}</button>
      ${item.id?'<button type="button" id="tut-cancel">Cancelar edição</button>':''}</div>
    </form>`;
  }
  function cardHtml(item){
    const meta=[KINDS[item.kind||'video'],CATEGORIES[item.category],item.device,item.app,TOPICS[item.topic]||item.topic].filter(Boolean).join(' · ');
    return `<article class="tut-card ${item.active?'':'tut-off'}">
      <div class="tut-thumb" aria-hidden="true">${item.kind==='texto'?'📋':'▶'}</div>
      <div class="tut-info">
      <div class="tut-title-row"><strong>${esc(item.title)}</strong>
      <span class="tut-badge ${item.active?'on':'off'}">${item.active?'Ativo':'Desativado'}</span></div>
      <small>${esc(meta)}</small>
      ${item.url?`<a href="${esc(item.url)}" target="_blank" rel="noopener">${esc(item.url)}</a>`:''}
      ${item.content?`<small class="tut-content">${esc(item.content.slice(0,220))}${item.content.length>220?'…':''}</small>`:''}
      ${item.keywords?`<small>Palavras-chave: ${esc(item.keywords)}</small>`:''}
      <div class="tut-card-actions">
        <button type="button" data-tut-edit="${item.id}">Editar</button>
        <button type="button" data-tut-toggle="${item.id}">${item.active?'Desativar':'Ativar'}</button>
      </div></div></article>`;
  }
  async function render(editing){
    const data=await api('/api/ui/tutorials');
    items=data.items||[];
    $('#content').innerHTML=`<section class="tut-wrap">
      <div class="tut-head"><div><h2>🎬📋 Tutoriais</h2>
      <p>Vídeo por link, texto passo a passo ou ambos — tudo aprovado por você. A IA só usa tutorial <b>ativo</b> daqui, sem inventar link nem passo.</p></div>
      <span class="tut-count">${items.filter(i=>i.active).length} ativo(s) de ${items.length}</span></div>
      <div class="tut-grid">
        <section class="card tut-panel"><h3>${editing?'Editar tutorial':'Novo tutorial'}</h3>${formHtml(editing||{})}</section>
        <section class="tut-list">${items.length?items.map(cardHtml).join(''):
          '<div class="tut-empty"><strong>Nenhum tutorial ainda</strong><p>Cadastre o primeiro link ao lado, ex.: o vídeo oficial da Shelby para instalar e entrar. Depois disso, a IA já pode mandar esse vídeo no suporte e no pós-venda.</p></div>'}</section>
      </div></section>`;
    bind();
  }
  function bind(){
    const form=$('#tut-form');
    form.onsubmit=async e=>{
      e.preventDefault();
      const get=n=>form.querySelector(`[data-tut="${n}"]`);
      const body={title:get('title').value.trim(),kind:get('kind').value,url:get('url').value.trim(),content:get('content').value.trim(),device:get('device').value.trim(),
        app:get('app').value.trim(),category:get('category').value,topic:get('topic').value,keywords:get('keywords').value.trim(),
        sort_order:Number(get('sort_order').value||0),active:get('active').checked};
      const msg=$('#tut-msg');
      if(body.kind!=='texto'&&!/^https:\/\/[^\s]+\.[^\s]+/.test(body.url)){
        msg.textContent='⚠️ Cole um link válido começando com https:// (ex.: link do YouTube).';
        msg.hidden=false;get('url').focus();return;
      }
      if(body.kind!=='video'&&body.content.length<10){
        msg.textContent='⚠️ Escreva o passo a passo aprovado do tutorial em texto.';
        msg.hidden=false;get('content').focus();return;
      }
      try{
        const id=get('id').value;
        await api(id?`/api/ui/tutorials/${id}`:'/api/ui/tutorials',id?'PUT':'POST',body);
        toast(id?'Tutorial salvo':'Tutorial adicionado');
        await render();
      }catch(err){msg.textContent='⚠️ '+err.message;msg.hidden=false;}
    };
    const cancel=$('#tut-cancel');
    if(cancel)cancel.onclick=()=>render();
    document.querySelectorAll('[data-tut-edit]').forEach(b=>b.onclick=()=>{
      const item=items.find(i=>String(i.id)===b.dataset.tutEdit);
      render(item);window.scrollTo({top:0,behavior:'smooth'});
    });
    document.querySelectorAll('[data-tut-toggle]').forEach(b=>b.onclick=async()=>{
      try{await api(`/api/ui/tutorials/${b.dataset.tutToggle}/toggle`,'POST',{});await render();}
      catch(err){toast(err.message);}
    });
  }
  function open(){
    document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.page==='tutorials'));
    document.body.classList.remove('is-dashboard');
    const hero=$('#shelby-hero');if(hero)hero.hidden=true;
    $('#page-title').textContent='Tutoriais';
    $('#page-subtitle').textContent='Vídeos aprovados para a IA usar no suporte e no pós-venda.';
    const crumb=$('#crumb');if(crumb)crumb.textContent='Tutoriais';
    render().catch(e=>{$('#content').innerHTML=`<div class="error-box">${esc(e.message)}</div>`;});
    const sidebar=$('#sidebar');if(sidebar)sidebar.classList.remove('open');
    const overlay=$('#mobile-overlay');if(overlay)overlay.hidden=true;
  }
  function install(){
    const nav=document.querySelector('#sidebar nav');
    if(!nav||nav.querySelector('[data-page="tutorials"]'))return;
    const btn=document.createElement('button');
    btn.type='button';btn.dataset.page='tutorials';
    btn.innerHTML='🎬 <span>Tutoriais</span>';
    btn.addEventListener('click',open);
    const apps=nav.querySelector('[data-page="apps"]');
    if(apps&&apps.nextSibling)nav.insertBefore(btn,apps.nextSibling);else nav.appendChild(btn);
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',install);else install();
})();
