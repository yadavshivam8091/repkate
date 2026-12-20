import type { RepkateConnector } from '../types.js';
import { flipkartAuth } from './auth.js';
import { flipkartFetch } from './client.js';

/** Flipkart Seller API. Activepieces has no piece for it, so the actions live
 *  here and route through RepkateRunner.
 *
 *  Input keys are the provider-side names produced by `executor.input_map`,
 *  which the catalog declares as identity maps for this provider — so they read
 *  the same snake_case the capability's input_schema exposes. */
export const flipkart: RepkateConnector = {
  provider: 'flipkart',
  auth: flipkartAuth,
  /** Reuses the endpoint `list_returns` already calls, so the probe cannot drift
   *  from a path the connector depends on anyway. A bad token 401s, which the
   *  client turns into the message shown on the connect form. */
  validate: async ({ auth }) => {
    await flipkartFetch('GET', '/v2/returns', auth, undefined, { pageSize: '1' });
    return { valid: true };
  },
  actions: {
    search_shipments: async (auth, input) =>
      flipkartFetch('POST', '/v3/shipments/filter', auth, { filter: input }),
    get_shipment: async (auth, input) =>
      flipkartFetch('GET', `/v3/shipments?shipmentIds=${String(input.shipment_id ?? '')}`, auth),
    generate_label: async (auth, input) =>
      flipkartFetch('POST', '/v3/shipments/labels', auth, { shipmentIds: input.shipment_ids }),
    get_label: async (auth, input) =>
      flipkartFetch('GET', `/v3/shipments/${String(input.shipment_id ?? '')}/labels`, auth),
    get_invoice: async (auth, input) =>
      flipkartFetch('GET', `/v3/shipments/${String(input.shipment_id ?? '')}/invoices`, auth),
    dispatch_shipment: async (auth, input) =>
      flipkartFetch('POST', '/v3/shipments/dispatch', auth, input),
    cancel_shipment: async (auth, input) =>
      flipkartFetch('POST', '/v3/shipments/cancel', auth, input),
    generate_manifest: async (auth, input) =>
      flipkartFetch('POST', '/v3/shipments/manifest', auth, input),
    list_returns: async (auth, input) =>
      flipkartFetch('GET', '/v2/returns', auth, undefined, input as Record<string, string>),
    get_return: async (auth, input) =>
      flipkartFetch('GET', `/v2/returns?returnIds=${String(input.return_id ?? '')}`, auth),
    approve_return: async (auth, input) =>
      flipkartFetch('POST', '/v2/returns/approve', auth, { returnIds: [input.return_id] }),
    reject_return: async (auth, input) =>
      flipkartFetch('POST', '/v2/returns/reject', auth, {
        returnIds: [input.return_id],
        reason: input.reason,
      }),
    schedule_pickup: async (auth, input) =>
      flipkartFetch('POST', '/v2/returns/pickup', auth, input),
    update_listing: async (auth, input) => flipkartFetch('POST', '/listings/v3', auth, input),
    update_price: async (auth, input) =>
      flipkartFetch('POST', '/v3/listings/update/price', auth, input),
    update_inventory: async (auth, input) =>
      flipkartFetch('POST', '/v3/listings/update/inventory', auth, input),
    get_listing: async (auth, input) =>
      flipkartFetch('GET', `/listings/v3/${String(input.sku_id ?? '')}`, auth),
    generate_report: async (auth, input) =>
      flipkartFetch('POST', `/reports/${String(input.report_type ?? '')}`, auth, input),
    get_report: async (auth, input) =>
      flipkartFetch('GET', `/reports/${String(input.report_id ?? '')}/detail`, auth),
  },
};

export default flipkart;
