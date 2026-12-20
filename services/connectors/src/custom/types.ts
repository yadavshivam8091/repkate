import type { AuthDeclaration, AuthContext } from './auth.js';

/**
 * What a custom (non-Activepieces) connector looks like.
 *
 * Activepieces covers ~750 providers we do not maintain. This is the escape
 * hatch for the ones it has no piece for — Indian marketplaces, GST portals.
 * A capability routes here purely by declaring `executor.runner:
 * "RepkateRunner"` in the catalog; nothing else in the service changes.
 */

/** A file an action produced. Uploading it is the engine's job, not ours. */
export interface ConnectorAttachment {
  fileName: string;
  data: Buffer;
}

export interface ConnectorResult {
  output: Record<string, unknown>;
  attachments: ConnectorAttachment[];
}

/** One action. Input arrives already mapped through `executor.input_map`, and
 *  the return value is mapped out through `executor.output_map`. */
export type ConnectorAction = (
  auth: AuthContext,
  input: Record<string, unknown>,
) => Promise<unknown>;

/** Proves a stored credential actually works — mirrors an Activepieces piece's
 *  `validate()`. Make it the cheapest authenticated call the provider offers.
 *  Returning `{ valid: false }` or throwing both mean "the provider said no". */
export type ConnectorValidate = (context: {
  auth: AuthContext;
}) => Promise<{ valid: boolean; error?: string }>;

export interface RepkateConnector {
  /** Must equal `executor.provider` in the catalog — that is how it is found. */
  provider: string;
  /** How this connector authenticates. Drives header building and refresh. */
  auth: AuthDeclaration;
  /** Omit when the provider has no cheap probe: the credential is then reported
   *  as stored-but-unverified rather than guessed to be good. */
  validate?: ConnectorValidate;
  actions: Record<string, ConnectorAction>;
}

export type { AuthDeclaration, AuthField, AuthContext } from './auth.js';
