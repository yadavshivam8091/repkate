import type { RepkateConnector } from '../types.js';
import { tracesAuth } from './auth.js';
import { tracesFetch } from './client.js';

/** TRACES-TDS — PAN verification and 26AS tax credit statement. */
export const traces: RepkateConnector = {
  provider: 'traces',
  auth: tracesAuth,
  validate: async ({ auth }) => {
    await tracesFetch('GET', '/tdscpc/oauth/token', auth);
    return { valid: true };
  },
  actions: {
    verify_pan: async (auth, input) =>
      tracesFetch('GET', `/api/v1/pan/${String(input.pan ?? '')}`, auth),
    check_tds_credit: async (auth, input) =>
      tracesFetch('GET', `/api/v1/tds/credit/${String(input.pan ?? '')}/${String(input.financial_year ?? '')}`, auth),
    download_26as: async (auth, input) =>
      tracesFetch('GET', `/api/v1/26as/${String(input.pan ?? '')}/${String(input.financial_year ?? '')}`, auth),
  },
};
export default traces;
