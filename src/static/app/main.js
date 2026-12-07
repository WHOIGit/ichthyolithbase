// Entry module: configures HTMX (strict CSP + CSRF) and starts Alpine (CSP build).

import Alpine from '../vendor/alpine-csp-3.17.5/module.esm.min.js';
import statusMonitor from './status.js';

function csrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || '';
}

function initHtmx() {
  if (window.htmx) {
    // Keep HTMX strictly CSP-compliant (never use eval).
    window.htmx.config.allowEval = false;
  }

  document.body.addEventListener('htmx:configRequest', event => {
    const verb = (event.detail.verb || 'get').toUpperCase();
    if (verb !== 'GET' && verb !== 'HEAD') {
      event.detail.headers['X-CSRFToken'] = csrfToken();
    }
  });

  // Automatically show the shared Bootstrap modal whenever HTMX swaps into #app-modal-content.
  document.body.addEventListener('htmx:afterSwap', event => {
    if (event.detail.target && event.detail.target.id === 'app-modal-content') {
      const modalEl = document.getElementById('app-modal');
      if (modalEl && window.bootstrap) {
        window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
      }
    }
  });
}

Alpine.data('statusMonitor', statusMonitor);
window.Alpine = Alpine;
Alpine.start();

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initHtmx);
} else {
  initHtmx();
}
