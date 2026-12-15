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
    [email, password, otp].forEach((field) => field.removeAttribute('aria-invalid'));
  }

  [email, password, otp].forEach((field) => {
    field.addEventListener('input', () => field.removeAttribute('aria-invalid'));
  });

  details2fa.addEventListener('toggle', () => {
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
    if (otp.value && !/^\d{6}$/.test(otp.value.trim())) {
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
          otp: otp.value.trim(),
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
