/* Chuva de caracteres estilo Matrix no fundo do login, nas duas
   versões: verde clássico do filme descendo sem parar, também atrás
   do robô. Canvas leve atrás de tudo (~60fps, DPR limitado), pausa
   com a aba oculta e, com prefers-reduced-motion, desenha um quadro
   estático. Só roda na página final (classe login-final). */
(() => {
  if (!document.body.classList.contains('login-final')) return;
  const canvas = document.querySelector('.login-matrix');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const CHARS = 'アィウェオカキクケコサシスセソタチツテトナニヌネノハヒフヘホ0123456789<>/\\|+=*#$%&SHELBY';
  const FONT = 15;   /* tamanho do caractere (px) */
  const STEP = 13;   /* distância entre colunas (px) */
  let W = 0, H = 0, cols = [], raf = 0, last = 0, resizeTimer = 0;

  const randChar = () => CHARS[(Math.random() * CHARS.length) | 0];

  function makeCol(x, spread) {
    const len = 15 + ((Math.random() * 16) | 0);
    return {
      x,
      y: spread ? Math.random() * (H + len * FONT * 0.4) - len * FONT * 0.25 : -(Math.random() * H * 0.7),
      speed: 165 + Math.random() * 190, /* px/s */
      len,
      chars: Array.from({ length: len }, randChar),
    };
  }

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    cols = [];
    for (let x = STEP / 2; x < W; x += STEP) cols.push(makeCol(x, true));
    if (reduced.matches) draw(0); /* quadro estático */
  }

  function draw(dt) {
    ctx.clearRect(0, 0, W, H);
    ctx.font = '600 ' + FONT + 'px "Courier New", ui-monospace, monospace';
    ctx.textAlign = 'center';
    for (const col of cols) {
      col.y += col.speed * dt;
      if (col.y - col.len * FONT > H) Object.assign(col, makeCol(col.x, false));
      if (Math.random() < 0.14) col.chars[(Math.random() * col.len) | 0] = randChar();
      for (let i = 0; i < col.len; i++) {
        const yy = col.y - i * FONT;
        if (yy < -FONT || yy > H + FONT) continue;
        /* Matrix VERDE clássico: cabeça branco-esverdeada, segundo
           caractere verde vivo e rastro verde desvanecendo */
        if (i === 0) {
          ctx.fillStyle = 'rgba(224,255,232,.98)';
        } else if (i === 1) {
          ctx.fillStyle = 'rgba(140,255,170,.95)';
        } else {
          const t = 1 - i / col.len;
          const a = 0.14 + 0.84 * t * t;
          ctx.fillStyle = 'rgba(0,255,65,' + a.toFixed(3) + ')';
        }
        ctx.fillText(col.chars[i], col.x, yy);
      }
    }
  }

  function frame(ts) {
    raf = requestAnimationFrame(frame);
    if (ts - last < 16) return;      /* ~60fps, movimento contínuo */
    const dt = Math.min(0.05, (ts - last) / 1000 || 0.033);
    last = ts;
    draw(dt);
  }

  function start() {
    if (reduced.matches || document.hidden || raf) return;
    last = 0;
    raf = requestAnimationFrame(frame);
  }
  function stop() {
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
  }

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop(); else start();
  });
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(resize, 150);
  });
  if (reduced.addEventListener) {
    reduced.addEventListener('change', () => { stop(); resize(); start(); });
  }

  resize();
  start();
})();

(() => {
  const form = document.querySelector('#login-form');
  const errorBox = document.querySelector('#error');
  const submit = form.querySelector('button[type=submit]');
  const submitText = submit.querySelector('.submit-text');
  const spinner = submit.querySelector('.submit-spinner');
  const email = document.querySelector('#email');
  const password = document.querySelector('#password');
  const otp = document.querySelector('#otp');
  const details2fa = document.querySelector('#login-2fa');

  const messages = {
    401: 'Dados de acesso inválidos. Confira e-mail, senha e, se usar, o código do autenticador.',
    403: 'Origem não autorizada. Recarregue a página e tente novamente.',
    422: 'Confira os campos preenchidos e tente novamente.',
    429: 'Muitas tentativas. Aguarde 15 minutos e tente novamente.',
  };

  function showError(message, focusTarget) {
    errorBox.textContent = message;
    if (focusTarget) {
      focusTarget.setAttribute('aria-invalid', 'true');
      focusTarget.focus({ preventScroll: false });
    } else {
      errorBox.focus({ preventScroll: false });
    }
  }

  function clearError() {
    errorBox.textContent = '';
    [email, password, otp].filter(Boolean).forEach((field) => field.removeAttribute('aria-invalid'));
  }

  [email, password, otp].filter(Boolean).forEach((field) => {
    field.addEventListener('input', () => field.removeAttribute('aria-invalid'));
  });

  if (details2fa && otp) details2fa.addEventListener('toggle', () => {
    if (details2fa.open) otp.focus();
  });

  document.querySelector('#toggle-password').addEventListener('click', (event) => {
    const button = event.currentTarget;
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    button.querySelector('.icon-eye').hidden = show;
    button.querySelector('.icon-eye-off').hidden = !show;
    button.setAttribute('aria-label', show ? 'Ocultar senha' : 'Mostrar senha');
    button.setAttribute('aria-pressed', String(show));
    password.focus();
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    clearError();

    const emailValue = email.value.trim().toLowerCase();
    email.value = emailValue;
    if (!emailValue || !email.checkValidity()) {
      showError('Informe um e-mail válido.', email);
      return;
    }
    if (!password.value) {
      showError('Informe sua senha.', password);
      return;
    }
    if (otp && otp.value && !/^\d{6}$/.test(otp.value.trim())) {
      details2fa.open = true;
      showError('O código do autenticador deve ter 6 números.', otp);
      return;
    }

    submit.disabled = true;
    form.setAttribute('aria-busy', 'true');
    submitText.textContent = 'Entrando…';
    spinner.hidden = false;

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);

    try {
      const response = await fetch('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: emailValue,
          password: password.value,
          otp: otp ? otp.value.trim() : '',
        }),
        signal: controller.signal,
      });

      let data = null;
      try { data = await response.json(); } catch { /* resposta sem JSON */ }

      if (!response.ok) {
        const detail = data && typeof data.detail === 'string' ? data.detail : null;
        const message = messages[response.status] || detail ||
          'Não foi possível entrar agora. Tente novamente em instantes.';
        showError(message, response.status === 401 ? password : null);
        return;
      }

      location.href = '/';
    } catch (err) {
      if (err && err.name === 'AbortError') {
        showError('A conexão demorou demais. Confira sua internet e tente novamente.');
      } else {
        showError('Sem conexão com o servidor. Confira sua internet e tente novamente.');
      }
    } finally {
      clearTimeout(timeout);
      submit.disabled = false;
      form.removeAttribute('aria-busy');
      submitText.textContent = 'Entrar na central';
      spinner.hidden = true;
    }
  });
})();

/* Parallax discreto da cena final (desktop, ponteiro fino). */
(() => {
  if (!document.body.classList.contains('login-final')) return;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  if (!window.matchMedia('(pointer: fine)').matches || reduced.matches) return;
  let raf = 0;
  window.addEventListener('pointermove', (event) => {
    if (raf) return;
    raf = requestAnimationFrame(() => {
      raf = 0;
      const x = (event.clientX / window.innerWidth - 0.5) * 2;
      const y = (event.clientY / window.innerHeight - 0.5) * 2;
      document.body.style.setProperty('--px', x.toFixed(3));
      document.body.style.setProperty('--py', y.toFixed(3));
    });
  }, { passive: true });
})();
