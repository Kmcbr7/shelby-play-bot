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
      <form id="emkt-campaign">
        <input name="subject" required placeholder="Assunto do e-mail">
        <textarea name="body" required rows="4" placeholder="Mensagem… use {primeiro_nome} para personalizar"></textarea>
        <div class="emkt-actions">
          <button type="button" id="emkt-preview">Ver quem receberia</button>
          <button type="submit" class="emkt-send">Enviar campanha</button>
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
    const msg = el.querySelector('#emkt-msg');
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
    const payload = (dry) => { const f = new FormData(el.querySelector('#emkt-campaign'));
      return { title: f.get('subject'), subject: f.get('subject'), body: f.get('body'), dry_run: dry }; };
    el.querySelector('#emkt-preview').addEventListener('click', async () => {
      try { const r = await api('/api/ui/marketing/email/campaigns',
        { method: 'POST', body: JSON.stringify(payload(true)) });
        msg.textContent = `${r.would_send} pessoas receberiam agora (${r.waiting_cooldown} aguardando o intervalo de 3 dias).`;
      } catch (e) { msg.textContent = e.message; }
    });
    el.querySelector('#emkt-campaign').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      if (!confirm('Enviar a campanha para quem autorizou e pode receber agora?')) return;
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
