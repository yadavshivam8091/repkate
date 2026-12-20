import { RepkateAuth } from '../auth.js';

/** Tally Prime XML Interface — local machine access on port 9000.
 *  No authentication required (trusted network), just host + port.
 *  The connector service must be able to reach the Tally machine. */
export const tallyAuth = RepkateAuth.customAuth([
  { name: 'host', displayName: 'Tally Host', secret: false },
  { name: 'port', displayName: 'Tally Port', secret: false },
]);
