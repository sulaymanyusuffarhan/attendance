/**
 * Preview-safe relative API client.
 * Always calls relative `/api/...` paths (never hardcoded localhost) so Next.js rewrites
 * and Nginx reverse-proxy route seamlessly across Windows Docker Desktop and browser previews.
 */

const ACCESS_KEY = "tbc_aihrms_access";
const REFRESH_KEY = "tbc_aihrms_refresh";

export function getStoredTokens() {
  if (typeof window === "undefined") return { access: null, refresh: null };
  return {
    access: window.localStorage.getItem(ACCESS_KEY),
    refresh: window.localStorage.getItem(REFRESH_KEY),
  };
}

export function storeTokens(access: string, refresh?: string) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(ACCESS_KEY, access);
  if (refresh) window.localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(ACCESS_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
}

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(message: string, status: number, data?: any) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

let refreshInFlight: Promise<string | null> | null = null;

async function trySilentTokenRefresh(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  const { refresh } = getStoredTokens();
  if (!refresh) return null;
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    try {
      const res = await fetch("/api/auth/refresh/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok) {
        clearTokens();
        return null;
      }
      const data = await res.json();
      if (data?.access) {
        storeTokens(data.access, data.refresh || refresh);
        return data.access as string;
      }
      return null;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const { access } = getStoredTokens();
  const headers = new Headers(options.headers || {});
  if (access) {
    headers.set("Authorization", `Bearer ${access}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  let res = await fetch(normalizedPath, {
    ...options,
    headers,
  });

  if (res.status === 401 && !normalizedPath.startsWith("/api/auth/login") && !normalizedPath.startsWith("/api/auth/refresh")) {
    const newAccess = await trySilentTokenRefresh();
    if (newAccess) {
      headers.set("Authorization", `Bearer ${newAccess}`);
      res = await fetch(normalizedPath, {
        ...options,
        headers,
      });
    }
  }

  if (!res.ok) {
    let payload: any = null;
    try {
      payload = await res.json();
    } catch {
      payload = { detail: res.statusText };
    }
    const msg =
      payload?.detail ||
      (typeof payload === "object" ? JSON.stringify(payload) : "Request failed");
    throw new ApiError(msg, res.status, payload);
  }

  if (res.status === 204) return null as T;
  return (await res.json()) as T;
}

export async function apiDownloadFile(path: string, fallbackFilename: string) {
  const { access } = getStoredTokens();
  const headers = new Headers();
  if (access) headers.set("Authorization", `Bearer ${access}`);
  const res = await fetch(path, { headers });
  if (!res.ok) {
    throw new Error(`Export failed with HTTP ${res.status}`);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const filename = match ? match[1] : fallbackFilename;

  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export function unwrapList<T = any>(data: any): T[] {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.results)) return data.results;
  return [];
}

export function statusChipClass(status?: string): string {
  const s = (status || "").toUpperCase();
  if (
    ["ON_TIME", "PRESENT", "COMPLETE", "OVERNIGHT_PAIRED", "APPROVED", "PROCESSED", "APPROVED_FOR_HR", "PUBLISHED", "RESOLVED", "VERIFIED_RESOLVED", "CONFIRMED", "ACTIVE"].includes(
      s
    )
  ) {
    return "chip chip-success";
  }
  if (
    ["OFFICIAL_DUTY", "APPROVED_LEAVE", "APPROVED_PERMISSION", "REST_DAY", "PUBLIC_HOLIDAY", "REVISED"].includes(
      s
    )
  ) {
    return "chip chip-info";
  }
  if (
    ["LATE", "EARLY_DEPARTURE", "IDENTICAL_TIMESTAMPS", "REQUIRES_VERIFICATION", "PENDING_HR_VERIFICATION", "EXPLANATION_SUBMITTED", "SUBMITTED", "PENDING_REVIEW", "PROPOSED", "DRAFT", "MEDIUM"].includes(
      s
    )
  ) {
    return "chip chip-warning";
  }
  if (
    ["FAILED", "REJECTED", "CANCELLED", "NO_BIOMETRIC_RECORD", "MISSING_CHECK_IN", "MISSING_CHECK_OUT", "INCOMPLETE_RECORD", "UNMAPPED", "HIGH", "OPEN"].includes(
      s
    )
  ) {
    return "chip chip-danger";
  }
  return "chip chip-neutral";
}
