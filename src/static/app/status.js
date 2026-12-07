// Alpine component for the Overview stack-status panel.

import { api, problem } from './api.js';

function badgeClass(state) {
  if (state === 'ok') return 'text-bg-success';
  if (state === 'unconfigured') return 'text-bg-secondary';
  if (state === 'error') return 'text-bg-danger';
  return 'text-bg-light text-dark';
}

export default function statusMonitor() {
  return {
    loading: false,
    error: '',
    services: {
      catalogue: { state: 'checking', detail: '' },
      prefect: { state: 'checking', detail: '' },
      storage: { state: 'checking', detail: '' },
    },

    get catalogueState() { return this.services.catalogue.state; },
    get catalogueDetail() { return this.services.catalogue.detail; },
    get catalogueBadge() { return badgeClass(this.services.catalogue.state); },

    get prefectState() { return this.services.prefect.state; },
    get prefectDetail() { return this.services.prefect.detail; },
    get prefectBadge() { return badgeClass(this.services.prefect.state); },

    get storageState() { return this.services.storage.state; },
    get storageDetail() { return this.services.storage.detail; },
    get storageBadge() { return badgeClass(this.services.storage.state); },

    async refresh() {
      this.loading = true;
      this.error = '';
      try {
        const res = await api('GET', '/status');
        if (!res.ok) {
          this.error = problem(res);
          return;
        }
        this.services = res.data;
      } catch (err) {
        this.error = `Could not reach status endpoint: ${err.message}`;
      } finally {
        this.loading = false;
      }
    },
  };
}
