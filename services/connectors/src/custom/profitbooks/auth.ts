import { RepkateAuth } from '../auth.js';

/** ProfitBooks API — API key authentication. Uses email + API token for auth.
 *  The API key is obtained from ProfitBooks Settings → API Access. */
export const profitbooksAuth = RepkateAuth.secretText({
  name: 'api_key',
  displayName: 'API Key',
  secret: true,
});
