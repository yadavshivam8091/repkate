import { RepkateAuth } from '../auth.js';

/** GSTN public APIs — no authentication required. GSTIN verification and
 *  taxpayer search are open for anyone. */
export const gstnAuth = RepkateAuth.none();
