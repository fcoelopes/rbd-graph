import { api } from "./client";
import type { System } from "../types/api";

export async function listSystems() {
  const response = await api.get<System[]>("/systems");
  return response.data;
}

export async function createSystem(name: string) {
  const response = await api.post<System>("/systems", { name });
  return response.data;
}

export async function deleteSystem(name: string) {
  await api.delete(`/systems/${encodeURIComponent(name)}`);
}
