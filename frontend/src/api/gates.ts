import { api } from "./client";
import type { Gate, GateCreatePayload } from "../types/api";

export async function listGates(system: string) {
  const response = await api.get<Gate[]>(`/systems/${encodeURIComponent(system)}/gates`);
  return response.data;
}

export async function createGate(system: string, payload: GateCreatePayload) {
  const response = await api.post<Gate>(`/systems/${encodeURIComponent(system)}/gates`, payload);
  return response.data;
}

export type GateUpdatePayload = {
  name: string;
  type: Gate["type"];
  k: number;
};

export async function updateGate(system: string, gate: string, payload: GateUpdatePayload) {
  const response = await api.patch<Gate>(
    `/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}`,
    payload,
  );
  return response.data;
}

export async function deleteGate(system: string, gate: string) {
  await api.delete(`/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}`);
}

export async function connectGateToGate(system: string, gate: string, target: string, position?: number) {
  await api.post(`/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}/connect`, {
    target,
    target_type: "gate",
    position,
  });
}

export async function connectGateToSystem(system: string, gate: string) {
  await api.post(`/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}/connect`, {
    target: system,
    target_type: "system",
  });
}

export async function insertGateAfter(system: string, sourceGate: string, newGate: string) {
  await api.post(
    `/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(sourceGate)}/insert-after`,
    { gate: newGate },
  );
}

export async function createParallelBranch(system: string, gate: string, parallelGate: string, seriesGate: string) {
  const response = await api.post<{ parallel_gate: string; series_gate: string }>(
    `/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}/parallel-branch`,
    { parallel_gate: parallelGate, series_gate: seriesGate },
  );
  return response.data;
}

export async function parallelWithExistingGate(system: string, gate: string, parallelGate: string, otherGate: string) {
  const response = await api.post<{ parallel_gate: string; other_gate: string }>(
    `/systems/${encodeURIComponent(system)}/gates/${encodeURIComponent(gate)}/parallel-with`,
    { parallel_gate: parallelGate, other_gate: otherGate },
  );
  return response.data;
}
