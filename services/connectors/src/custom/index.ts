/** Custom connectors. The registry is GENERATED from the folders here — add
 *  `src/custom/<provider>/index.ts` with a default export and it appears on the
 *  next build or test run. There is no list to maintain. */
export { CONNECTORS } from './registry.generated.js';

export { RepkateAuth, buildAuthContext } from './auth.js';
export type {
  AuthContext,
  AuthDeclaration,
  AuthField,
  ConnectorAction,
  RepkateConnector,
} from './types.js';
