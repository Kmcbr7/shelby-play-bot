/* Segmentação 2.6.0 · etiquetas automáticas em Clientes e nas campanhas.
   Não edita workspace.js/marketing-pro.js: envolve as funções existentes
   (tablePage, renderRows, openCustomer, campaignEditor, campaignPreview,
   marketingPage, navigate) e injeta o parâmetro/filtro nas chamadas da API,
   no mesmo espírito do interceptador do marketing-pro.js. */
let segCustomerTag='';            /* etiqueta escolhida no filtro de Clientes */
let segTagsCache=null,segTagsPromise=null,segTagLabels={};
let segFichaId=null,segFichaTags=[];   /* etiquetas capturadas ao abrir a ficha */
let segPreviewTags=null;               /* etiquetas da campanha em prévia */
let segEditorInitialTags=null;         /* etiquetas salvas, enquanto a lista carrega */

function segLoadTags(){
 if(segTagsCache)return Promise.resolve(segTagsCache);
 if(!segTagsPromise)segTagsPromise=api('/api/ui/tags').then(d=>{
  segTagsCache=Array.isArray(d.tags)?d.tags:[];
  segTagLabels=Object.fromEntries(segTagsCache.map(t=>[t.key,t.label]));
  return segTagsCache;
 }).catch(()=>{segTagsPromise=null;return [];});
 return segTagsPromise;
}
const segLabel=key=>segTagLabels[key]||key;
function segTone(key){
 if(['ativo','comprou'].includes(key)||key.startsWith('aceita-ofertas:'))return 'positive';
 if(['vencido','abandonou-pix'].includes(key)||key.startsWith('nao-quer-ofertas:'))return 'negative';
 if(['vencendo','aguardando-pix','aguardando-conferencia','suporte-aberto','validade-desconhecida'].includes(key))return 'attention';
 if(key.startsWith('interesse:'))return 'interest';
 return '';
}
function segChipsHtml(tags,opts={}){
 const max=opts.max||4,list=(tags||[]).slice(0,max),extra=(tags||[]).length-list.length;
 if(!list.length)return '';
 const chip=t=>opts.button===false
  ?`<span class="seg-chip ${segTone(t.key)}" title="${esc(t.label)}">${esc(t.label)}</span>`
  :`<button type="button" class="seg-chip ${segTone(t.key)}" data-seg-tag="${esc(t.key)}" title="Filtrar clientes com esta etiqueta">${esc(t.label)}</button>`;
 return `<div class="seg-chips">${list.map(chip).join('')}${extra>0?`<span class="seg-chip seg-more" title="${esc(tags.slice(max).map(t=>t.label).join(', '))}">+${extra}</span>`:''}</div>`;
}
function segSelectedCampaignTags(){
 /* A gaveta fechada mantém o formulário no DOM: só vale com ela aberta. */
 if(!document.querySelector('#ui-drawer')?.open)return null;
 const box=document.querySelector('#campaign-form .seg-campaign');
 if(!box)return null;
 if(box.dataset.ready!=='1')return segEditorInitialTags||[];
 return [...box.querySelectorAll('[data-seg-campaign-tag]:checked')].map(i=>i.value);
}

/* --- API: parâmetro tags em Clientes, audience_filters em campanha/prévia --- */
const segApiBase=api;
api=async function(path,method='GET',body){
 if(method==='GET'&&segCustomerTag&&path.startsWith('/api/ui/list/customers')&&!/[?&]tags=/.test(path))
  path+=(path.includes('?')?'&':'?')+'tags='+encodeURIComponent(segCustomerTag);
 const isPreview=method==='POST'&&path==='/api/ui/marketing/preview';
 const isCampaignSave=body&&((method==='POST'&&path==='/api/ui/marketing/campaigns')||
  (method==='PUT'&&/^\/api\/ui\/marketing\/campaigns\/\d+$/.test(path)));
 if(body&&(isPreview||isCampaignSave)){
  const tags=segSelectedCampaignTags()??(isPreview?segPreviewTags:null);
  if(tags)body={...body,audience_filters:{tags:[...tags]}};
 }
 const result=await segApiBase(path,method,body);
 const ficha=method==='GET'&&path.match(/^\/api\/ui\/customer\/(\d+)$/);
 if(ficha){segFichaId=Number(ficha[1]);segFichaTags=result?.customer?.tags||[];}
 return result;
};

