import type { RepkateConnector } from '../types.js';
import { paytmAuth } from './auth.js';
import { paytmFetch } from './client.js';

export const paytm: RepkateConnector = {
  provider: 'paytm',
  auth: paytmAuth,
  validate: async ({ auth }) => {
    await paytmFetch('POST', '/theia/api/v1/initiateTransaction', auth, { requestType: 'NULL', mid: '' });
    return { valid: true };
  },
  actions: {
    create_transaction: async (auth, input) => paytmFetch('POST', '/theia/api/v1/initiateTransaction', auth, input),
    check_status: async (auth, input) => paytmFetch('POST', '/v3/order/status', auth, input),
    refund: async (auth, input) => paytmFetch('POST', '/v2/refund', auth, input),
    get_refund_status: async (auth, input) => paytmFetch('POST', '/v2/refund/status', auth, input),
  },
};
export default paytm;
