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
});
