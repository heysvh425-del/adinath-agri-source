const apiBase = process.env.VITE_API_BASE_URL?.trim();

if (!apiBase) {
  console.error("Set VITE_API_BASE_URL to the deployed HTTPS API before building the native app.");
  process.exit(1);
}

let parsed;
try {
  parsed = new URL(apiBase);
} catch {
  console.error("VITE_API_BASE_URL must be an absolute HTTP(S) URL.");
  process.exit(1);
}

const localHosts = new Set(["localhost", "127.0.0.1", "10.0.2.2", "host.docker.internal"]);
const isLocalDevelopment = localHosts.has(parsed.hostname) && process.env.MOBILE_BUILD_MODE === "development";

if (parsed.protocol !== "https:" && !isLocalDevelopment) {
  console.error("Native production builds require an HTTPS API URL. HTTP is allowed only for an explicit local development build.");
  process.exit(1);
}

console.log(`Native API endpoint configured: ${parsed.origin}`);
