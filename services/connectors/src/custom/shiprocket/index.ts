import type { RepkateConnector } from '../types.js';
import { shiprocketAuth } from './auth.js';
import { shiprocketFetch } from './client.js';

/** Shiprocket — India's leading multi-carrier shipping aggregator.
 *  25+ courier partners, NDR management, rates, tracking, returns. */
export const shiprocket: RepkateConnector = {
  provider: 'shiprocket',
  auth: shiprocketAuth,
  validate: async ({ auth }) => {
    await shiprocketFetch('GET', '/orders?page=1&per_page=1', auth);
    return { valid: true };
  },
  actions: {
    // ─── Orders ──────────────────────────────────────────────────
    create_order: async (auth, input) =>
      shiprocketFetch('POST', '/orders/create/adhoc', auth, input),
    list_orders: async (auth, input) =>
      shiprocketFetch('GET', '/orders', auth, undefined, input as Record<string, string>),
    get_order: async (auth, input) =>
      shiprocketFetch('GET', `/orders/show/${String(input.order_id ?? '')}`, auth),
    cancel_order: async (auth, input) =>
      shiprocketFetch('POST', '/orders/cancel', auth, { ids: [input.order_id] }),

    // ─── Shipping ───────────────────────────────────────────────
    generate_awb: async (auth, input) =>
      shiprocketFetch('POST', '/courier/assign/awb', auth, input),
    generate_label: async (auth, input) =>
      shiprocketFetch('POST', '/courier/generate/label', auth, { shipment_id: [input.shipment_id] }),
    generate_manifest: async (auth, input) =>
      shiprocketFetch('POST', '/manifests/generate', auth, { shipment_id: [input.shipment_id] }),
    request_pickup: async (auth, input) =>
      shiprocketFetch('POST', '/courier/generate/pickup', auth, { shipment_id: [input.shipment_id] }),

    // ─── Tracking ───────────────────────────────────────────────
    track_shipment: async (auth, input) =>
      shiprocketFetch('GET', `/courier/track/awb/${String(input.awb ?? '')}`, auth),
    track_shipments: async (auth, input) =>
      shiprocketFetch('POST', '/courier/track/shipment', auth, input),

    // ─── Rates ──────────────────────────────────────────────────
    check_serviceability: async (auth, input) =>
      shiprocketFetch('GET', '/courier/serviceability', auth, undefined, input as Record<string, string>),
    get_rates: async (auth, input) =>
      shiprocketFetch('POST', '/courier/rates', auth, input),

    // ─── Returns / NDR ──────────────────────────────────────────
    create_return: async (auth, input) =>
      shiprocketFetch('POST', '/orders/create/return', auth, input),
    list_ndr: async (auth, input) =>
      shiprocketFetch('GET', '/ndr', auth, undefined, input as Record<string, string>),
    process_ndr: async (auth, input) =>
      shiprocketFetch('POST', '/ndr/action', auth, input),
  },
};

export default shiprocket;
