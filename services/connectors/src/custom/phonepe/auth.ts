import { RepkateAuth } from '../auth.js';

export const phonepeAuth = RepkateAuth.secretText({ name: 'api_key', displayName: 'API Key', secret: true });
