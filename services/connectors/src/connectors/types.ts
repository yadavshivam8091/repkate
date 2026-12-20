export interface OAuth2Spec {
  kind: "oauth2";
  oauth: {
    auth_url: string;
    token_url: string;
    scopes: string[];
    refresh: boolean;
  };
}

export interface ApiKeyField {
  name: string;
  label: string;
  secret: boolean;
  required: boolean;
}

export interface ApiKeySpec {
  kind: "api_key";
  fields: ApiKeyField[];
  /** How the connector service attaches this credential to an HTTP request.
   *  Used by ConnectionTester when the piece has no validate(). */
  authenticate?: {
    kind: "bearer";
    field: string;
  };
}

export interface BasicAuthSpec {
  kind: "basic";
  fields: [
    { name: "username"; label: "Username"; secret: false; required: true },
    { name: "password"; label: "Password"; secret: true; required: true },
  ];
  authenticate: {
    kind: "basic";
    username_field: "username";
    password_field: "password";
  };
}

export type ConnectionSpec = OAuth2Spec | ApiKeySpec | BasicAuthSpec;

export interface SafetyInfo {
  effect: "read" | "write";
  risk: "low";
  requires_approval: false;
  supports_idempotency: false;
}

export interface CapabilityExecutor {
  runner: string;
  provider: string;
  action: string;
  input_map: Record<string, string>;
  output_map: Record<string, string>;
  trigger_type?: string;
}

/**
 * What ``GET /api/internal/capabilities/{ref}`` returns — the EXECUTION subset,
 * and the only thing this service needs at runtime.
 *
 * Deliberately not the full catalog document: the backend serves exactly these
 * fields, so typing the runtime object with provider metadata it never receives
 * would be a type that lies. The catalog document is a build-time artifact —
 * see ``CapabilityDocument``.
 */
export interface CapabilityDefinition {
  capability_ref: string;
  version: string;
  provider: string;
  action: string;
  connection: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  executor: CapabilityExecutor;
  enabled: boolean;
}

/**
 * One generated ``catalog-json/*.json`` file — everything the backend importer
 * reads to populate capability_providers + capability_providers_action.
 *
 * Superset of the runtime definition. Used by the generator and importer
 * scripts; never by the request path.
 */
export interface CapabilityDocument extends CapabilityDefinition {
  /** provider-level — identical across every document for the same provider */
  display_name: string;
  provider_description: string;
  icon_url: string | null;
  connection_specs: ConnectionSpec[];
  show_on_ui: boolean;
  featured: string;
  display_category: string;
  long_description: string;
  /** action-level */
  type: "action" | "trigger";
  category: string;
  description: string;
  tags: string[];
  safety: SafetyInfo;
  is_default: boolean;
}
