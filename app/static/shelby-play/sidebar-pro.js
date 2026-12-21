/* Shelby Systems · menu lateral agrupado.
   Só reorganiza os botões existentes: nenhuma função é removida e os
   ouvintes de clique/navegação/busca dos botões originais são preservados. */
(() => {
  // Comercial: o dia a dia do negócio fica visível no topo do menu.
  const MAIN = ['dashboard', 'customers', 'clientarea', 'orders', 'tickets', 'marketing'];
  const GROUPS = [
    // Catálogo e acesso também é comercial: planos, testes, aplicativos,
    // portal e bots/serviços vendidos.
    { id: 'catalogo', label: 'Catálogo e acesso', icon: '▦', pages: ['plans', 'trials', 'apps', 'portal', 'services'] },
    // Automações: só o controle/uso dos bots e o estúdio que os configura.
    { id: 'automacoes', label: 'Automações', icon: '⚡', pages: ['robots', 'studio'] },
    { id: 'conteudo', label: 'Conteúdo e suporte', icon: '▤', pages: ['tutorials'] },
    { id: 'sistema', label: 'Sistema', icon: '⚙', pages: ['integrations', 'connections', 'settings', 'audit'] },
  ];

  function build() {
    const nav = document.querySelector('#sidebar nav');
    if (!nav || nav.dataset.grouped) return;
    const byPage = {};
    nav.querySelectorAll('button[data-page]').forEach((b) => { byPage[b.dataset.page] = b; });
    if (!byPage.dashboard) return;
    nav.dataset.grouped = '1';
    document.querySelectorAll('#sidebar .nav-label').forEach((el) => el.remove());

    const frag = document.createDocumentFragment();
    const handled = new Set();
    MAIN.forEach((p) => { if (byPage[p]) { handled.add(p); frag.appendChild(byPage[p]); } });

    GROUPS.forEach((group) => {
      const items = group.pages.map((p) => byPage[p]).filter(Boolean);
      if (!items.length) return;
      const wrap = document.createElement('div');
      wrap.className = 'nav-group';
      wrap.dataset.group = group.id;
      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'nav-group-toggle';
      toggle.setAttribute('aria-expanded', 'false');
      toggle.innerHTML = '<span aria-hidden="true">' + group.icon + '</span><span>' + group.label + '</span><span class="nav-group-chevron" aria-hidden="true">⌄</span>';
      const box = document.createElement('div');
      box.className = 'nav-group-items';
      box.hidden = true;
      items.forEach((b) => { handled.add(b.dataset.page); box.appendChild(b); });
      const setOpen = (open) => {
        wrap.classList.toggle('open', open);
        box.hidden = !open;
        toggle.setAttribute('aria-expanded', String(open));
        try { localStorage.setItem('shelby-nav-' + group.id, open ? '1' : '0'); } catch (e) {}
      };
      toggle.addEventListener('click', () => setOpen(box.hidden));
      let saved = null;
      try { saved = localStorage.getItem('shelby-nav-' + group.id); } catch (e) {}
      if (saved === '1' || items.some((b) => b.classList.contains('active'))) setOpen(true);
      wrap.appendChild(toggle);
      wrap.appendChild(box);
      frag.appendChild(wrap);
      // Se a navegação/busca ativar uma página do grupo, abre o grupo.
      const observer = new MutationObserver(() => {
        if (items.some((b) => b.classList.contains('active')) && box.hidden) setOpen(true);
      });
      items.forEach((b) => observer.observe(b, { attributes: true, attributeFilter: ['class'] }));
    });

    // Qualquer botão futuro/desconhecido continua visível no fim do menu.
    Object.entries(byPage).forEach(([p, b]) => { if (!handled.has(p)) frag.appendChild(b); });
    nav.appendChild(frag);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build);
  else build();
})();