/* --- Clientes: filtro por etiqueta combinável com busca/situação/segmento --- */
const segNavigateBase=navigate;
navigate=async function(p){
 if(p!==page)segCustomerTag=''; /* troca de página limpa, igual aos outros filtros */
 return segNavigateBase(p);
};
async function segInjectCustomerFilter(){
 const row=document.querySelector('.ui-filter-row');
 if(!row||document.querySelector('#seg-tag-filter'))return;
 const label=document.createElement('label');label.className='seg-filter';
 label.innerHTML=`<span>🏷️ Etiqueta</span><select id="seg-tag-filter" aria-label="Filtrar por etiqueta" disabled><option value="">Carregando etiquetas…</option></select>`;
 const status=document.querySelector('#status-filter');
 status?status.after(label):row.prepend(label);
 const select=label.querySelector('select');
 const tags=await segLoadTags();
 if(!select.isConnected)return;
 select.innerHTML='<option value="">Todas as etiquetas</option>'+
  tags.map(t=>`<option value="${esc(t.key)}">${esc(t.label)}</option>`).join('')+
  (tags.length?'':'<option value="" disabled>Etiquetas indisponíveis agora</option>');
 select.value=segCustomerTag;
 if(tags.length&&select.value!==segCustomerTag){segCustomerTag='';select.value='';}
 select.disabled=false;
 select.onchange=()=>{segCustomerTag=select.value;viewOffset=0;loadRows();};
}
const segTableBase=tablePage;
tablePage=async function(){
 await segTableBase();
 if(page==='customers')segInjectCustomerFilter();
};
/* Injeta já no primeiro carregamento, para o filtro não "pular" na tela. */
const segLoadRowsBase=loadRows;
loadRows=async function(){
 if(page==='customers')segInjectCustomerFilter();
 return segLoadRowsBase();
};
const segRenderBase=renderRows;
renderRows=function(){
 segRenderBase();
 if(page!=='customers')return;
 if(!rows.length){
  if(segCustomerTag){
   const p=document.querySelector('#list .ui-empty p');
   if(p)p.textContent='Nenhum cliente com esta etiqueta e os filtros atuais. Ajuste os filtros para ampliar sua busca.';
  }
  return;
 }
 const trs=[...document.querySelectorAll('#list tbody tr')];
 rows.forEach((r,i)=>{
  const cell=trs[i]?.querySelector('td[data-label="Nome"]');
  if(cell&&r.tags?.length&&!cell.querySelector('.seg-chips'))
   cell.insertAdjacentHTML('beforeend',segChipsHtml(r.tags));
 });
};
const segOpenCustomerBase=openCustomer;
openCustomer=async function(id){
 await segOpenCustomerBase(id);
 const content=document.querySelector('#ui-drawer-content');
 if(!content||content.querySelector('.seg-ficha'))return;
 const tags=segFichaId===Number(id)?segFichaTags:[];
 const box=document.createElement('div');box.className='seg-ficha';
 box.innerHTML=`<h3>🏷️ Etiquetas</h3>${tags.length?segChipsHtml(tags,{max:12}):'<p class="ui-muted">Nenhuma etiqueta ainda. Elas aparecem sozinhas conforme a pessoa usa teste, compra, vence ou pede suporte.</p>'}`;
 const grid=content.querySelector('.ui-detail-grid');
 grid?grid.after(box):content.prepend(box);
};
/* Clicar numa etiqueta (lista ou ficha) filtra Clientes por ela. */
document.addEventListener('click',async e=>{
 const b=e.target.closest?.('[data-seg-tag]');if(!b)return;
 const key=b.dataset.segTag;closeDrawer();
 try{
  if(page!=='customers')await navigate('customers');
  segCustomerTag=key;viewOffset=0;
  const select=document.querySelector('#seg-tag-filter');if(select)select.value=key;
  await loadRows();
  toast('Filtrando pela etiqueta: '+b.textContent.trim());
 }catch(err){toast(err.message);}
});

