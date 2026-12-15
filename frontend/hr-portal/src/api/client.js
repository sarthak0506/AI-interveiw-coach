export const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8001";

export const SESSION_EXPIRED_MESSAGE = "Your sign-in has expired. Please sign in again.";

let accessToken = null;
let unauthorizedHandler = null;

export function setApiToken(token) {
  accessToken = token;
}

// Called when the server rejects the saved sign-in token (expired, or signed with an
// old secret), so the app can sign out instead of failing every request.
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function reportUnauthorized() {
  unauthorizedHandler?.();
}

function rejectedSavedToken(response, sentToken) {
  if (response.status !== 401 || !sentToken) return false;
  reportUnauthorized();
  return true;
}

export function getApiToken() {
  return accessToken;
}

export async function fetchJson(path, options = {}) {
  const { headers: customHeaders, body, ...fetchOptions } = options;
  const headers = new Headers(customHeaders);
  const sentToken = Boolean(accessToken);

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  if (body && !(body instanceof FormData) && !(body instanceof URLSearchParams)) {
    headers.set("Content-Type", "application/json");
  }

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...fetchOptions,
      headers,
      body,
    });
  } catch {
    throw new Error("Unable to reach the server. Check that the backend is running.");
  }

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (rejectedSavedToken(response, sentToken)) throw new Error(SESSION_EXPIRED_MESSAGE);

  if (!response.ok) {
    const detail =
      typeof data === "object" && data?.detail
        ? data.detail
        : typeof data === "string" && data
          ? data
          : `Request failed with status ${response.status}`;
    throw new Error(detail);
  }

  return data;
}

export async function fetchBlob(path, options = {}) {
  const { headers: customHeaders, ...fetchOptions } = options;
  const headers = new Headers(customHeaders);
  const sentToken = Boolean(accessToken);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...fetchOptions, headers });
  } catch {
    throw new Error("Unable to reach the server. Check that the backend is running.");
  }

  if (rejectedSavedToken(response, sentToken)) throw new Error(SESSION_EXPIRED_MESSAGE);

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail || `Request failed with status ${response.status}`);
  }

  return response.blob();
}
