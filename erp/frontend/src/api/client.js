import axios from "axios";

const desktopApiBaseUrl = typeof window !== "undefined" ? window.adinathDesktop?.apiBaseUrl : "";
export const API_BASE_URL = (desktopApiBaseUrl || import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

const ACCESS_TOKEN_KEY = "adinath_erp_access_token";
const REFRESH_TOKEN_KEY = "adinath_erp_refresh_token";
export const AUTH_EXPIRED_EVENT = "adinath:auth-expired";

let inFlightRefreshPromise = null;
// Only opted-in concurrent GETs are shared; resolved responses are never cached.
const inFlightReadRequests = new Map();

export function getAccessToken() {
  return localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function setAuthTokens(accessToken, refreshToken) {
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
  if (refreshToken) {
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
  }
}

export function clearAuthTokens() {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

function extractErrorDetails(error) {
  const status = error?.response?.status ?? 0;
  const data = error?.response?.data ?? null;

  if (typeof data?.detail === "string") {
    return { message: data.detail, status, payload: data };
  }
  if (Array.isArray(data?.detail) && data.detail.length > 0) {
    const first = data.detail[0];
    const field = Array.isArray(first?.loc) ? first.loc[first.loc.length - 1] : "field";
    return {
      message: `${field}: ${first?.msg || "Invalid value"}`,
      status,
      payload: data,
    };
  }
  if (error?.message) {
    return {
      message: status ? `Request failed (${status})` : error.message,
      status,
      payload: data,
    };
  }
  return { message: "Unexpected network error.", status, payload: data };
}

function cleanParams(params) {
  if (!params) return undefined;
  const cleaned = {};
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      cleaned[key] = value;
    }
  });
  return Object.keys(cleaned).length > 0 ? cleaned : undefined;
}

function readRequestKey(path, params, auth, retryOn401) {
  const orderedParams = params
    ? Object.fromEntries(Object.entries(params).sort(([left], [right]) => left.localeCompare(right)))
    : null;
  return JSON.stringify([
    path,
    orderedParams,
    Boolean(auth),
    auth ? getAccessToken() : null,
    retryOn401,
  ]);
}

function cloneSharedResponse(data) {
  if (data === null || typeof data !== "object") return data;
  if (typeof structuredClone === "function") return structuredClone(data);
  return JSON.parse(JSON.stringify(data));
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL || undefined,
  headers: {
    Accept: "application/json",
  },
});

async function refreshSessionTokens() {
  if (inFlightRefreshPromise) {
    return inFlightRefreshPromise;
  }
  const refreshToken = getRefreshToken();
  if (!refreshToken) {
    return false;
  }

  inFlightRefreshPromise = (async () => {
    try {
      const response = await axios.post(
        `${API_BASE_URL}/api/auth/refresh`,
        { refresh_token: refreshToken },
        {
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
        }
      );
      setAuthTokens(response.data.access_token, response.data.refresh_token);
      return true;
    } catch {
      clearAuthTokens();
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
      return false;
    } finally {
      inFlightRefreshPromise = null;
    }
  })();

  return inFlightRefreshPromise;
}

apiClient.interceptors.request.use((config) => {
  const nextConfig = { ...config };
  delete nextConfig.auth;
  const method = String(nextConfig.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD" && typeof window !== "undefined") {
    window.dispatchEvent(new Event("adinath:local-business-mutation"));
  }
  if (!nextConfig.skipAuth) {
    const token = getAccessToken();
    if (token) {
      const value = `Bearer ${token}`;
      if (typeof nextConfig.headers?.set === "function") {
        nextConfig.headers.set("Authorization", value);
      } else {
        nextConfig.headers = { ...(nextConfig.headers || {}), Authorization: value };
      }
    }
  }
  return nextConfig;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error?.config;
    const status = error?.response?.status;

    if (
      status === 401 &&
      originalRequest &&
      !originalRequest.skipAuth &&
      originalRequest.retryOn401 !== false &&
      !originalRequest._retry &&
      getRefreshToken()
    ) {
      originalRequest._retry = true;
      const refreshed = await refreshSessionTokens();
      if (refreshed) {
        const value = `Bearer ${getAccessToken()}`;
        if (typeof originalRequest.headers?.set === "function") {
          originalRequest.headers.set("Authorization", value);
        } else {
          originalRequest.headers = {
            ...(originalRequest.headers || {}),
            Authorization: value,
          };
        }
        return apiClient(originalRequest);
      }
    }

    if (
      status === 401 &&
      originalRequest &&
      !originalRequest.skipAuth &&
      !getRefreshToken()
    ) {
      clearAuthTokens();
      window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    }

    const { message, status: errStatus, payload } = extractErrorDetails(error);
    return Promise.reject(new ApiError(message, errStatus, payload));
  }
);

export async function apiRequest(path, options = {}) {
  const {
    method = "GET",
    body,
    params,
    headers,
    auth = true,
    retryOn401 = true,
    dedupe = false,
  } = options;
  const cleanedParams = cleanParams(params);
  const requestConfig = {
    url: path,
    method,
    data: body,
    params: cleanedParams,
    headers,
    skipAuth: !auth,
    retryOn401,
  };

  if (!dedupe || String(method).toUpperCase() !== "GET" || headers) {
    const response = await apiClient.request(requestConfig);
    return response.status === 204 ? null : response.data;
  }

  const key = readRequestKey(path, cleanedParams, auth, retryOn401);
  const existingRequest = inFlightReadRequests.get(key);
  if (existingRequest) {
    return cloneSharedResponse(await existingRequest);
  }

  const request = apiClient.request(requestConfig).then((response) =>
    response.status === 204 ? null : response.data
  );
  inFlightReadRequests.set(key, request);
  try {
    return await request;
  } finally {
    if (inFlightReadRequests.get(key) === request) {
      inFlightReadRequests.delete(key);
    }
  }
}

export async function apiDownload(path, options = {}) {
  const { params, defaultFilename = "report" } = options;
  try {
    const response = await apiClient.request({
      url: path,
      method: "GET",
      params: cleanParams(params),
      responseType: "blob",
    });
    const disp = response.headers?.["content-disposition"] || "";
    const match = /filename="?([^";]+)"?/i.exec(disp);
    const filename = match?.[1] || defaultFilename;
    const blobUrl = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = blobUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(blobUrl);
    return filename;
  } catch (err) {
    if (err?.payload instanceof Blob) {
      try {
        const text = await err.payload.text();
        const parsed = JSON.parse(text);
        if (typeof parsed?.detail === "string") {
          throw new ApiError(parsed.detail, err.status, parsed);
        }
      } catch (inner) {
        if (inner instanceof ApiError) throw inner;
      }
    }
    throw err;
  }
}
