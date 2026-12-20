import type { RepkateConnector } from '../types.js';
import { fssaiAuth } from './auth.js';
import { fssaiFetch } from './client.js';

/** FSSAI FoSCoS — food business license verification. Public, no auth required. */
export const fssai: RepkateConnector = {
  provider: 'fssai',
  auth: fssaiAuth,
  validate: async ({ auth }) => {
    await fssaiFetch('GET', '/foscos/api/v1/license/10000000000000', auth);
    return { valid: true };
  },
  actions: {
    verify_license: async (auth, input) =>
      fssaiFetch('GET', `/foscos/api/v1/license/${String(input.license_no ?? '')}`, auth),
    search_by_name: async (auth, input) =>
      fssaiFetch('GET', `/foscos/api/v1/search?name=${encodeURIComponent(String(input.name ?? '') ?? '')}`, auth),
  },
};
export default fssai;
