const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export function createIdempotencyKey() {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * Perform an HTTP request against the FastAPI backend.
 * Zero DB credentials live in the browser; auth & business rules stay server-side.
 */
export async function apiRequest(path, options = {}) {
  const {
    headers = {},
    accessToken,
    idempotencyKey,
    autoIdempotency = false,
    body,
    ...rest
  } = options;

  const resolvedIdempotencyKey =
    idempotencyKey || (autoIdempotency ? createIdempotencyKey() : null);

  const requestHeaders = {
    Accept: "application/json",
    ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    ...(resolvedIdempotencyKey
      ? {
          "Idempotency-Key": resolvedIdempotencyKey,
          "X-Request-Timestamp": new Date().toISOString(),
        }
      : {}),
    ...headers,
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    credentials: "include",
    ...rest,
    ...(body !== undefined
      ? { body: typeof body === "string" ? body : JSON.stringify(body) }
      : {}),
    headers: requestHeaders,
  });

  if (response.status === 204) {
    return null;
  }

  const contentType = response.headers.get("content-type") || "";
  const parsed = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && parsed.detail
        ? typeof parsed.detail === "string"
          ? parsed.detail
          : JSON.stringify(parsed.detail)
        : `HTTP ${response.status}`;
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }

  return parsed;
}
