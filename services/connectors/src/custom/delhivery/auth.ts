import { RepkateAuth } from '../auth.js';

/** Delhivery API — uses API key passed as Authorization: Token <key> header. */
export const delhiveryAuth = RepkateAuth.secretText({
  name: 'api_key',
  displayName: 'API Key',
  secret: true,
});
