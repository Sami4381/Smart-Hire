// SmartHire front-end helpers (plain JavaScript, no build step).
document.addEventListener('DOMContentLoaded', () => {
  // Ask before destructive actions: <form data-confirm="...">
  document.querySelectorAll('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  // Show a spinner on slow actions (upload + AI): <form data-loading> with a data-loading-text button.
  document.querySelectorAll('form[data-loading]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (event.defaultPrevented) return;
      const button = form.querySelector('button[type="submit"]');
      if (!button) return;
      button.disabled = true;
      const text = button.dataset.loadingText || 'Working…';
      button.innerHTML = `<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span>${text}`;
    });
  });

  // Check resume size before uploading (FR-15); the server checks again.
  document.querySelectorAll('input[type="file"][data-max-mb]').forEach((input) => {
    input.addEventListener('change', () => {
      const file = input.files[0];
      const maxMb = Number(input.dataset.maxMb);
      const okType = file && /\.(pdf|docx)$/i.test(file.name);
      if (file && (!okType || file.size > maxMb * 1024 * 1024)) {
        input.setCustomValidity(!okType ? 'Please choose a PDF or DOCX file.' : `The file must be smaller than ${maxMb} MB.`);
        input.reportValidity();
      } else {
        input.setCustomValidity('');
      }
    });
  });

  // Refresh the page when a background analysis finishes.
  const polling = document.querySelectorAll('[data-poll-url][data-status]');
  if (polling.length) {
    let rounds = 0;
    const timer = setInterval(async () => {
      rounds += 1;
      if (rounds > 45) return clearInterval(timer); // stop after about 3 minutes
      for (const el of polling) {
        try {
          const res = await fetch(el.dataset.pollUrl, { headers: { Accept: 'application/json' } });
          if (!res.ok) continue;
          const data = await res.json();
          if (data.status !== el.dataset.status && !['queued', 'running'].includes(data.status)) {
            clearInterval(timer);
            window.location.reload();
            return;
          }
        } catch (err) { /* network hiccup: try again next round */ }
      }
    }, 4000);
  }

  // Show / hide password: <button data-toggle-password="input-id">
  document.querySelectorAll('[data-toggle-password]').forEach((button) => {
    const input = document.getElementById(button.dataset.togglePassword);
    if (!input) return;
    button.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      const label = show ? 'Hide password' : 'Show password';
      button.setAttribute('aria-label', label);
      button.title = label;
      input.focus({ preventScroll: true });
      input.setSelectionRange(input.value.length, input.value.length);
    });
  });

  // "Passwords match" hint under a confirm box: <input data-match="other-id">
  document.querySelectorAll('input[data-match]').forEach((confirm) => {
    const original = document.getElementById(confirm.dataset.match);
    const hint = document.querySelector(`[data-match-hint="${confirm.id}"]`);
    if (!original || !hint) return;
    const update = () => {
      if (!confirm.value) { hint.textContent = ''; return; }
      const same = confirm.value === original.value;
      hint.textContent = same ? '\u2713 Passwords match' : 'Passwords do not match yet';
      hint.className = `small mt-n2 mb-3 match-hint ${same ? 'text-success' : 'text-danger'}`;
    };
    confirm.addEventListener('input', update);
    original.addEventListener('input', update);
  });

  // Log in / Create account on one page, switched with an animation and no reload.
  const auth = document.querySelector('[data-auth]');
  if (auth) {
    const panes = auth.querySelector('[data-auth-panes]');
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const paths = { login: '/login', register: '/register' };

    const setInert = () => {
      auth.querySelectorAll('[data-pane]').forEach((pane) => {
        pane.inert = pane.dataset.pane !== auth.dataset.mode;
      });
      auth.querySelectorAll('.auth-tab').forEach((tab) => {
        tab.setAttribute('aria-selected', String(tab.dataset.authTab === auth.dataset.mode));
      });
    };

    const switchTo = (mode, focus) => {
      if (mode === auth.dataset.mode) return;
      const startHeight = panes.offsetHeight;
      auth.dataset.mode = mode;
      setInert();
      if (!reduceMotion) {
        const endHeight = panes.offsetHeight;
        panes.style.height = `${startHeight}px`;
        void panes.offsetHeight; // apply the start height before animating
        panes.style.height = `${endHeight}px`;
        const done = (event) => {
          if (event.target !== panes || event.propertyName !== 'height') return;
          panes.style.height = '';
          panes.removeEventListener('transitionend', done);
        };
        panes.addEventListener('transitionend', done);
      }
      document.title = auth.dataset[mode === 'login' ? 'titleLogin' : 'titleRegister'];
      history.replaceState(null, '', paths[mode]);
      if (focus) {
        const first = auth.querySelector(`[data-pane="${mode}"] input:not([type="hidden"]):not(.btn-check)`);
        if (first) setTimeout(() => first.focus({ preventScroll: true }), reduceMotion ? 0 : 250);
      }
    };

    auth.querySelectorAll('[data-auth-tab]').forEach((link) => {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        switchTo(link.dataset.authTab, true);
      });
    });
    // Arrow keys move between the two tabs (ARIA tab pattern).
    auth.querySelector('[role="tablist"]').addEventListener('keydown', (event) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      const next = auth.dataset.mode === 'login' ? 'register' : 'login';
      switchTo(next, false);
      auth.querySelector(`.auth-tab[data-auth-tab="${next}"]`).focus();
    });
    setInert();
  }
});
