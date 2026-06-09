import { api } from "./client";
import type { Gate } from "../types/api";

export async function listGates(system: string) {
  const response = await api.get<Gate[]>(`/systems/${encodeURIComponent(system)}/gates`);
  return response.data;
}
