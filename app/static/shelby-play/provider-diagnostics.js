/* Verificação local: não aciona URLs de geração. */
const diagCodeNames={preflight:'Configuração local não discriminada na versão anterior',credentials_received:'Credenciais recebidas',connection_or_timeout:'Conexão interrompida ou tempo esgotado',response_not_recognized:'Resposta sem credenciais reconhecidas',response_too_large:'Resposta excedeu o limite',restart_no_confirmation:'Reinício sem confirmação',master_revoked:'Permissão Master removida',admin_recorded_credentials:'Acesso registrado pela equipe',status_recorded:'Conferência registrada'};
async function providerDiagnostics(target){
 target.innerHTML='<p>Conferindo configuração local… Nenhuma requisição será enviada ao fornecedor.</p>';
 try{
  const d=await api('/api/config/provider-diagnostics');if(!target.isConnected)return;
  const configured=d.modalities.filter(m=>m.configured),readable=configured.filter(m=>m.link_ok);
  target.innerHTML=`<div class="ui-section-head"><div><span class="ui-eyebrow">DIAGNÓSTICO LOCAL</span><h3>Geração de testes, etapa por etapa</h3></div><button type="button" data-refresh-provider-diag>Atualizar diagnóstico</button></div><p>Esta verificação não chama seus links e não gera testes. A integração por App/Auth e a geração por links são caminhos diferentes; as chaves próprias não são enviadas por este gerador.</p><div class="ui-diagnostic-grid">${[['1 · Links salvos',configured.length+' cadastrados',configured.length>0],['2 · Leitura criptografada',readable.length+' de '+configured.length+' legíveis',configured.length>0&&readable.length===configured.length],['3 · Método e resposta',d.config_error?d.config_error.title:d.method+' · '+(d.format==='text'?'Texto':'JSON'),!d.config_error],['4 · Cliente HTTP local',d.runtime_error?d.runtime_error.title:'Inicialização local aprovada',!d.runtime_error]].map(([title,value,ok])=>`<div class="ui-context"><strong>${esc(title)}</strong><p>${esc(value)}</p>${chip(ok?'active':'review',ok?'Conferido':'Requer ajuste')}</div>`).join('')}</div>${[d.config_error,d.runtime_error].filter(Boolean).map(e=>`<div class="ui-context"><strong>${esc(e.title)}</strong><p>${esc(e.hint)}</p><small>${esc(e.code)}</small></div>`).join('')}<p class="ui-footnote">${d.ready?'Há modalidade pronta para uma solicitação pelo bot. Isso ainda não confirma comunicação com o fornecedor nem recebimento de acesso.':'A geração exige corrigir as etapas locais indicadas antes de uma nova solicitação.'} Testes de clientes: ${d.public_enabled?'habilitados':'desabilitados'}. Master: ${d.master_enabled?'habilitado':'desabilitado'}.</p><details><summary>Conferir cada modalidade</summary><div class="ui-diagnostic-grid">${d.modalities.map(m=>`<div class="ui-context"><strong>${esc(m.title)}</strong><p>${m.problem?esc(m.problem.title):'Configuração local conferida'}</p>${m.problem?`<small>${esc(m.problem.hint)}</small>`:''}</div>`).join('')}</div></details><h4>5 · Chamada ao fornecedor / 6 · Retorno de acesso</h4><p>Estas etapas dependem de uma solicitação real pelo bot. O histórico abaixo mostra o resultado registrado, sem links ou credenciais.</p>${d.recent.length?d.recent.map(r=>`<div class="ui-context"><strong>${r.source==='master'?'Master':'Cliente'} #${r.id} · ${esc(r.kind)} · ${esc(uiNames[r.status]||r.status)}</strong><p>${esc(r.problem?.title||(r.code.startsWith('http_')?'Fornecedor respondeu HTTP '+r.code.slice(5):diagCodeNames[r.code]||r.code))}</p>${r.problem?`<small>${esc(r.problem.hint)}</small>`:''}${r.return?`<p>Retorno HTTP ${r.return.http_status} · ${esc(r.return.media_type)} · ${r.return.byte_count} bytes</p><button type="button" data-provider-return="${r.return.id}">Conferir retorno salvo</button>`:'<small>Sem captura de retorno nesta tentativa. Não há recuperação retroativa.</small>'}</div>`).join(''):'<p>Nenhuma tentativa detalhada registrada nesta instalação.</p>'}`;
  target.querySelector('[data-refresh-provider-diag]').onclick=()=>providerDiagnostics(target);
 }catch(err){target.innerHTML='<p role="alert">'+esc(err.message)+'</p>';}
}
const priorTrialSettings=trialSettings;
trialSettings=async function(){await priorTrialSettings();if(page!=='trials')return;const box=document.createElement('section');box.className='ui-surface ui-provider-diagnostics';$('#content').prepend(box);await providerDiagnostics(box);};

