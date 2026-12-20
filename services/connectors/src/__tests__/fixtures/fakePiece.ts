/**
 * A real, dynamically-importable module shaped like an AP piece — used to test
 * PieceRunner's own logic (input/output mapping, error propagation, attachment
 * collection, unsupported-hook enforcement) without touching a real provider.
 *
 * Deliberately NOT a mock of the Action interface — it's a genuine module on
 * disk that `import()` resolves for real, so these tests exercise the actual
 * dynamic-loading path, same as production.
 */
export const fakePiece = {
  actions: () => ({
    echo: {
      run: async (ctx: { propsValue: Record<string, unknown> }) => ({
        echoed: ctx.propsValue.msg,
        authSeen: (ctx as { auth?: unknown }).auth,
      }),
    },
    customAuth: {
      auth: [{
        type: 'CUSTOM_AUTH',
        props: { botToken: { required: true }, userToken: { required: false } },
      }],
      run: async (ctx: { auth?: unknown }) => ({ authSeen: ctx.auth }),
    },
    secretAuth: {
      auth: { type: 'SECRET_TEXT' },
      run: async (ctx: { auth?: unknown }) => ({ authSeen: ctx.auth }),
    },
    oauthAuth: {
      auth: { type: 'OAUTH2' },
      run: async (ctx: { auth?: unknown }) => ({ authSeen: ctx.auth }),
    },
    boom: {
      run: async () => {
        const error: Error & { status?: number } = new Error('provider rejected it');
        error.status = 403;
        throw error;
      },
    },
    tooFast: {
      run: async () => {
        const error: Error & { response?: { status: number; headers: Record<string, string> } } =
          new Error('rate limited');
        error.response = { status: 429, headers: { 'retry-after': '12' } };
        throw error;
      },
    },
    writesAFile: {
      run: async (ctx: { files: { write: (p: { fileName: string; data: Buffer }) => Promise<string> } }) => {
        const ref = await ctx.files.write({ fileName: 'report.pdf', data: Buffer.from('pdf-bytes') });
        return { fileRef: ref };
      },
    },
    triesToPause: {
      run: async (ctx: { run: { createWaitpoint: (params: unknown) => unknown } }) => {
        ctx.run.createWaitpoint({});
        return {};
      },
    },
  }),
};
