import { api } from "./client";
import type { TokenResponse, User } from "../types/api";

export async function login(username: string, password: string) {
  const response = await api.post<TokenResponse>("/auth/login", { username, password });
  return response.data;
}

export async function logout() {
  await api.post("/auth/logout");
}

export async function register(username: string, password: string) {
  const response = await api.post<TokenResponse>("/auth/register", { username, password });
  return response.data;
}

export async function me() {
  const response = await api.get<User>("/auth/me");
  return response.data;
}
