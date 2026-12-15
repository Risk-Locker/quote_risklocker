"use client";

export const API_BASE = "/api";

export const CLIENT_TAB_ID: string =
  typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `tab-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

function cookieValue(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  const encodedName = encodeURIComponent(name);
  const parts = document.cookie.split(";");
  for (const rawPart of parts) {
    const part = rawPart.trim();
    if (!part) continue;
    const eqIdx = part.indexOf("=");
    if (eqIdx <= 0) continue;
    const key = part.slice(0, eqIdx).trim();
    if (key !== name && key !== encodedName) continue;
    const rawVal = part.slice(eqIdx + 1);
    try {
      return decodeURIComponent(rawVal);
    } catch {
      return rawVal;
    }
  }
  return undefined;
}

export function getCsrfToken(): string | undefined {
  return cookieValue("risklocker_csrf");
}

function requestHeaders(path: string, options: RequestInit): Headers {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData) && options.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (options.method || "GET").toUpperCase();
  if (!SAFE_METHODS.has(method)) {
    if (!headers.has("X-CSRF-Token")) {
      const csrf = path.startsWith("/auth/otp/verify")
        ? cookieValue("rl_otp_csrf")
        : cookieValue("risklocker_csrf");
      if (csrf) headers.set("X-CSRF-Token", csrf);
    }
    if (!headers.has("X-Client-Tab-Id")) {
      headers.set("X-Client-Tab-Id", CLIENT_TAB_ID);
    }
  }
  return headers;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = requestHeaders(path, options);
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch (err: any) {
    if (err?.name === "AbortError") {
      throw err;
    }
    if (process.env.NODE_ENV !== "production") {
      console.error(`[api] network error: ${path}`, err);
    }
    throw new Error("Network error. Check if the backend is running.");
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const errorCode =
      typeof payload === "object" && payload !== null ? String(payload?.error?.code || "") : "";
    if ((response.status === 401 || errorCode === "access_banned") && typeof window !== "undefined") {
      try {
        const bc = new BroadcastChannel("risklocker_auth");
        bc.postMessage({ type: "logout", reason: errorCode || "session_revoked" });
        bc.close();
      } catch {
        // BroadcastChannel optional
      }
      window.dispatchEvent(new Event("rl_auth_expired"));
      if (!path.startsWith("/auth/")) {
        const currentPath = window.location.pathname;
        if (!currentPath.startsWith("/login")) {
          const target =
            errorCode === "access_banned"
              ? "/login?error=banned"
              : `/login?redirect=${encodeURIComponent(currentPath + window.location.search)}`;
          window.location.href = target;
        }
      }
    }
    const rawText = typeof payload === "string" ? payload.trim() : "";
    const isHtmlError =
      typeof payload === "string" &&
      (contentType.toLowerCase().includes("text/html") || /<!doctype|<html\b/i.test(rawText));
    const message =
      typeof payload === "object"
        ? payload?.error?.message || (typeof payload?.detail === "string" ? payload.detail : null) || "Something went wrong."
        : isHtmlError
          ? `Server temporarily unavailable (HTTP ${response.status}). Please retry in a moment.`
          : String(payload);
    if (process.env.NODE_ENV !== "production") {
      console.error(`[api] ${response.status} ${path}: ${message}`);
    }
    const err = new Error(message) as Error & { status?: number };
    err.status = response.status;
    throw err;
  }
  if (
    typeof window !== "undefined" &&
    payload &&
    typeof payload === "object" &&
    "verification" in (payload as Record<string, unknown>)
  ) {
    window.dispatchEvent(new CustomEvent("rl:verification-updated", { detail: { path } }));
  }
  return payload as T;
}

export async function apiRaw(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = requestHeaders(path, options);
  return fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
    cache: "no-store",
  });
}

export function fileUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://") || path.startsWith("/api/") || path.startsWith("/assets/")) {
    return path;
  }
  return `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;
}
