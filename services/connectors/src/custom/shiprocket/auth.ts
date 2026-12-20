import { RepkateAuth } from '../auth.js';

/** Shiprocket API — uses email + password to get a JWT bearer token.
 *  The backend exchanges credentials for the token; the connector receives
 *  the JWT as `api_key`. */
export const shiprocketAuth = RepkateAuth.secretText({
  name: 'api_key',
  displayName: 'API Key',
  secret: true,
});
