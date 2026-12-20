import { RepkateAuth } from '../auth.js';
export const paytmAuth = RepkateAuth.secretText({ name: 'api_key', displayName: 'API Key', secret: true });
