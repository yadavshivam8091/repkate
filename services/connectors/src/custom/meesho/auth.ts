import { RepkateAuth } from '../auth.js';

/** Meesho Supplier API — API key (app_id + app_secret) that the backend
 *  exchanges for a JWT bearer token. The connector receives the JWT as
 *  `api_key` and attaches it as an Authorization header. */
export const meeshoAuth = RepkateAuth.secretText({
  name: 'api_key',
  displayName: 'API Key',
  secret: true,
});