/* --- Marketing: etiquetas combináveis na campanha, na prévia e nos cartões --- */
const segEditorBase=campaignEditor;
campaignEditor=function(id){
 segEditorBase(id);
 const f=document.querySelector('#campaign-form');
 if(!f||f.querySelector('.seg-campaign'))return;
 const campaign=id?marketingData?.campaigns.find(x=>x.id===Number(id)):null;
 const initial=[...(campaign?.audience_filters?.tags||[])];
 segEditorInitialTags=initial;
 const box=document.createElement('fieldset');box.className='seg-campaign';
 box.innerHTML=`<legend>🏷️ Etiquetas do público <small>(opcional)</small></legend>
 <p class="ui-footnote">Refine quem recebe: marque uma ou mais etiquetas. A pessoa precisa ter <b>todas</b> as marcadas, além de ter autorizado promoções neste canal. Sem marcação, vale só o público escolhido acima.</p>
 <div class="seg-tag-options"><span class="ui-muted">Carregando etiquetas…</span></div>
 <p class="seg-summary" aria-live="polite"></p>`;
 const audienceLabel=f.elements.audience?.closest('label');
 audienceLabel?audienceLabel.after(box):f.prepend(box);
 const summary=n=>{
  box.querySelector('.seg-summary').textContent=n
   ?`Filtro ativo: ${n} etiqueta(s) — todas precisam estar presentes. Use “Conferir público” para ver quantas pessoas entram.`
   :'Sem filtro de etiquetas: vale o público escolhido acima.';
 };
 summary(initial.length);
 segLoadTags().then(tags=>{
  if(!box.isConnected)return;
  const opts=box.querySelector('.seg-tag-options');
  if(!tags.length){opts.innerHTML='<span class="ui-muted">Não foi possível carregar as etiquetas agora. O filtro já salvo continua valendo.</span>';return;}
  /* Sem atributo name: o salvar do formulário não mistura as etiquetas;
     quem envia é o interceptador de API acima, em audience_filters. */
  opts.innerHTML=tags.map(t=>`<label class="seg-tag-option"><input type="checkbox" data-seg-campaign-tag value="${esc(t.key)}" ${initial.includes(t.key)?'checked':''}><span>${esc(t.label)}</span></label>`).join('');
  box.dataset.ready='1';
  opts.querySelectorAll('input').forEach(i=>i.onchange=()=>summary(box.querySelectorAll('[data-seg-campaign-tag]:checked').length));
  summary(box.querySelectorAll('[data-seg-campaign-tag]:checked').length);
 });
};
const segPreviewBase=campaignPreview;
campaignPreview=async function(id){
 const campaign=marketingData?.campaigns.find(x=>x.id===Number(id));
 segPreviewTags=[...(campaign?.audience_filters?.tags||[])];
 let ok=false;
 try{await segPreviewBase(id);ok=true;}
 finally{const tags=segPreviewTags;segPreviewTags=null;
  const content=document.querySelector('#ui-drawer-content');
  if(ok&&content&&!content.querySelector('.seg-preview-tags')){
   await segLoadTags();
   const box=document.createElement('div');box.className='seg-preview-tags';
   box.innerHTML=tags?.length
    ?`<strong>🏷️ Só quem tem todas estas etiquetas:</strong>${segChipsHtml(tags.map(k=>({key:k,label:segLabel(k)})),{button:false,max:12})}`
    :'<p class="ui-muted">🏷️ Sem filtro de etiquetas nesta campanha.</p>';
   const head=content.querySelector('p');
   head?head.after(box):content.prepend(box);
  }
 }
};
const segMarketingBase=marketingPage;
marketingPage=async function(){
 await segMarketingBase();
 if(page!=='marketing'||marketingTab!=='campaigns')return;
 const cards=[...document.querySelectorAll('.ui-campaign-card')];
 if(!cards.length)return;
 segLoadTags().then(()=>{
  if(page!=='marketing')return;
  cards.forEach((card,i)=>{
   const tags=marketingData?.campaigns[i]?.audience_filters?.tags||[];
   if(!tags.length||!card.isConnected||card.querySelector('.seg-card-tags'))return;
   const html=`<div class="seg-card-tags"><span>🏷️ Só quem tem:</span>${segChipsHtml(tags.map(k=>({key:k,label:segLabel(k)})),{button:false,max:6})}</div>`;
   const actions=card.querySelector('.ui-heading-actions');
   actions?actions.insertAdjacentHTML('beforebegin',html):card.insertAdjacentHTML('beforeend',html);
  });
 });
};
