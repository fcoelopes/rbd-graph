import { api } from "./client";

export type FailureMode = {
  name: string;
  ttf: number[];
  suspended: number[];
  block: string;
  system: string;
};

export type FailureModePayload = Pick<FailureMode, "name" | "ttf" | "suspended">;

function modesPath(system: string, block: string) {
  return `/systems/${encodeURIComponent(system)}/blocks/${encodeURIComponent(block)}/modes`;
}

export async function listFailureModes(system: string, block: string) {
  const response = await api.get<FailureMode[]>(modesPath(system, block));
  return response.data;
}

export async function createFailureMode(system: string, block: string, payload: FailureModePayload) {
  const response = await api.post<FailureMode>(modesPath(system, block), payload);
  return response.data;
}

export async function updateFailureMode(system: string, block: string, mode: string, payload: FailureModePayload) {
  const response = await api.patch<FailureMode>(`${modesPath(system, block)}/${encodeURIComponent(mode)}`, payload);
  return response.data;
}

export async function deleteFailureMode(system: string, block: string, mode: string) {
  await api.delete(`${modesPath(system, block)}/${encodeURIComponent(mode)}`);
}

export async function appendFailureModeTTF(system: string, block: string, mode: string, ttf: number[]) {
  const response = await api.patch<FailureMode>(
    `${modesPath(system, block)}/${encodeURIComponent(mode)}/ttf`,
    { ttf },
  );
  return response.data;
}
