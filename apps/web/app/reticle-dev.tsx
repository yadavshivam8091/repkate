'use client';
import { useEffect } from 'react';


/** Dev-only: connect Reticle + install the React adapter, after hydration. */
export function ReticleDev() {
  useEffect(() => {
    if (process.env.NODE_ENV !== 'development') return;
    // The app surface is framed inside the builder. Two documents dialling the
    // daemon from one tab fight over a single session, and the frame — loading
    // last — wins, leaving the builder page itself undrivable. The top document
    // is the one being tested; a framed copy stays quiet.
    if (window.parent !== window) return;
    void import('@reticlehq/react').then(({ reticle, install, registerCapabilities }) => {
      install();
      // Both provided by withReticle() in next.config. The bridge rejects a connect with no token;
      // the root makes source paths repo-relative instead of absolute.
      const token = process.env.NEXT_PUBLIC_RETICLE_TOKEN;
      const root = process.env.NEXT_PUBLIC_RETICLE_ROOT;
      reticle.connect({ projectId: 'repkate-web-platform-4835bc2a', ...(token ? { token } : {}), ...(root ? { root } : {}) });

      // ── Start with ONE flow. ──────────────────────────────────────────────────────────────────
      // Registering a store is the highest-value line here: it lets the agent check what the app
      // BELIEVES, not just what it rendered. Pass the STORE, not `() => store.getState()` — the store
      // form wires `subscribe` too, so every mutation emits a diff; the getter form is read-only.
      // import your store, then: registerStore('queries', tanstackQueryStore(queryClient))
      registerCapabilities({
        testids: [], // none found; add data-testid to your key elements
        signals: [], // names you pass to reticle.signal()
        stores: [], // the keys you registered above
      });
    });
  }, []);
  return null;
}
