import type { RepkateConnector } from '../types.js';
import { gstnAuth } from './auth.js';
import { gstnFetch } from './client.js';

/** GSTN Public APIs — GSTIN verification and taxpayer search.
 *  These are completely open — no authentication required. */
export const gstn: RepkateConnector = {
  provider: 'gstn',
  auth: gstnAuth,
  validate: async ({ auth }) => {
    await gstnFetch('GET', '/commonapi/v1.0/search/27AABCG2207R1Z6', auth);
    return { valid: true };
  },
  actions: {
    verify_gstin: async (auth, input) =>
      gstnFetch('GET', `/commonapi/v1.0/search/${String(input.gstin ?? '')}`, auth),
    search_taxpayer: async (auth, input) =>
      gstnFetch('GET', `/commonapi/v1.0/taxpayer/${String(input.gstin ?? '')}`, auth),
  },
};

export default gstn;
