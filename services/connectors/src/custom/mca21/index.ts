import type { RepkateConnector } from '../types.js';
import { mca21Auth } from './auth.js';
import { mca21Fetch } from './client.js';

/** MCA21 Public Registry — company and director lookup.
 *  India's Ministry of Corporate Affairs public data. No auth required. */
export const mca21: RepkateConnector = {
  provider: 'mca21',
  auth: mca21Auth,
  validate: async ({ auth }) => {
    await mca21Fetch('GET', '/api/company/v1/L74899DL1995GOI068464', auth);
    return { valid: true };
  },
  actions: {
    company_lookup: async (auth, input) =>
      mca21Fetch('GET', `/api/company/v1/${String(input.cin ?? '')}`, auth),
    director_search: async (auth, input) =>
      mca21Fetch('GET', `/api/director/v1/${String(input.din ?? '')}`, auth),
  },
};

export default mca21;
