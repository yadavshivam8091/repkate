import type { RepkateConnector } from '../types.js';
import { profitbooksAuth } from './auth.js';
import { profitbooksFetch } from './client.js';

/** ProfitBooks — cloud accounting for Indian SMBs. Invoicing, bank reconciliation,
 *  45+ reports, inventory, tax filing. Browser-based, REST API available. */
export const profitbooks: RepkateConnector = {
  provider: 'profitbooks',
  auth: profitbooksAuth,
  validate: async ({ auth }) => {
    await profitbooksFetch('GET', '/api/v1/users/me', auth);
    return { valid: true };
  },
  actions: {
    // ─── Invoicing ──────────────────────────────────────────────
    create_invoice: async (auth, input) =>
      profitbooksFetch('POST', '/api/v1/invoices', auth, input),
    list_invoices: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/invoices', auth, undefined),
    get_invoice: async (auth, input) =>
      profitbooksFetch('GET', `/api/v1/invoices/${String(input.invoice_id ?? '')}`, auth),
    send_invoice: async (auth, input) =>
      profitbooksFetch('POST', `/api/v1/invoices/${String(input.invoice_id ?? '')}/send`, auth, input),

    // ─── Customers ─────────────────────────────────────────────
    create_customer: async (auth, input) =>
      profitbooksFetch('POST', '/api/v1/contacts', auth, input),
    list_customers: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/contacts', auth, undefined),
    get_customer: async (auth, input) =>
      profitbooksFetch('GET', `/api/v1/contacts/${String(input.contact_id ?? '')}`, auth),

    // ─── Expenses ──────────────────────────────────────────────
    record_expense: async (auth, input) =>
      profitbooksFetch('POST', '/api/v1/expenses', auth, input),
    list_expenses: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/expenses', auth, undefined),

    // ─── Reports ───────────────────────────────────────────────
    get_profit_and_loss: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/reports/profit_and_loss', auth, undefined),
    get_balance_sheet: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/reports/balance_sheet', auth, undefined),
    get_trial_balance: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/reports/trial_balance', auth, undefined),

    // ─── Payments ──────────────────────────────────────────────
    record_payment: async (auth, input) =>
      profitbooksFetch('POST', '/api/v1/payments', auth, input),
    list_payments: async (auth, input) =>
      profitbooksFetch('GET', '/api/v1/payments', auth, undefined),

    // ─── Account ───────────────────────────────────────────────
    get_account_summary: async (auth, _input) =>
      profitbooksFetch('GET', '/api/v1/account/summary', auth),
  },
};

export default profitbooks;
