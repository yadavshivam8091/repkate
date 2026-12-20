import type { RepkateConnector } from '../types.js';
import { udyamAuth } from './auth.js';
import { udyamFetch } from './client.js';

/** Udyam Registration — MSME verification. Public registry, no auth required. */
export const udyam: RepkateConnector = {
  provider: 'udyam',
  auth: udyamAuth,
  validate: async ({ auth }) => {
    await udyamFetch('GET', '/udyam-registration/api/v1/verify/UYAM-XX-00-0000000', auth);
    return { valid: true };
  },
  actions: {
    verify_udyam: async (auth, input) =>
      udyamFetch('GET', `/udyam-registration/api/v1/verify/${String(input.udyam_no ?? '')}`, auth),
    search_by_name: async (auth, input) =>
      udyamFetch('GET', `/udyam-registration/api/v1/search?name=${encodeURIComponent(String(input.name ?? ''))}`, auth),
  },
};
export default udyam;
