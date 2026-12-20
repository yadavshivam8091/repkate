import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const DEFAULT_PORT = '9000';
const DEFAULT_HOST = 'localhost';
const FETCH_TIMEOUT_MS = 30_000;

/** Allow-listed Tally report names — prevents XML injection via free text. */
const ALLOWED_REPORTS = new Set([
  'List of Companies', 'List of Ledgers', 'List of Groups',
  'List of Stock Items', 'List of Cost Centres', 'List of Voucher Types',
  'Ledger', 'Ledger Monthly Summary',
  'Group Summary', 'Group Monthly Summary',
  'Balance Sheet', 'Profit & Loss A/c', 'Trial Balance',
  'Day Book', 'Cash/Bank Book', 'Bank Book',
  'GST Summary', 'TDS Summary',
  'Receivables', 'Payables',
  'Stock Summary', 'Stock Item Monthly Summary',
]);

/** Escape XML special characters. */
function escapeXml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

/** Builds a Tally XML request envelope and sends it to the Tally server. */
export async function tallyFetch(
  auth: AuthContext,
  reportName: string,
  fromDate?: string,
  toDate?: string,
  company?: string,
): Promise<string> {
  if (!ALLOWED_REPORTS.has(reportName)) {
    throw new ConnectorError('permanent', `Tally: unknown report '${reportName}'`);
  }

  const host = (auth.credentials.host as string) || DEFAULT_HOST;
  const port = (auth.credentials.port as string) || DEFAULT_PORT;
  const xmlRequest = buildXmlRequest(reportName, fromDate, toDate, company);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const response = await fetch(`http://${host}:${port}`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/xml; charset=utf-8' },
      body: xmlRequest,
      signal: controller.signal,
    });

    const text = await response.text();
    if (!response.ok) {
      throw new ConnectorError(
        response.status >= 400 && response.status < 500 ? 'permanent' : 'transient',
        `Tally API ${response.status}: ${text.substring(0, 200)}`,
      );
    }

    // Check for Tally XML-level errors
    const errMatch = text.match(/<LINEERROR>([\s\S]*?)<\/LINEERROR>/)
      || text.match(/<DSPERRMESSAGE>([\s\S]*?)<\/DSPERRMESSAGE>/);
    if (errMatch) {
      throw new ConnectorError('permanent', `Tally error: ${errMatch[1].trim()}`);
    }

    return text;
  } catch (error) {
    if (error instanceof ConnectorError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ConnectorError('transient', `Tally: request timed out after ${FETCH_TIMEOUT_MS / 1000}s`);
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

/** Build a standard Tally XML request. */
function buildXmlRequest(
  reportName: string,
  fromDate?: string,
  toDate?: string,
  company?: string,
): string {
  const staticVars = ['<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>'];
  if (company) staticVars.push(`<SVCURRENTCOMPANY>${escapeXml(company)}</SVCURRENTCOMPANY>`);
  if (fromDate) staticVars.push(`<SVFROMDATE TYPE="Date">${fromDate}</SVFROMDATE>`);
  if (toDate) staticVars.push(`<SVTODATE TYPE="Date">${toDate}</SVTODATE>`);

  return `<?xml version="1.0" encoding="UTF-8"?>
<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Export Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <EXPORTDATA>
      <REQUESTDESC>
        <REPORTNAME>${reportName}</REPORTNAME>
        <STATICVARIABLES>
          ${staticVars.join('\n          ')}
        </STATICVARIABLES>
      </REQUESTDESC>
    </EXPORTDATA>
  </BODY>
</ENVELOPE>`;
}

/** Fetch list of companies from Tally. Also used as the validate probe. */
export async function listCompanies(auth: AuthContext): Promise<string[]> {
  const host = (auth.credentials.host as string) || DEFAULT_HOST;
  const port = (auth.credentials.port as string) || DEFAULT_PORT;
  const xml = buildXmlRequest('List of Companies');

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

  try {
    const response = await fetch(`http://${host}:${port}`, {
      method: 'POST',
      headers: { 'Content-Type': 'text/xml; charset=utf-8' },
      body: xml,
      signal: controller.signal,
    });

    const text = await response.text();
    if (!response.ok) {
      throw new ConnectorError(
        response.status >= 400 && response.status < 500 ? 'permanent' : 'transient',
        `Tally: unable to list companies (HTTP ${response.status})`,
      );
    }

    const companies: string[] = [];
    const regex = /<NAME>([^<]+)<\/NAME>/gi;
    let match;
    while ((match = regex.exec(text)) !== null) {
      companies.push(match[1].trim());
    }
    return companies;
  } catch (error) {
    if (error instanceof ConnectorError) throw error;
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ConnectorError('transient', `Tally: request timed out after ${FETCH_TIMEOUT_MS / 1000}s`);
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
