import type { RepkateConnector } from '../types.js';
import { bharatpeAuth } from './auth.js';
import { bharatpeFetch } from './client.js';

export const bharatpe: RepkateConnector = {
  provider: 'bharatpe',
  auth: bharatpeAuth,
  validate: async ({ auth }) => {
    await bharatpeFetch('GET', '/api/v1/merchant/profile', auth);
    return { valid: true };
  },
  actions: {
    create_qr: async (auth, input) => bharatpeFetch('POST', '/api/v1/upi/qr', auth, input),
    check_payment: async (auth, input) =>
      bharatpeFetch('GET', `/api/v1/upi/checkstatus/${String(input.transaction_id ?? '')}`, auth),
    list_transactions: async (auth, input) =>
      bharatpeFetch('POST', '/api/v1/transactions/list', auth, input),
    create_payout: async (auth, input) => bharatpeFetch('POST', '/api/v1/payout', auth, input),
  },
};
export default bharatpe;
