import { api } from "./client";
import type { CanvasPayload } from "../types/api";

export async function getCanvas(system: string) {
  const response = await api.get<CanvasPayload>(`/systems/${encodeURIComponent(system)}/canvas`);
  return response.data;
}

export async function saveCanvas(system: string, payload: CanvasPayload) {
  const response = await api.put<CanvasPayload>(`/systems/${encodeURIComponent(system)}/canvas`, payload);
  return response.data;
}
