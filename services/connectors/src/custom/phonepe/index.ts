import type { RepkateConnector } from '../types.js';
import { phonepeAuth } from './auth.js';
import { phonepeFetch } from './client.js';

export const phonepe: RepkateConnector = {
  provider: 'phonepe',
  auth: phonepeAuth,
  validate: async ({ auth }) => {
    await phonepeFetch('POST', '/v1/merchant/me', auth, {});
    return { valid: true };
  },
  actions: {
    create_order: async (auth, input) => phonepeFetch('POST', '/pg/v1/pay', auth, input),
    check_status: async (auth, input) =>
      phonepeFetch('GET', `/pg/v1/status/${String(input.merchant_transaction_id ?? '')}/${String(input.merchant_id ?? '')}`, auth),
    refund: async (auth, input) => phonepeFetch('POST', '/pg/v1/refund', auth, input),
    get_refund_status: async (auth, input) =>
      phonepeFetch('GET', `/pg/v1/refund/status/${String(input.merchant_transaction_id ?? '')}/${String(input.refund_id ?? '')}`, auth),
  },
};
export default phonepe;
