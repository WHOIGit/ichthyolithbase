// Entry module: registers page components and starts Alpine (CSP build,
// so attribute expressions run without eval).

import Alpine from '../vendor/alpine-csp-3.17.5/module.esm.min.js';
import statusMonitor from './status.js';

Alpine.data('statusMonitor', statusMonitor);
window.Alpine = Alpine;
Alpine.start();
