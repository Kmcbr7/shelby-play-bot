// E-mail marketing Shelby (Brevo gratuito): card dentro de Marketing.
(function () {
  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ headers: { 'Content-Type': 'application/json' } }, opts || {}));
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Erro');
    return r.json();
  }
  function card() {
    const el = document.createElement('section');
    el.className = 'emkt-card'; el.id = 'emkt-card';
    el.innerHTML = `
      <h3>✉️ E-mail marketing <small>Brevo gratuito · anti-spam</small></h3>
      <p class="emkt-sub">Só recebe quem autorizou. Toda mensagem leva link <b>SAIR</b>.
      Limite seguro: <b>250/dia</b> (50 ficam reservados para recibo e recuperação de senha)
      e no máximo 1 campanha a cada 3 dias por pessoa.</p>
      <div class="emkt-stats" id="emkt-stats">Carregando…</div>
      <form id="emkt-capture">
        <input name="name" placeholder="Nome do cliente">
        <input name="email" type="email" required placeholder="e-mail@exemplo.com">
        <label class="emkt-check"><input type="checkbox" name="consent">
          Cliente autorizou receber novidades por e-mail</label>
        <button type="submit">Salvar contato</button>
      </form>

      <div class="emkt-ai" id="emkt-ai">
        <h4>🤖 Criar campanha com IA</h4>
        <div class="emkt-key-box"><b>🔑 Chave Gemini só do Marketing</b><p id="emkt-key-status">Verificando chave…</p><input id="emkt-marketing-key" type="password" autocomplete="new-password" placeholder="Cole a chave do projeto Shelby-Marketing · fica criptografada"><div class="emkt-actions"><button type="button" id="emkt-key-save">Salvar chave do Marketing</button><button type="button" id="emkt-key-test">🤖 Testar chave do Marketing</button></div><small>Assim campanhas e banners não sobrecarregam a IA que atende clientes. Se ficar vazia, usa a do atendimento só como reserva e avisa aqui.</small></div>
        <p>Conte o objetivo e o serviço. A IA cria <b>3 variações</b> de assunto, texto e
        <b>banner do serviço desejado</b> (título, subtítulo, selo e visual), clicável e com botão.
        Ela <b>não inventa preço, desconto nem prazo</b>. Você vê a prévia, aprova e só aí o sistema dispara.</p>
        <input id="emkt-ai-objective" placeholder="Objetivo — ex.: reativar clientes que sumiram">
        <input id="emkt-ai-offer" placeholder="Oferta/produto — ex.: App TV com ativação assistida">
        <div class="emkt-ai-grid">
          <input id="emkt-ai-audience" placeholder="Público (opcional) — ex.: quem já foi cliente">
          <select id="emkt-ai-tone" aria-label="Tom da campanha">
            <option value="premium">Tom premium e elegante</option>
            <option value="direto">Tom direto e objetivo</option>
            <option value="amigavel">Tom amigável e próximo</option>
            <option value="urgente">Tom de oportunidade, sem exagero</option>
          </select>
          <input id="emkt-ai-price" placeholder="Preço/desconto (opcional) — só se quiser citar">
          <input id="emkt-ai-deadline" placeholder="Prazo (opcional) — ex.: até domingo">
        </div>
        <input id="emkt-ai-cta" type="url" placeholder="Link do botão (opcional) — https://...">
        <div class="emkt-banner-box">
          <b>🖼️ Banner do e-mail</b>
          <div class="emkt-ai-grid">
            <select id="emkt-banner-mode" aria-label="Origem do banner">
              <option value="ia">IA cria o banner do serviço</option>
              <option value="adaptar">Enviar imagem modelo e IA adaptar</option>
              <option value="modelo">Enviar imagem modelo e usar como está</option>
            </select>
            <select id="emkt-banner-style" aria-label="Estilo do banner">
              <option value="shelby">Estilo Shelby azul premium</option>
              <option value="ouro">Estilo ouro premium</option>
              <option value="verde">Estilo verde</option>
              <option value="roxo">Estilo roxo</option>
              <option value="vermelho">Estilo vermelho</option>
            </select>
          </div>
          <input id="emkt-banner-instruction" placeholder="Como você quer o banner? Ex.: TV grande, robô Shelby, clima de cinema">
          <label class="emkt-upload">📤 Enviar imagem modelo (PNG, JPG ou WebP, até 5 MB)
            <input id="emkt-banner-file" type="file" accept="image/png,image/jpeg,image/webp"></label>
          <img id="emkt-banner-model-preview" class="emkt-model-preview" alt="Imagem modelo do banner" hidden>
          <small id="emkt-banner-msg">Sem modelo, a IA monta o banner e mostra a prévia para você aprovar.</small>
        </div>
        <button type="button" class="emkt-generate" id="emkt-ai-generate">✨ Gerar 3 variações com IA</button>
        <p class="emkt-msg" id="emkt-ai-msg"></p>
        <div class="emkt-variants" id="emkt-ai-variants"></div>
      </div>
      <form id="emkt-campaign">
        <input name="subject" required placeholder="Assunto do e-mail">
        <textarea name="body" required rows="4" placeholder="Mensagem… use {primeiro_nome} para personalizar"></textarea>
        <label class="emkt-check"><input type="checkbox" id="emkt-approved">
          <span>Vi a prévia do e-mail com o banner e <b>aprovo o disparo</b></span></label>
        <div class="emkt-actions">
          <button type="button" id="emkt-preview">Ver quem receberia</button>
          <button type="submit" class="emkt-send">Aprovar e enviar campanha</button>
        </div>
        <p class="emkt-msg" id="emkt-msg"></p>
      </form>
      <div class="emkt-backup">
        <span>Backup da lista (abre no Google Sheets):</span>
        <a href="/api/ui/marketing/email/export.csv">Baixar CSV</a>
        <a href="/api/ui/marketing/email/export.xlsx">Baixar planilha</a>
        <button type="button" id="emkt-backup-btn">Fazer backup agora</button>
        <small>Backup automático diário no servidor, guardado por 30 dias.</small>
      </div>`;
    return el;
  }
  async function refresh(el) {
    try {
      const s = await api('/api/ui/marketing/email');
      const ks=el.querySelector('#emkt-key-status'); if(ks&&s.marketing_ai_key) ks.textContent=s.marketing_ai_key.configured?'✅ Chave separada configurada e criptografada.':'⚠️ Chave separada vazia: usando a IA do atendimento como reserva.';
      el.querySelector('#emkt-stats').innerHTML =
        `<span><b>${s.opted_in}</b> autorizaram</span><span><b>${s.pending}</b> sem autorização</span>` +
        `<span><b>${s.opted_out}</b> saíram</span><span><b>${s.sent_today}/${s.daily_cap}</b> enviados hoje</span>` +
        `<span><b>${s.eligible_now}</b> podem receber agora</span>`;
    } catch (e) { el.querySelector('#emkt-stats').textContent = 'Não foi possível carregar.'; }
  }
  function mount() {
    if (document.getElementById('emkt-card')) return;
    const host = document.querySelector('[data-marketing-root], #content');
    if (!host || !location.hash.includes('marketing') && !document.querySelector('.marketing-pro')) return;
    const el = card(); host.appendChild(el); refresh(el);
    const msg = el.querySelector('#emkt-msg'); let chosen = {}; let bannerImageUrl = '';
    el.querySelector('#emkt-banner-file').addEventListener('change', async (ev) => {
      const file = ev.target.files[0]; if (!file) return;
      const bmsg = el.querySelector('#emkt-banner-msg');
      const img = el.querySelector('#emkt-banner-model-preview');
      img.src = URL.createObjectURL(file); img.hidden = false;
      bmsg.textContent = 'Enviando imagem modelo…';
      try {
        const fd = new FormData(); fd.append('file', file);
        const r = await fetch('/api/ui/marketing/email/banner-model', { method: 'POST', body: fd });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Erro ao enviar imagem');
        bannerImageUrl = (await r.json()).banner_image_url;
        const mode = el.querySelector('#emkt-banner-mode');
        if (mode.value === 'ia') mode.value = 'adaptar';
        bmsg.textContent = 'Imagem modelo enviada ✅ A IA monta o banner sobre ela e mostra a prévia para você aprovar.';
      } catch (e) { bannerImageUrl = ''; bmsg.textContent = e.message; }
    });
    el.querySelector('#emkt-capture').addEventListener('submit', async (ev) => {
      ev.preventDefault(); const f = new FormData(ev.target);
      try {
        const r = await api('/api/ui/marketing/email/contacts', { method: 'POST', body: JSON.stringify({
          name: f.get('name'), email: f.get('email'), consent: !!f.get('consent'), source: 'painel' }) });
        msg.textContent = r.status === 'opted_in' ? 'Contato salvo e autorizado ✅'
          : 'Contato salvo sem autorização: fica fora das campanhas até autorizar.';
        ev.target.reset(); refresh(el);
      } catch (e) { msg.textContent = e.message; }
    });

    el.querySelector('#emkt-key-save').addEventListener('click', async () => {
      const input=el.querySelector('#emkt-marketing-key'), st=el.querySelector('#emkt-key-status');
      try { const r=await api('/api/ui/marketing/email/ai/key',{method:'PUT',body:JSON.stringify({key:input.value.trim()})});
        input.value=''; st.textContent=r.message; refresh(el);
      } catch(e){ st.textContent='❌ '+e.message; }
    });
    el.querySelector('#emkt-key-test').addEventListener('click', async (ev) => {
      const st=el.querySelector('#emkt-key-status'); ev.target.disabled=true; st.textContent='Testando a chave do Marketing…';
      try { const r=await api('/api/ui/marketing/email/ai/key/test',{method:'POST',body:'{}'}); st.textContent=r.message; }
      catch(e){ st.textContent='❌ '+e.message; }
      ev.target.disabled=false;
    });
    const esc = (t) => String(t || '').replace(/[&<>"']/g, (ch) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
    el.querySelector('#emkt-ai-generate').addEventListener('click', async (ev) => {
      const btn = ev.target, aiMsg = el.querySelector('#emkt-ai-msg');
      const val = (id) => el.querySelector(id).value.trim();
      btn.disabled = true; btn.textContent = '🤖 Criando variações…';
      try {
        const r = await api('/api/ui/marketing/email/ai/generate', { method: 'POST',
          body: JSON.stringify({ objective: val('#emkt-ai-objective'), offer: val('#emkt-ai-offer'),
            audience: val('#emkt-ai-audience'), tone: val('#emkt-ai-tone'),
            price: val('#emkt-ai-price'), deadline: val('#emkt-ai-deadline'),
            cta_url: val('#emkt-ai-cta'),
            banner_mode: val('#emkt-banner-mode'), banner_style: val('#emkt-banner-style'),
            banner_instruction: val('#emkt-banner-instruction'),
            banner_image_url: bannerImageUrl }) });
        aiMsg.textContent = `${r.warning ? r.warning + ' ' : ''}Pronto ✅ ${r.variants.length} variações com banner criadas. Veja a prévia de cada uma e aprove a que você gostar: nada dispara antes da sua aprovação.`;
        const box = el.querySelector('#emkt-ai-variants'); box.innerHTML = '';
        r.variants.forEach((v, i) => {
          const card = document.createElement('div'); card.className = 'emkt-variant';
          card.innerHTML = `<small>Variação ${i + 1} · assunto</small><b>${esc(v.subject)}</b>
            <small>Prévia na caixa de entrada: ${esc(v.preheader)}</small>
            ${v.banner && v.banner.visual ? `<small>🖼️ Banner: ${esc(v.banner.visual)}</small>` : ''}
            <div class="emkt-preview">${v.preview_html}</div>
            <button type="button" class="emkt-use">✅ Aprovar esta variação e editar</button>`;
          card.querySelector('.emkt-use').addEventListener('click', () => {
            const form = el.querySelector('#emkt-campaign');
            form.querySelector('[name=subject]').value = v.subject;
            form.querySelector('[name=body]').value = v.body_email || v.body_text;
            chosen = { headline: (v.banner && v.banner.headline) || v.headline,
              banner_subheadline: (v.banner && v.banner.subheadline) || '',
              banner_badge: (v.banner && v.banner.badge) || '',
              banner_style: (v.banner && v.banner.style) || 'shelby',
              banner_image_url: (v.banner && v.banner.image_url) || bannerImageUrl,
              cta_text: v.cta_text, cta_url: v.cta_url, banner: true };
            el.querySelector('#emkt-approved').checked = true;
            form.scrollIntoView({ behavior: 'smooth', block: 'center' });
            msg.textContent = 'Variação e banner aprovados ✅ Confira o público e toque Aprovar e enviar: o disparo é automático depois disso.';
          });
          box.appendChild(card);
        });
      } catch (e) { aiMsg.textContent = e.message; }
      btn.disabled = false; btn.textContent = '✨ Gerar 3 variações com IA';
    });
    const payload = (dry) => { const f = new FormData(el.querySelector('#emkt-campaign'));
      return Object.assign({ title: f.get('subject'), subject: f.get('subject'), body: f.get('body'),
        dry_run: dry, banner: true, banner_image_url: bannerImageUrl,
        approved: el.querySelector('#emkt-approved').checked }, chosen,
        { approved: el.querySelector('#emkt-approved').checked }); };
    el.querySelector('#emkt-preview').addEventListener('click', async () => {
      try { const r = await api('/api/ui/marketing/email/campaigns',
        { method: 'POST', body: JSON.stringify(payload(true)) });
        msg.textContent = `${r.would_send} pessoas receberiam agora (${r.waiting_cooldown} aguardando o intervalo de 3 dias).`;
      } catch (e) { msg.textContent = e.message; }
    });
    el.querySelector('#emkt-campaign').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      if (!el.querySelector('#emkt-approved').checked) {
        msg.textContent = 'Veja a prévia do e-mail com o banner e marque a aprovação antes de disparar.'; return; }
      if (!confirm('Você aprovou a prévia. Enviar automático, com banner clicável, para quem autorizou e pode receber agora?')) return;
      try { const r = await api('/api/ui/marketing/email/campaigns',
        { method: 'POST', body: JSON.stringify(payload(false)) });
        msg.textContent = `Campanha enviada: ${r.sent} e-mails ✅`; refresh(el);
      } catch (e) { msg.textContent = e.message; }
    });
    el.querySelector('#emkt-backup-btn').addEventListener('click', async () => {
      try { const r = await api('/api/ui/marketing/email/backup', { method: 'POST' });
        msg.textContent = 'Backup feito: ' + r.files.join(' + '); } catch (e) { msg.textContent = e.message; }
    });
  }
  new MutationObserver(mount).observe(document.body, { childList: true, subtree: true });
  document.addEventListener('DOMContentLoaded', mount);
})();