let providerReturnTimer;
function hideProviderReturn(){clearTimeout(providerReturnTimer);const el=document.querySelector('#provider-private-body');if(el)el.value='';const block=document.querySelector('#provider-private-block');if(block)block.hidden=true;}
async function showProviderReturn(id){
 try{
  hideProviderReturn();const r=await api('/api/config/provider-returns/'+id+'/analyze','POST',{});
  openDrawer('Retorno privado #'+id,`<p>Consulta do corpo já recebido. Não chama o fornecedor, não gera teste e não envia acesso ao chat.</p><div class="ui-context"><strong>HTTP ${r.http_status} · ${esc(r.media_type)} · ${r.byte_count} bytes</strong><p>Formato detectado: ${esc(r.detected)}. Leitor atual: ${r.recognized?'reconheceu o acesso':'não reconheceu o acesso'}.</p><p>${esc(r.suggestion)}</p></div><h3>Estrutura sem valores</h3><pre class="ui-return-structure">${esc(r.structure?JSON.stringify(r.structure,null,2):'O corpo não foi identificado como JSON.')}</pre><p class="ui-footnote">Este resumo não inclui usuário, senha ou valores do corpo. Campos desconhecidos têm nome ocultado.</p><div class="ui-drawer-actions"><button type="button" data-return-reanalyze="${id}">Reanalisar retorno salvo</button><button type="button" data-return-reveal="${id}">Mostrar retorno privado</button><button type="button" data-return-delete="${id}">Excluir captura</button></div><div id="provider-private-block" hidden><p>Conteúdo sensível. Não compartilhe prints desta área. Será ocultado em 60 segundos.</p><textarea id="provider-private-body" readonly rows="14" aria-label="Corpo privado do fornecedor" autocomplete="off" spellcheck="false"></textarea><button type="button" data-return-hide>Ocultar agora</button></div><p id="provider-return-error" role="alert"></p>`);
 }catch(e){toast(e.message);}
}
document.addEventListener('click',async e=>{
 const target=e.target.closest('[data-provider-return],[data-return-reanalyze],[data-return-reveal],[data-return-hide],[data-return-delete]');if(!target)return;
 if(target.hasAttribute('data-return-hide')){hideProviderReturn();return;}
 const id=target.dataset.providerReturn||target.dataset.returnReanalyze;if(id){await showProviderReturn(id);return;}
 target.disabled=true;
 try{
  if(target.dataset.returnReveal){
   const r=await api('/api/config/provider-returns/'+target.dataset.returnReveal+'/reveal','POST',{});
   if(!document.querySelector('#ui-drawer')?.open)return;
   document.querySelector('#provider-private-body').value=r.body;document.querySelector('#provider-private-block').hidden=false;
   clearTimeout(providerReturnTimer);providerReturnTimer=setTimeout(hideProviderReturn,60000);
  }else if(target.dataset.returnDelete){
   await api('/api/config/provider-returns/'+target.dataset.returnDelete,'DELETE');hideProviderReturn();closeDrawer();toast('Captura removida; histórico do teste preservado.');if(page==='trials')await trialSettings();
  }
 }catch(err){const el=document.querySelector('#provider-return-error');if(el)el.textContent=err.message;else toast(err.message);}
 finally{target.disabled=false;}
});
document.querySelector('#ui-drawer').addEventListener('close',hideProviderReturn);
