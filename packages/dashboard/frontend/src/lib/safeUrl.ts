/**
 * Link-target safety for values that come from upstream API metadata.
 * Shared by IdentifierLink and any page that renders an external `href`.
 */

/** True when the value parses as an `http:` or `https:` URL. */
export function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

/**
 * The value unchanged when it is a safe http(s) URL, else null. Render a
 * link only when this returns a value; anything else (javascript:, data:,
 * bare identifiers) must fall back to plain text.
 */
export function safeUrl(value: string): string | null {
  const trimmed = value.trim();
  return isHttpUrl(trimmed) ? trimmed : null;
}
