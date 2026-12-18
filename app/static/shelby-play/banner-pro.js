/* SHELBY SYSTEMS — banner carrossel premium com arte própria por slide (Visão geral).
   Assume o #shelby-hero removendo os IDs do carrossel antigo do panel.js
   (setupHeroCarousel passa a sair cedo, sem erro) e roda o seu próprio ciclo:
   atendimento → marketing → Pix/vendas → IA, um por vez, com pausa em
   hover/toque/foco e respeito a prefers-reduced-motion. */
(function () {
  var hero = document.getElementById('shelby-hero');
  if (!hero || hero.dataset.bannerPro) return;
  hero.dataset.bannerPro = '1';

  var slides = [
    {
      kicker: 'BEM-VINDO AO SHELBY SYSTEMS',
      title: 'Atendimento que <span>encanta</span>, 24 horas',
      text: 'Seu cliente é respondido na hora, no WhatsApp e no Telegram, sem você precisar estar online.',
      next: 'Marketing que converte',
      art: '/static/shelby-play/banner-atendimento-v2.jpg?v=3.1.0',
      chip: 'WhatsApp respondido&nbsp;<b>agora</b>'
    },
    {
      kicker: 'MARKETING SHELBY',
      title: 'Marketing que <span>converte</span> sozinho',
      text: 'Campanhas para o público certo, com a segmentação automática da Shelby.',
      next: 'Pix que confirma sozinho',
      art: '/static/shelby-play/banner-marketing-v2.jpg?v=3.1.0',
      chip: 'Campanha ativa&nbsp;<b>+128%</b>'
    },
    {
      kicker: 'VENDAS · PIX',
      title: 'Vendeu, o Pix <span>confirma sozinho</span>',
      text: 'Pagamento aprovado e entrega automática na Área do Cliente, sem conferência manual.',
      next: 'Assistente IA no Suporte',
      art: '/static/shelby-play/banner-pix-v2.jpg?v=3.1.0',
      chip: 'Pix aprovado&nbsp;<b>agora</b>'
    },
    {
      kicker: 'ASSISTENTE IA',
      title: 'Suporte que <span>resolve por você</span>',
      text: 'A IA tira dúvidas e resolve o atendimento; você só entra quando realmente precisa.',
      next: 'Atendimento que encanta',
      art: '/static/shelby-play/banner-ia-v2.jpg?v=3.1.0',
      chip: 'IA respondendo&nbsp;<b>24h</b>'
    }
  ];

  hero.classList.add('banner-pro');
  hero.setAttribute('aria-label', 'Destaques do Shelby Systems');
  hero.innerHTML =
    '<div class="bp-copy" aria-live="polite">' +
      '<div class="bp-kicker"></div>' +
      '<h2></h2>' +
      '<p></p>' +
      '<div class="bp-next">A seguir&nbsp;·&nbsp;<b></b></div>' +
    '</div>' +
    '<div class="bp-foot">' +
      '<div class="bp-dots" role="tablist" aria-label="Mensagens do banner"></div>' +
      '<div class="bp-chip"><span class="bp-cdot"></span><span class="bp-chip-text"></span></div>' +
    '</div>' +
    slides.map(function (sl, i) {
      return '<img class="bp-art' + (i === 0 ? ' on' : '') + '" data-bp-art="' + i + '" src="' + sl.art + '" alt="" aria-hidden="true" decoding="async">';
    }).join('');

  var kicker = hero.querySelector('.bp-kicker'),
      title = hero.querySelector('h2'),
      text = hero.querySelector('p'),
      next = hero.querySelector('.bp-next b'),
      chip = hero.querySelector('.bp-chip-text'),
      dotsBox = hero.querySelector('.bp-dots'),
      arts = Array.prototype.slice.call(hero.querySelectorAll('.bp-art'));

  var index = 0, paused = false, timer = null;
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)');

  dotsBox.innerHTML = slides.map(function (_, i) {
    return '<button type="button" role="tab" aria-label="Mostrar mensagem ' + (i + 1) + ' de ' + slides.length + '" data-bp-index="' + i + '"></button>';
  }).join('');
  var dots = Array.prototype.slice.call(dotsBox.querySelectorAll('button'));

  function paint() {
    var slide = slides[index];
    kicker.textContent = slide.kicker;
    title.innerHTML = slide.title;
    text.textContent = slide.text;
    next.textContent = slide.next;
    chip.innerHTML = slide.chip;
    arts.forEach(function (img, i) { img.classList.toggle('on', i === index); });
    dots.forEach(function (dot, i) {
      dot.classList.toggle('on', i === index);
      dot.setAttribute('aria-selected', String(i === index));
    });
  }

  function show(i) {
    if (i === index) { paint(); return; }
    hero.classList.add('bp-changing');
    setTimeout(function () {
      index = i;
      paint();
      hero.classList.remove('bp-changing');
    }, reduced.matches ? 0 : 320);
  }

  function restart() {
    clearInterval(timer);
    timer = setInterval(function () {
      if (!paused && !document.hidden && !hero.hidden && !reduced.matches) {
        show((index + 1) % slides.length);
      }
    }, 5500);
  }

  dots.forEach(function (dot) {
    dot.addEventListener('click', function () {
      show(Number(dot.dataset.bpIndex));
      restart();
    });
  });

  hero.addEventListener('mouseenter', function () { paused = true; });
  hero.addEventListener('mouseleave', function () { paused = false; });
  hero.addEventListener('focusin', function () { paused = true; });
  hero.addEventListener('focusout', function () { paused = false; });
  hero.addEventListener('touchstart', function () { paused = true; }, { passive: true });
  hero.addEventListener('touchend', function () {
    setTimeout(function () { paused = false; }, 4000);
  }, { passive: true });

  arts.forEach(function (img) {
    img.addEventListener('error', function () {
      if (!img.dataset.retried) { img.dataset.retried = '1'; img.src = img.getAttribute('src').split('?')[0]; }
    });
  });
  paint();
  restart();
})();
