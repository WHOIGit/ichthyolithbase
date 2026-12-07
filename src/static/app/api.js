// Calls to /api/v1 with the Django session. Writes send the CSRF token carried
// in <meta name="csrf-token"> (base.html); there is no CSRF cookie (CSRF_USE_SESSIONS).

function csrfToken() {
  return document.querySelector('meta[name="csrf-token"]')?.content || '';
}

/** Returns {status, ok, data}; never throws for HTTP errors. */
export async function api(method, path, body, headers = {}) {
  const opts = {
    method,
    credentials: 'same-origin',
    headers: { Accept: 'application/json', ...headers },
  };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  if (method !== 'GET') opts.headers['X-CSRFToken'] = csrfToken();
  const response = await fetch('/api/v1' + path, opts);
  const json = (response.headers.get('Content-Type') || '').includes('application/json');
  return {
    status: response.status,
    ok: response.ok,
    data: json ? await response.json() : null,
  };
}

export function problem(result) {
  return result.data?.detail || `Request failed (HTTP ${result.status}).`;
}

export function pageData() {
  const el = document.getElementById('page-data');
  return el ? JSON.parse(el.textContent) : {};
}
