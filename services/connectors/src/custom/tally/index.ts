import type { RepkateConnector } from '../types.js';
import { tallyAuth } from './auth.js';
import { tallyFetch, listCompanies } from './client.js';

/** Tally Prime / Tally ERP 9 XML interface. Tally exposes an HTTP-XML
 *  endpoint on port 9000 on the local machine. This connector reads ledgers,
 *  groups, vouchers, balance sheet, P&L, and GST/TDS summaries. */
export const tally: RepkateConnector = {
  provider: 'tally',
  auth: tallyAuth,
  validate: async ({ auth }) => {
    await listCompanies(auth);
    return { valid: true };
  },
  actions: {
    // ─── Discovery ────────────────────────────────────────────────
    list_companies: async (auth, _input) => listCompanies(auth),

    // ─── Masters ──────────────────────────────────────────────────
    list_ledgers: async (auth, input) =>
      tallyFetch(auth, 'List of Ledgers', input.from_date as string, input.to_date as string, input.company as string),
    list_groups: async (auth, input) =>
      tallyFetch(auth, 'List of Groups', input.from_date as string, input.to_date as string, input.company as string),
    list_stock_items: async (auth, input) =>
      tallyFetch(auth, 'List of Stock Items', input.from_date as string, input.to_date as string, input.company as string),
    list_cost_centres: async (auth, input) =>
      tallyFetch(auth, 'List of Cost Centres', undefined, undefined, input.company as string),
    list_voucher_types: async (auth, input) =>
      tallyFetch(auth, 'List of Voucher Types', undefined, undefined, input.company as string),

    // ─── Ledger Detail ─────────────────────────────────────────────
    ledger_statement: async (auth, input) =>
      tallyFetch(auth, 'Ledger', input.from_date as string, input.to_date as string, input.company as string),
    ledger_monthly_summary: async (auth, input) =>
      tallyFetch(auth, 'Ledger Monthly Summary', input.from_date as string, input.to_date as string, input.company as string),

    // ─── Group / Category ──────────────────────────────────────────
    group_summary: async (auth, input) =>
      tallyFetch(auth, 'Group Summary', input.from_date as string, input.to_date as string, input.company as string),
    group_monthly_summary: async (auth, input) =>
      tallyFetch(auth, 'Group Monthly Summary', input.from_date as string, input.to_date as string, input.company as string),

    // ─── Financial Reports ─────────────────────────────────────────
    balance_sheet: async (auth, input) =>
      tallyFetch(auth, 'Balance Sheet', input.from_date as string, input.to_date as string, input.company as string),
    profit_and_loss: async (auth, input) =>
      tallyFetch(auth, 'Profit & Loss A/c', input.from_date as string, input.to_date as string, input.company as string),
    trial_balance: async (auth, input) =>
      tallyFetch(auth, 'Trial Balance', input.from_date as string, input.to_date as string, input.company as string),
    day_book: async (auth, input) =>
      tallyFetch(auth, 'Day Book', input.from_date as string, input.to_date as string, input.company as string),
    cash_bank_book: async (auth, input) =>
      tallyFetch(auth, 'Cash/Bank Book', input.from_date as string, input.to_date as string, input.company as string),

    // ─── Taxation ──────────────────────────────────────────────────
    gst_summary: async (auth, input) =>
      tallyFetch(auth, 'GST Summary', input.from_date as string, input.to_date as string, input.company as string),
    tds_summary: async (auth, input) =>
      tallyFetch(auth, 'TDS Summary', input.from_date as string, input.to_date as string, input.company as string),

    // ─── Outstanding ──────────────────────────────────────────────
    receivables: async (auth, input) =>
      tallyFetch(auth, 'Receivables', input.from_date as string, input.to_date as string, input.company as string),
    payables: async (auth, input) =>
      tallyFetch(auth, 'Payables', input.from_date as string, input.to_date as string, input.company as string),

    // ─── Stock ────────────────────────────────────────────────────
    stock_summary: async (auth, input) =>
      tallyFetch(auth, 'Stock Summary', input.from_date as string, input.to_date as string, input.company as string),
    stock_item_monthly_summary: async (auth, input) =>
      tallyFetch(auth, 'Stock Item Monthly Summary', input.from_date as string, input.to_date as string, input.company as string),
  },
};

export default tally;
