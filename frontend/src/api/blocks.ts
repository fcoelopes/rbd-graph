import { api } from "./client";
import type { Block, BlockCreatePayload } from "../types/api";

export async function listBlocks(system: string) {
  const response = await api.get<Block[]>(`/systems/${encodeURIComponent(system)}/blocks`);
  return response.data;
}

export async function createBlock(system: string, payload: BlockCreatePayload) {
  const response = await api.post<Block>(`/systems/${encodeURIComponent(system)}/blocks`, payload);
  return response.data;
}

export async function appendBlockTTF(system: string, block: string, ttf: number[]) {
  const response = await api.patch<Block>(
    `/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}/ttf`,
    { ttf },
  );
  return response.data;
}

export async function appendBlockSuspended(system: string, block: string, suspended: number[]) {
  const response = await api.patch<Block>(
    `/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}/suspended`,
    { suspended },
  );
  return response.data;
}

export type BlockUpdatePayload = Omit<Block, "system">;

export async function updateBlock(system: string, block: string, payload: BlockUpdatePayload) {
  const response = await api.patch<Block>(
    `/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}`,
    payload,
  );
  return response.data;
}

export async function deleteBlock(system: string, block: string) {
  await api.delete(`/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}`);
}

export async function connectBlockToGate(system: string, block: string, gate: string, position?: number) {
  await api.post(`/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}/connect`, { gate, position });
}
