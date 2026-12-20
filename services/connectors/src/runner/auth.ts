/** Adapts canonical backend credentials to the shape one Activepieces auth expects.
 *
 * Shared by execution and connection testing so a credential is reshaped exactly
 * once, the same way, on both paths.
 */
export function activepiecesAuth(declaration: unknown, auth: unknown): unknown {
  if (!isRecord(auth) || declaration === undefined) {
    return auth;
  }

  const options = Array.isArray(declaration) ? declaration : [declaration];
  if ('access_token' in auth && options.some((option) => authType(option) === 'OAUTH2')) {
    return auth;
  }

  const withAliases = camelAliased(auth);
  if (options.some((option) => satisfiesCustomAuth(option, withAliases))) {
    return withAliases;
  }

  if (options.some((option) => authType(option) === 'SECRET_TEXT')) {
    const values = Object.values(auth);
    return values.length === 1 ? values[0] : auth;
  }
  return auth;
}

/** Backend credentials are snake_case; Activepieces props are camelCase. */
export function camelAliased(auth: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(auth).flatMap(([key, value]) => (
      key.includes('_') ? [[key, value], [toCamelCase(key), value]] : [[key, value]]
    )),
  );
}

/** Whether a CUSTOM_AUTH option's required props are all present in the credentials. */
export function satisfiesCustomAuth(option: unknown, credentials: Record<string, unknown>): boolean {
  return (
    authType(option) === 'CUSTOM_AUTH'
    && isRecord(option)
    && isRecord(option.props)
    && Object.entries(option.props).every(([key, prop]) => (
      !isRecord(prop) || prop.required !== true || key in credentials
    ))
  );
}

export function authType(value: unknown): unknown {
  return isRecord(value) ? value.type : undefined;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function toCamelCase(value: string): string {
  return value.replace(/_([a-z0-9])/g, (_, letter: string) => letter.toUpperCase());
}
