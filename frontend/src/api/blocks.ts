import { api } from "./client";
import type { Block } from "../types/api";

export async function listBlocks(system: string) {
  const response = await api.get<Block[]>(`/systems/${encodeURIComponent(system)}/blocks`);
  return response.data;
}
