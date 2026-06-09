import { api } from "./client";
import type { SystemTopology } from "../types/api";

export async function getTopology(system: string) {
  const response = await api.get<SystemTopology>(`/systems/${encodeURIComponent(system)}/topology`);
  return response.data;
}
