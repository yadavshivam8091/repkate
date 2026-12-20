import { RepkateAuth } from '../auth.js';

/** Flipkart Seller API — OAuth2 client-credentials with a refreshable token.
 *  Scopes and URLs must match the connection_spec the catalog publishes. */
export const flipkartAuth = RepkateAuth.oauth2({
  authUrl: 'https://api.flipkart.net/oauth-service/oauth/authorize',
  tokenUrl: 'https://api.flipkart.net/oauth-service/oauth/token',
  scopes: ['Seller_Api'],
  refresh: true,
});
