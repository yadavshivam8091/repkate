import type { RepkateConnector } from '../types.js';
import { delhiveryAuth } from './auth.js';
import { delhiveryFetch, listWarehouses } from './client.js';

/** Delhivery — India's #1 logistics and supply chain company.
 *  REST API with API key auth via Authorization: Token header. */
export const delhivery: RepkateConnector = {
  provider: 'delhivery',
  auth: delhiveryAuth,
  validate: async ({ auth }) => {
    await listWarehouses(auth);
    return { valid: true };
  },
  actions: {
    // ─── Orders / Shipments ──────────────────────────────────────
    create_shipment: async (auth, input) =>
      delhiveryFetch('POST', '/api/cmu/create.json', auth, { shipments: [input] }),
    push_to_wms: async (auth, input) =>
      delhiveryFetch('POST', '/api/cmu/push.json', auth, input),
    get_shipment: async (auth, input) =>
      delhiveryFetch('GET', `/api/cmu/get.json?waybill=${String(input.waybill ?? '')}`, auth),

    // ─── Tracking ───────────────────────────────────────────────
    track_packet: async (auth, input) =>
      delhiveryFetch('GET', `/api/v1/packages/json/?waybill=${String(input.waybill ?? '')}`, auth),
    track_multiple: async (auth, input) =>
      delhiveryFetch('POST', '/api/v1/packages/json/', auth, { waybill: input.waybills }),
    track_by_ref: async (auth, input) =>
      delhiveryFetch('GET', `/api/v1/packages/json/?ref_ids=${String(input.ref_id ?? '')}`, auth),

    // ─── Rates ──────────────────────────────────────────────────
    check_serviceability: async (auth, input) =>
      delhiveryFetch('POST', '/api/kinko/v1/invoice/charges/shipping/check.json', auth, input),
    get_rates: async (auth, input) =>
      delhiveryFetch('POST', '/api/kinko/v1/invoice/charges/shipping/estimate.json', auth, input),

    // ─── Pickup ─────────────────────────────────────────────────
    request_pickup: async (auth, input) =>
      delhiveryFetch('POST', '/fm/request/new/', auth, input),
    get_pickup: async (auth, input) =>
      delhiveryFetch('GET', `/fm/request/${String(input.pickup_id ?? '')}/`, auth),

    // ─── Cancel ─────────────────────────────────────────────────
    cancel_shipment: async (auth, input) =>
      delhiveryFetch('POST', '/api/cmu/cancel.json', auth, { waybill: input.waybill }),
    cancel_pickup: async (auth, input) =>
      delhiveryFetch('POST', '/fm/request/cancel/', auth, { pickup_id: input.pickup_id }),

    // ─── Returns ────────────────────────────────────────────────
    create_returns: async (auth, input) =>
      delhiveryFetch('POST', '/api/cmu/create.json', auth, { shipments: [{ ...input, returns: true }] }),

    // ─── Warehouse ──────────────────────────────────────────────
    list_warehouses: async (auth, _input) => listWarehouses(auth),
    get_warehouse: async (auth, input) =>
      delhiveryFetch('GET', `/api/backend/clientwarehouse/${String(input.warehouse_id ?? '')}/`, auth),
  },
};

export default delhivery;
