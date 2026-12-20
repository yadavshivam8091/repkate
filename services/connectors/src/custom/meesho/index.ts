import type { RepkateConnector } from '../types.js';
import { meeshoAuth } from './auth.js';
import { meeshoFetch } from './client.js';

/** Meesho Supplier API — India's #1 social commerce platform.
 *  Activepieces has no piece for it. All 27 actions live here and route
 *  through RepkateRunner. */
export const meesho: RepkateConnector = {
  provider: 'meesho',
  auth: meeshoAuth,
  /** Reuses the endpoint `list_products` already calls so the probe
   *  cannot drift from a path the connector depends on. */
  validate: async ({ auth }) => {
    await meeshoFetch('GET', '/catalog/v1/products?limit=1', auth);
    return { valid: true };
  },
  actions: {
    // ─── Catalog ──────────────────────────────────────────────────
    create_product: async (auth, input) =>
      meeshoFetch('POST', '/catalog/v1/products', auth, input),
    update_product: async (auth, input) =>
      meeshoFetch('PUT', `/catalog/v1/products/${String(input.product_id ?? '')}`, auth, input),
    get_product: async (auth, input) =>
      meeshoFetch('GET', `/catalog/v1/products/${String(input.product_id ?? '')}`, auth),
    list_products: async (auth, input) =>
      meeshoFetch('GET', '/catalog/v1/products', auth, undefined, input as Record<string, string>),
    delete_product: async (auth, input) =>
      meeshoFetch('DELETE', `/catalog/v1/products/${String(input.product_id ?? '')}`, auth),
    bulk_upload_products: async (auth, input) =>
      meeshoFetch('POST', '/catalog/v1/products/bulk', auth, input),
    upload_product_images: async (auth, input) =>
      meeshoFetch('POST', `/catalog/v1/products/${String(input.product_id ?? '')}/images`, auth, input),

    // ─── Inventory ────────────────────────────────────────────────
    get_inventory: async (auth, input) =>
      meeshoFetch('GET', `/inventory/v1/products/${String(input.product_id ?? '')}`, auth),
    update_inventory: async (auth, input) =>
      meeshoFetch('PUT', `/inventory/v1/products/${String(input.product_id ?? '')}`, auth, input),
    bulk_update_inventory: async (auth, input) =>
      meeshoFetch('POST', '/inventory/v1/bulk-update', auth, input),

    // ─── Pricing ─────────────────────────────────────────────────
    get_price: async (auth, input) =>
      meeshoFetch('GET', `/pricing/v1/products/${String(input.product_id ?? '')}`, auth),
    update_price: async (auth, input) =>
      meeshoFetch('PUT', `/pricing/v1/products/${String(input.product_id ?? '')}`, auth, input),
    bulk_update_price: async (auth, input) =>
      meeshoFetch('POST', '/pricing/v1/bulk-update', auth, input),

    // ─── Orders ──────────────────────────────────────────────────
    list_orders: async (auth, input) =>
      meeshoFetch('GET', '/orders/v1/orders', auth, undefined, input as Record<string, string>),
    get_order: async (auth, input) =>
      meeshoFetch('GET', `/orders/v1/orders/${String(input.order_id ?? '')}`, auth),
    update_order_status: async (auth, input) =>
      meeshoFetch('PUT', `/orders/v1/orders/${String(input.order_id ?? '')}/status`, auth, {
        status: input.status,
      }),
    cancel_order: async (auth, input) =>
      meeshoFetch('POST', `/orders/v1/orders/${String(input.order_id ?? '')}/cancel`, auth, input),
    get_tracking: async (auth, input) =>
      meeshoFetch('GET', `/orders/v1/orders/${String(input.order_id ?? '')}/tracking`, auth),

    // ─── Shipments ───────────────────────────────────────────────
    list_shipments: async (auth, input) =>
      meeshoFetch('GET', '/shipments/v1/shipments', auth, undefined, input as Record<string, string>),
    get_shipment: async (auth, input) =>
      meeshoFetch('GET', `/shipments/v1/shipments/${String(input.shipment_id ?? '')}`, auth),
    generate_label: async (auth, input) =>
      meeshoFetch('POST', `/shipments/v1/shipments/${String(input.shipment_id ?? '')}/label`, auth),
    generate_manifest: async (auth, input) =>
      meeshoFetch('POST', '/shipments/v1/shipments/manifest', auth, input),

    // ─── Returns ─────────────────────────────────────────────────
    list_returns: async (auth, input) =>
      meeshoFetch('GET', '/returns/v1/returns', auth, undefined, input as Record<string, string>),
    get_return: async (auth, input) =>
      meeshoFetch('GET', `/returns/v1/returns/${String(input.return_id ?? '')}`, auth),
    update_return_status: async (auth, input) =>
      meeshoFetch('PUT', `/returns/v1/returns/${String(input.return_id ?? '')}/status`, auth, {
        status: input.status,
      }),

    // ─── Settlements ─────────────────────────────────────────────
    list_settlements: async (auth, input) =>
      meeshoFetch('GET', '/settlements/v1/settlements', auth, undefined, input as Record<string, string>),
    get_settlement: async (auth, input) =>
      meeshoFetch('GET', `/settlements/v1/settlements/${String(input.settlement_id ?? '')}`, auth),
  },
};

export default meesho;
