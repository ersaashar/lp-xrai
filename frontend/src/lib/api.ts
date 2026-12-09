const BACKEND_HOST = "127.0.0.1";
const BACKEND_PORT = 18000;

export const BACKEND_BASE_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
export const BACKEND_WS_BASE_URL = `ws://${BACKEND_HOST}:${BACKEND_PORT}`;

export function buildApiUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${BACKEND_BASE_URL}${normalized}`;
}

export function buildWsUrl(path: string, token?: string | null): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  const query = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${BACKEND_WS_BASE_URL}${normalized}${query}`;
}

/** Per-launch token handed to the renderer by the Electron preload. */
export async function getLocalToken(): Promise<string | null> {
  if (typeof window === "undefined" || !window.electron?.getLocalToken) {
    return null;
  }
  try {
    return await window.electron.getLocalToken();
  } catch {
    return null;
  }
}

export async function apiFetchJson<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 5000,
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(buildApiUrl(path), { ...init, signal: controller.signal });
    if (!res.ok) {
      throw new Error(`Request failed: ${res.status}`);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(timeout);
  }
}
