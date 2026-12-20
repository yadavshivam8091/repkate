/**
 * Real, dynamically-importable modules shaped like AP pieces that carry
 * PIECE-LEVEL auth — the shape ConnectionTester reads. Mirrors what the real
 * packages publish (verified against piece-stripe, piece-shopify, piece-slack):
 * a validate() that performs a provider call, and OAuth2 options that have none.
 */

export const secretTextPiece = {
  displayName: 'SecretProvider',
  auth: {
    type: 'SECRET_TEXT',
    validate: async ({ auth }: { auth: unknown }) =>
      auth === 'good-key'
        ? { valid: true }
        : { valid: false, error: 'Invalid API Key.' },
  },
  actions: () => ({}),
};

export const customAuthPiece = {
  displayName: 'CustomProvider',
  auth: {
    type: 'CUSTOM_AUTH',
    props: { shopName: { required: true }, adminToken: { required: true } },
    validate: async ({ auth }: { auth: unknown }) => {
      const value = auth as Record<string, unknown>;
      return value.adminToken === 'good-token'
        ? { valid: true }
        : { valid: false, error: 'Invalid Shop Name or Admin Token' };
    },
  },
  actions: () => ({}),
};

/** Slack/Gmail shape: OAuth2 (no validate) OR a testable token option. */
export const dualAuthPiece = {
  displayName: 'DualProvider',
  auth: [
    { type: 'OAUTH2', authUrl: 'https://example.com/auth', tokenUrl: 'https://example.com/token' },
    {
      type: 'CUSTOM_AUTH',
      props: { botToken: { required: true }, userToken: { required: false } },
      validate: async ({ auth }: { auth: unknown }) => {
        const value = auth as Record<string, unknown>;
        return value.botToken === 'xoxb-good'
          ? { valid: true }
          : { valid: false, error: 'invalid_auth' };
      },
    },
  ],
  actions: () => ({}),
};

/** OAuth2 only — no validate anywhere, so nothing can be tested. */
export const oauthOnlyPiece = {
  displayName: 'OauthProvider',
  auth: {
    type: 'OAUTH2',
    authUrl: 'https://example.com/auth',
    tokenUrl: 'https://example.com/token',
  },
  actions: () => ({}),
};

/** A validate() that throws instead of returning — a real provider SDK can do
 *  this on a network error, and it must read as a failed test, not a crash. */
export const throwingPiece = {
  displayName: 'ThrowingProvider',
  auth: {
    type: 'SECRET_TEXT',
    validate: async () => {
      throw new Error('connect ECONNREFUSED');
    },
  },
  actions: () => ({}),
};

/** Trello/ClickSend shape: BASIC_AUTH carries a validate() but NO `props`, so a
 *  CUSTOM_AUTH shape check can never match it. */
export const basicAuthPiece = {
  displayName: 'BasicProvider',
  auth: {
    type: 'BASIC_AUTH',
    validate: async ({ auth }: { auth: unknown }) => {
      const value = auth as Record<string, unknown>;
      return value?.username === 'u' && value?.password === 'p'
        ? { valid: true }
        : { valid: false, error: 'bad credentials' };
    },
  },
  actions: () => ({}),
};
