const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);

export function validateApiBaseUrl(value, { allowLoopbackHttp = false } = {}) {
  const raw = String(value ?? "").trim();
  if (!raw) {
    throw new Error("Set ADINATH_API_BASE_URL to the central HTTPS API origin before building the Windows client.");
  }

  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error("ADINATH_API_BASE_URL must be a valid absolute URL.");
  }

  if (parsed.username || parsed.password || parsed.search || parsed.hash || !["", "/"].includes(parsed.pathname)) {
    throw new Error("ADINATH_API_BASE_URL must be an origin only, without credentials, path, query, or fragment.");
  }

  const isLoopback = LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase());
  if (parsed.protocol === "http:" && allowLoopbackHttp && isLoopback) {
    return parsed.origin;
  }

  if (parsed.protocol !== "https:") {
    throw new Error("The production desktop client requires an HTTPS API origin.");
  }

  const hostname = parsed.hostname.toLowerCase();
  const reservedLabels = new Set(["localhost", "example", "test", "invalid"]);
  const reservedHost = isLoopback || hostname.split(".").some((label) => reservedLabels.has(label));
  if (reservedHost) {
    throw new Error("The production API URL must use the real central server host, not localhost or a documentation placeholder.");
  }

  return parsed.origin;
}
