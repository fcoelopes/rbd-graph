import axios from "axios";
import { useAuthStore } from "../store/auth";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "",
  withCredentials: true,
});

const refreshClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "",
  withCredentials: true,
});

let refreshPromise: Promise<string> | null = null;

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().token;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  if (["post", "put", "patch", "delete"].includes((config.method || "").toLowerCase()) &&
      (config.url === "/systems" || config.url?.startsWith("/systems/")) &&
      !config.headers.has("Idempotency-Key")) {
    config.headers.set("Idempotency-Key", crypto.randomUUID());
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config as (typeof error.config & { _refreshRetried?: boolean }) | undefined;
    const isAuthRequest = typeof original?.url === "string" && original.url.startsWith("/auth/");
    if (
      !axios.isAxiosError(error) || error.response?.status !== 401 || !original ||
      original._refreshRetried || isAuthRequest
    ) {
      return Promise.reject(error);
    }

    original._refreshRetried = true;
    refreshPromise ??= refreshClient
      .post<{ access_token: string; username: string }>("/auth/refresh")
      .then(({ data }) => {
        useAuthStore.getState().setSession(data.access_token, data.username);
        return data.access_token;
      })
      .catch((refreshError) => {
        useAuthStore.getState().logout();
        throw refreshError;
      })
      .finally(() => {
        refreshPromise = null;
      });

    const token = await refreshPromise;
    original.headers = original.headers || {};
    original.headers.Authorization = `Bearer ${token}`;
    return api.request(original);
  },
);

export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (!item || typeof item !== "object") return String(item);
          const data = item as Record<string, unknown>;
          const loc = Array.isArray(data.loc) ? data.loc.filter((part) => part !== "body").join(".") : "";
          const msg = typeof data.msg === "string" ? data.msg : JSON.stringify(data);
          return loc ? `${loc}: ${msg}` : msg;
        })
        .join(" ");
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Erro inesperado.";
}
